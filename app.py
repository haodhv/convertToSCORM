import html
import io
import os
import re
import sys
import tempfile

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import fitz  # PyMuPDF
from PIL import Image
import streamlit as st

from ai_generator import (
    build_hybrid_api_keys,
    extract_reference_details,
    generate_ai_narrations,
    generate_ai_quizzes,
    generate_audio_batch,
    generate_audio_bytes,
    get_system_api_keys,
)
from scorm_builder import (
    build_scorm_steps,
    format_steps_preview_html,
    get_active_scorm_quizzes,
    package_scorm_zip,
    parse_scorm_project_zip,
)
from word_exporter import (
    create_sample_quiz_docx,
    export_notes_to_docx,
    export_quizzes_to_docx,
    import_quizzes_from_docx,
    normalize_quiz_item,
    parse_script_file,
)

st.set_page_config(page_title="PDF sang SCORM 2004 AI Bro", layout="wide")

# ===== Global Interceptor: Sao lưu ngay mọi ô lời thuyết minh vào kho vĩnh viễn =====
if "permanent_narrations" not in st.session_state or not isinstance(
    st.session_state["permanent_narrations"], dict
):
    st.session_state["permanent_narrations"] = {}
if "slides" not in st.session_state or not isinstance(st.session_state["slides"], list):
    st.session_state["slides"] = []
st.session_state.setdefault("narr_widget_ver", 0)

_cur_narr_prefix = f"ta_narr_v{st.session_state['narr_widget_ver']}_"
for _k, _v in list(st.session_state.items()):
    if _k.startswith(_cur_narr_prefix):
        try:
            _idx = int(_k[len(_cur_narr_prefix):])
            _val_str = str(_v or "")
            st.session_state["permanent_narrations"][_idx] = _val_str
            while len(st.session_state["slides"]) <= _idx:
                st.session_state["slides"].append({"narration": "", "script": ""})
            st.session_state["slides"][_idx]["narration"] = _val_str
            st.session_state["slides"][_idx]["script"] = _val_str
        except ValueError:
            pass

st.markdown(
    """
    <style>
      /* ===== Aurora Cobalt Studio Theme ===== */
      #MainMenu { visibility: hidden !important; }
      footer { visibility: hidden !important; }
      [data-testid="stDecoration"] { display: none !important; }
      [data-testid="stAppDeployButton"] { display: none !important; }
      header[data-testid="stHeader"] {
        height: 2.2rem !important;
        background: transparent !important;
      }

      section.main,
      section[data-testid="stMain"],
      div[data-testid="stMainBlockContainer"],
      [data-testid="stAppViewContainer"] {
        overflow-y: scroll !important;
        scrollbar-gutter: stable !important;
      }
      .stApp {
        background-color: #F8FAFC !important;
        color: #0F172A !important;
      }
      section.main .block-container,
      section[data-testid="stMain"] .block-container,
      .block-container {
        width: 100% !important;
        max-width: 1280px !important;
        margin: 0 auto !important;
        padding-top: 0.75rem !important;
        padding-bottom: 2rem !important;
      }
      .st-key-step1_wrapper {
        width: 100% !important;
      }

      /* Sidebar Studio Polish */
      section[data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        border-right: 1px solid #E2E8F0 !important;
      }
      section[data-testid="stSidebar"] > div:first-child {
        padding-top: 0.5rem !important;
      }
      div[data-testid="stSidebarHeader"] {
        position: relative !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        padding: 0.45rem 2.2rem 0.1rem 2.2rem !important;
        height: auto !important;
        min-height: 2.2rem !important;
        margin-bottom: 0 !important;
      }
      div[data-testid="stSidebarHeader"]::before {
        content: "Trần Xuân Hào";
        font-size: 1.2rem;
        font-weight: 800;
        letter-spacing: 0.015em;
        line-height: 1.25;
        white-space: nowrap;
        text-align: center;
        margin: 0 auto;
        background: linear-gradient(90deg, #1D4ED8 0%, #4F46E5 52%, #7C3AED 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
      }
      div[data-testid="stSidebarCollapseButton"] {
        position: absolute !important;
        right: 0.5rem !important;
        top: 50% !important;
        transform: translateY(-50%) !important;
      }
      div[data-testid="stSidebarUserContent"] {
        padding-top: 0.1rem !important;
        margin-top: 0 !important;
      }
      div[data-testid="stSidebarUserContent"]::before {
        content: "Khoa Tin học - Trường Sư phạm";
        display: block;
        width: fit-content;
        text-align: center;
        font-size: 0.82rem;
        font-weight: 700;
        color: #1D4ED8;
        background: #EFF6FF;
        border: 1px solid #BFDBFE;
        border-radius: 999px;
        padding: 0.22rem 0.78rem;
        line-height: 1.3;
        margin: 0.1rem auto 0.8rem auto;
      }

      /* Vietnamese File Uploader Labels */
      [data-testid="stFileUploaderDropzone"] {
        background-color: #F8FAFC !important;
        border: 1.5px dashed #CBD5E1 !important;
        border-radius: 10px !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > span {
        font-size: 0 !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > span::after {
        content: "Kéo và thả tệp vào đây";
        font-size: 0.92rem !important;
        font-weight: 600;
        color: #1E293B;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > small {
        font-size: 0 !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > small::after {
        content: "Giới hạn tối đa 200MB mỗi tệp";
        font-size: 0.8rem !important;
        color: #64748B;
      }
      [data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] {
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        font-size: 0 !important;
        line-height: 0 !important;
        padding: 0.45rem 1rem !important;
      }
      [data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] > * {
        display: none !important;
      }
      [data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"]::after {
        content: "Chọn tệp";
        font-size: 0.875rem !important;
        line-height: 1.2 !important;
        font-weight: 600;
        text-align: center;
      }

      /* Cards */
      div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 12px !important;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04) !important;
      }

      /* Primary & Secondary Buttons */
      .stButton > button,
      .stDownloadButton > button {
        border-radius: 8px !important;
        font-weight: 600 !important;
        transition: all 0.18s ease !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
      }
      .stButton > button[kind="primary"],
      .stButton > button[data-testid="stBaseButton-primary"],
      .stDownloadButton > button[kind="primary"],
      .stDownloadButton > button[data-testid="stBaseButton-primary"] {
        background: linear-gradient(135deg, #1D4ED8 0%, #7C3AED 100%) !important;
        color: #FFFFFF !important;
        border: none !important;
        box-shadow: 0 4px 12px rgba(29, 78, 216, 0.24) !important;
      }
      .stButton > button[kind="primary"]:hover,
      .stButton > button[data-testid="stBaseButton-primary"]:hover,
      .stDownloadButton > button[kind="primary"]:hover,
      .stDownloadButton > button[data-testid="stBaseButton-primary"]:hover {
        filter: brightness(1.07) !important;
        transform: translateY(-1px) !important;
        box-shadow: 0 6px 16px rgba(124, 58, 237, 0.32) !important;
      }
      .stButton > button[kind="secondary"],
      .stButton > button[data-testid="stBaseButton-secondary"],
      .stDownloadButton > button[kind="secondary"],
      .stDownloadButton > button[data-testid="stBaseButton-secondary"] {
        background-color: #FFFFFF !important;
        color: #1E293B !important;
        border: 1px solid #CBD5E1 !important;
      }
      .stButton > button[kind="secondary"]:hover,
      .stButton > button[data-testid="stBaseButton-secondary"]:hover,
      .stDownloadButton > button[kind="secondary"]:hover,
      .stDownloadButton > button[data-testid="stBaseButton-secondary"]:hover {
        border-color: #1D4ED8 !important;
        color: #1D4ED8 !important;
        background-color: #EFF6FF !important;
      }

      /* 3D Tactile Step Navigation (st.segmented_control key="active_step") */
      .st-key-active_step,
      div[data-testid="stSegmentedControl"],
      div[data-testid="stSegmentedControl"] > div,
      div[data-testid="stSegmentedControl"] [role="radiogroup"],
      div[data-testid="stSegmentedControl"] [data-baseweb="button-group"],
      .st-key-active_step [data-testid="stButtonGroup"],
      .st-key-active_step [data-testid="stButtonGroup"] > div {
        display: flex !important;
        flex-direction: row !important;
        gap: 16px !important;
        column-gap: 16px !important;
        row-gap: 12px !important;
        width: 100% !important;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        padding: 4px 0 10px 0 !important;
      }
      div[data-testid="stSegmentedControl"] > div,
      div[data-testid="stSegmentedControl"] [role="radiogroup"],
      div[data-testid="stSegmentedControl"] [data-baseweb="button-group"],
      .st-key-active_step [data-testid="stButtonGroup"] > div {
        padding: 0 !important;
      }
      div[data-testid="stSegmentedControl"] button,
      div[data-testid="stSegmentedControl"] [role="radio"],
      .st-key-active_step [data-baseweb="button-group"] > button,
      .st-key-active_step [data-testid="stButtonGroup"] button {
        flex: 1 1 0 !important;
        min-width: 0 !important;
        width: 100% !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        background: linear-gradient(180deg, #FFFFFF 0%, #F1F5F9 100%) !important;
        color: #1E293B !important;
        border-radius: 12px !important;
        border: 1px solid #E2E8F0 !important;
        border-bottom: 4px solid #CBD5E1 !important;
        box-shadow: 0 4px 10px rgba(15, 23, 42, 0.08) !important;
        font-size: 15px !important;
        font-weight: 700 !important;
        padding: 12px 14px !important;
        min-height: 50px !important;
        margin: 0 !important;
        transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease !important;
      }
      .st-key-active_step [data-baseweb="button-group"] > button p,
      .st-key-active_step [data-testid="stButtonGroup"] button p,
      .st-key-active_step [data-testid="stButtonGroup"] button span {
        font-size: 15px !important;
        font-weight: 700 !important;
        color: inherit !important;
        margin: 0 !important;
      }
      .st-key-active_step [data-baseweb="button-group"] > button:hover,
      .st-key-active_step [data-testid="stButtonGroup"] button:hover {
        transform: translateY(-2px) !important;
        border-color: #93C5FD !important;
        border-bottom-color: #60A5FA !important;
        box-shadow: 0 8px 16px rgba(37, 99, 235, 0.16) !important;
        color: #1D4ED8 !important;
      }
      .st-key-active_step [data-baseweb="button-group"] > button:active,
      .st-key-active_step [data-testid="stButtonGroup"] button:active {
        transform: translateY(2px) !important;
        border-bottom-width: 2px !important;
      }
      .st-key-active_step button[data-testid="stBaseButton-segmented_controlActive"],
      .st-key-active_step button[aria-pressed="true"],
      .st-key-active_step button[aria-checked="true"] {
        background: linear-gradient(135deg, #2563EB 0%, #7C3AED 100%) !important;
        color: #FFFFFF !important;
        border: 1px solid #2563EB !important;
        border-bottom: 4px solid #1E3A8A !important;
        box-shadow: 0 6px 16px rgba(37, 99, 235, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.3) !important;
      }
      .st-key-active_step button[data-testid="stBaseButton-segmented_controlActive"]:hover,
      .st-key-active_step button[aria-pressed="true"]:hover,
      .st-key-active_step button[aria-checked="true"]:hover {
        color: #FFFFFF !important;
        filter: brightness(1.06) !important;
        transform: translateY(-2px) !important;
        border-color: #3B82F6 !important;
        border-bottom-color: #1E3A8A !important;
        box-shadow: 0 8px 20px rgba(37, 99, 235, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
      }
      .st-key-active_step button[data-testid="stBaseButton-segmented_controlActive"]:active,
      .st-key-active_step button[aria-pressed="true"]:active,
      .st-key-active_step button[aria-checked="true"]:active {
        transform: translateY(2px) !important;
        border-bottom-width: 2px !important;
      }
      @media (max-width: 900px) {
        .st-key-active_step [data-baseweb="button-group"],
        .st-key-active_step [data-testid="stButtonGroup"] {
          flex-wrap: wrap !important;
        }
        .st-key-active_step [data-baseweb="button-group"] > button,
        .st-key-active_step [data-testid="stButtonGroup"] button {
          flex: 1 1 calc(50% - 12px) !important;
        }
      }

      /* Hero Banner */
      .app-hero {
        padding: 1.3rem 1.6rem;
        border-radius: 16px;
        background: linear-gradient(135deg, #1E3A8A 0%, #6D28D9 100%);
        color: #FFFFFF;
        box-shadow: 0 10px 26px rgba(30, 58, 138, 0.22);
        margin-top: 0;
        margin-bottom: 0.9rem;
      }
      .app-hero-title {
        margin: 0;
        font-size: 1.45rem;
        font-weight: 800;
        line-height: 1.3;
        letter-spacing: -0.015em;
        color: #FFFFFF;
      }
      .app-hero-sub {
        margin: 0.42rem 0 0 0;
        font-size: 0.95rem;
        color: rgba(255, 255, 255, 0.92);
        line-height: 1.5;
      }

      /* KPI Cards Row */
      .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 0.85rem;
        margin-bottom: 1rem;
      }
      @media (max-width: 900px) {
        .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 0.85rem 1.05rem;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
      }
      .kpi-label {
        font-size: 0.78rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 0.3rem;
      }
      .kpi-value {
        font-size: 1.38rem;
        font-weight: 800;
        color: #0F172A;
        line-height: 1.25;
      }
      .kpi-value.emerald { color: #059669; }
      .kpi-value.cobalt { color: #1D4ED8; }
      .kpi-sub {
        font-size: 0.78rem;
        color: #64748B;
        margin-top: 0.18rem;
      }

      /* Badges & Helpers */
      .sidebar-section-title {
        font-size: 0.78rem;
        font-weight: 800;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #475569;
        margin: 0.2rem 0 0.4rem 0;
        padding-bottom: 0.25rem;
        border-bottom: 1px solid #E2E8F0;
      }
      .status-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.24rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        margin-top: 0.1rem;
        margin-bottom: 0.35rem;
      }
      .status-pill.ok {
        background: #ECFDF5;
        color: #059669;
        border: 1px solid #A7F3D0;
      }
      .status-pill.warn {
        background: #FFFBEB;
        color: #B45309;
        border: 1px solid #FDE68A;
      }
      .quiz-answer-badge {
        display: inline-block;
        background: #ECFDF5;
        color: #059669;
        border: 1px solid #A7F3D0;
        border-radius: 8px;
        padding: 0.3rem 0.7rem;
        font-size: 0.84rem;
        font-weight: 700;
        margin-bottom: 0.4rem;
      }
      .summary-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.65rem 1.2rem;
        margin-top: 0.4rem;
        margin-bottom: 0.6rem;
      }
      .summary-item {
        font-size: 0.9rem;
        color: #334155;
      }
      .summary-item strong { color: #0F172A; }

      /* Visual Flow Diagram */
      .flow-diagram {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.38rem;
        padding: 0.72rem 0.85rem;
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        margin-top: 0.45rem;
        margin-bottom: 0.65rem;
      }
      .flow-chip {
        display: inline-flex;
        align-items: center;
        padding: 0.2rem 0.58rem;
        border-radius: 6px;
        font-size: 0.78rem;
        font-weight: 700;
        line-height: 1.3;
      }
      .flow-chip.slide {
        background: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #BFDBFE;
      }
      .flow-chip.quiz {
        background: #ECFDF5;
        color: #059669;
        border: 1px solid #A7F3D0;
      }
      .flow-chip.more {
        background: #F1F5F9;
        color: #475569;
        border: 1px solid #CBD5E1;
      }
      .flow-arrow {
        color: #94A3B8;
        font-weight: 700;
        font-size: 0.82rem;
      }

      /* Step Gate Notice */
      .step-gate-box {
        background: #FFFBEB;
        border: 1px solid #FDE68A;
        border-left: 4px solid #D97706;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        color: #92400E;
        font-size: 0.93rem;
        font-weight: 600;
        margin-bottom: 0.85rem;
      }

      div[data-testid="stMarkdownContainer"] p,
      div[data-testid="stMarkdownContainer"] li {
        line-height: 1.52 !important;
        margin-bottom: 0.4rem !important;
      }
      div[data-testid="stVerticalBlock"] {
        gap: 0.8rem !important;
      }
      section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {
        gap: 0.7rem !important;
      }
      [data-testid="stExpander"] summary p {
        white-space: nowrap !important;
      }
      .footer-copyright {
        margin-top: 1.6rem;
        padding: 0.85rem 1rem;
        border-top: 1px solid #E2E8F0;
        text-align: center;
        font-size: 0.82rem;
        line-height: 1.4;
        color: #64748B;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

MAX_PDF_BYTES = 200 * 1024 * 1024  # 200 MB

NARRATION_STYLE_OPTIONS = [
    "Sư phạm chuẩn mực, giải thích rõ ràng, khai thác sâu định nghĩa và ví dụ từ tài liệu tham khảo",
    "Ngắn gọn, súc tích, chắt lọc ý chính từ slide và tài liệu",
    "Giảng giải chuyên sâu, phân tích kỹ thuật ngữ và dẫn chứng từ tài liệu tham khảo",
]

NARRATION_DETAIL_OPTIONS = [
    ("Tiêu chuẩn (150–250 từ/slide — Đầy đủ ý từ tài liệu)", "standard"),
    ("Chuyên sâu / Giảng kỹ (250–400 từ/slide — Phân tích cặn kẽ mọi chi tiết)", "deep"),
    ("Ngắn gọn (80–120 từ/slide — Tóm tắt ý chính)", "concise"),
]

TTS_ENGINE_OPTIONS = [
    ("Piper AI Miền Bắc (Tự nhiên, dự phòng Google TTS)", "piper_auto"),
    ("Google TTS Miền Bắc (gTTS — Nhanh, Ổn định)", "gtts_direct"),
]

VOICE_PROFILE_OPTIONS = [
    ("[Miền Bắc] Nữ - Piper AI (Tự nhiên, Offline/ONNX)", "north_piper_female"),
    ("[Miền Bắc] Nam - Piper AI (Trầm ấm, Chuẩn Bắc)", "north_piper_male"),
    ("[Miền Bắc] Nữ - Google TTS (Nhanh, Ổn định)", "north_gtts_female"),
]

SPEECH_RATE_OPTIONS = ["-30%", "-20%", "-10%", "+0%", "+10%", "+20%", "+30%"]
IMG_DPI_OPTIONS = [120, 150, 200]

INSERT_MODE_LABELS = {
    "end": "1. Chèn toàn bộ vào cuối bài (sau slide cuối cùng)",
    "even": "2. Chèn xen kẽ tự động sau mỗi N slide",
    "custom": "3. Chèn vào vị trí slide bất kỳ do người dùng chỉ định",
}


def _compress_slide_pixmap(pix) -> bytes:
    """Nén ảnh slide sang WebP (quality=82) giúp giảm 60-75% RAM và dung lượng gói SCORM."""
    try:
        mode = "RGBA" if pix.alpha else "RGB"
        img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
        if mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            img = bg
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=82, method=4)
        return buf.getvalue()
    except Exception:
        return pix.tobytes("png")


def _detect_image_ext(img_bytes: bytes) -> str:
    if img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
        return "webp"
    if img_bytes[:3] == b"\xff\xd8\xff":
        return "jpg"
    return "png"


def _clear_quiz_widget_state():
    for k in list(st.session_state.keys()):
        if k.startswith(("q_text_", "q_ans_", "q_exp_", "q_inc_", "q_pos_")) or re.match(
            r"^q_\d+_opt_\d+$", k
        ):
            st.session_state.pop(k, None)


def _clear_note_widget_state():
    for k in list(st.session_state.keys()):
        if re.match(r"^(?:note_|_ta_narration_|ta_narr_)", k):
            st.session_state.pop(k, None)


def _bump_narration_widget_version():
    """Xóa toàn bộ widget key cũ và tăng phiên bản key để Streamlit bắt buộc nạp lại giá trị mới vào st.text_area."""
    _clear_note_widget_state()
    st.session_state["narr_widget_ver"] = int(st.session_state.get("narr_widget_ver", 0)) + 1


def _ensure_slides_sync(num_slides: int):
    target = max(0, int(num_slides))
    if "slides" not in st.session_state or not isinstance(st.session_state["slides"], list):
        st.session_state["slides"] = []
    slides = st.session_state["slides"]
    while len(slides) < target:
        slides.append({"narration": "", "script": ""})
    if len(slides) > target:
        st.session_state["slides"] = slides[:target]


def _get_slide_narration(idx: int) -> str:
    store = st.session_state.get("permanent_narrations", {})
    if isinstance(store, dict):
        val = str(store.get(idx, "") or "")
        if val:
            return val
    slides = st.session_state.get("slides", [])
    if isinstance(slides, list) and 0 <= idx < len(slides) and isinstance(slides[idx], dict):
        return str(slides[idx].get("narration") or slides[idx].get("script") or "")
    return ""


def _set_slide_narration(idx: int, text: str, clear_widget: bool = True):
    val = str(text or "")
    if "permanent_narrations" not in st.session_state or not isinstance(
        st.session_state["permanent_narrations"], dict
    ):
        st.session_state["permanent_narrations"] = {}
    st.session_state["permanent_narrations"][idx] = val
    _ensure_slides_sync(max(idx + 1, len(st.session_state.get("pages_img", []))))
    st.session_state["slides"][idx]["narration"] = val
    st.session_state["slides"][idx]["script"] = val
    if clear_widget:
        cur_ver = int(st.session_state.get("narr_widget_ver", 0))
        st.session_state.pop(f"ta_narr_v{cur_ver}_{idx}", None)
        st.session_state.pop(f"ta_narr_{idx}", None)


def _get_all_slide_narrations(num_slides: int) -> list[str]:
    return [_get_slide_narration(i) for i in range(max(0, int(num_slides)))]


def _init_session_defaults():
    defaults = {
        "lesson_title_input": "Bài giảng điện tử SCORM 2004",
        "narration_style_select": NARRATION_STYLE_OPTIONS[0],
        "narration_detail_select": NARRATION_DETAIL_OPTIONS[0],
        "add_intro_outro_cb": True,
        "tts_engine_select": TTS_ENGINE_OPTIONS[0],
        "voice_profile_select": VOICE_PROFILE_OPTIONS[0],
        "speech_rate_slider": "+0%",
        "speech_pitch_slider": 0,
        "img_dpi_select": 150,
        "pass_percent_slider": 80,
        "strict_progression_cb": True,
        "quiz_insert_mode": "end",
        "quiz_every_n_slides": 2,
        "quiz_max_count_auto": True,
        "step2_confirmed": False,
        "active_step": "step1",
        "project_source": None,
        "pages_img": [],
        "pages_text": [],
        "permanent_narrations": {},
        "slides": [],
        "narr_widget_ver": 0,
        "slide_audios": {},
        "quizzes": [],
        "ref_combined_cache": "",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _apply_pending_scorm_import():
    pending = st.session_state.pop("_pending_scorm_import", None)
    if not pending:
        return

    payload = pending["payload"]
    settings = payload.get("settings", {})

    st.session_state["lesson_title_input"] = payload.get(
        "lesson_title", "Bài giảng điện tử SCORM 2004"
    )

    if settings.get("narration_style") in NARRATION_STYLE_OPTIONS:
        st.session_state["narration_style_select"] = settings["narration_style"]
    if "add_intro_outro" in settings:
        st.session_state["add_intro_outro_cb"] = bool(settings["add_intro_outro"])

    valid_tts = [x[1] for x in TTS_ENGINE_OPTIONS]
    if settings.get("tts_engine") in valid_tts:
        st.session_state["tts_engine_select"] = next(
            x for x in TTS_ENGINE_OPTIONS if x[1] == settings["tts_engine"]
        )
    else:
        st.session_state["tts_engine_select"] = TTS_ENGINE_OPTIONS[0]

    valid_voices = [x[1] for x in VOICE_PROFILE_OPTIONS]
    if settings.get("voice_profile") in valid_voices:
        st.session_state["voice_profile_select"] = next(
            x for x in VOICE_PROFILE_OPTIONS if x[1] == settings["voice_profile"]
        )
    else:
        # Tương thích ngược: gói SCORM cũ dùng giọng Miền Nam / Tiếng Anh -> tự động ánh xạ về Miền Bắc Piper AI
        st.session_state["voice_profile_select"] = VOICE_PROFILE_OPTIONS[0]

    if settings.get("speech_rate") in SPEECH_RATE_OPTIONS:
        st.session_state["speech_rate_slider"] = settings["speech_rate"]
    if "speech_pitch" in settings:
        try:
            st.session_state["speech_pitch_slider"] = max(
                -20, min(20, int(settings["speech_pitch"]))
            )
        except (TypeError, ValueError):
            st.session_state["speech_pitch_slider"] = 0
    if settings.get("img_dpi") in IMG_DPI_OPTIONS:
        st.session_state["img_dpi_select"] = settings["img_dpi"]
    if "pass_percent" in settings:
        try:
            st.session_state["pass_percent_slider"] = max(
                50, min(100, int(settings["pass_percent"]))
            )
        except (TypeError, ValueError):
            pass
    if "strict_progression" in settings:
        st.session_state["strict_progression_cb"] = bool(settings["strict_progression"])
    elif "require_audio_finish" in settings:
        st.session_state["strict_progression_cb"] = bool(settings["require_audio_finish"])

    _bump_narration_widget_version()
    _clear_quiz_widget_state()

    st.session_state["pages_img"] = payload["pages_img"]
    st.session_state["pages_text"] = payload["pages_text"]
    st.session_state["permanent_narrations"] = {
        i: str(n or "") for i, n in enumerate(payload["notes"])
    }
    st.session_state["slides"] = [
        {"narration": str(n or ""), "script": str(n or "")} for n in payload["notes"]
    ]
    st.session_state["slide_audios"] = payload["slide_audios"]

    st.session_state["quizzes"] = payload["quizzes"]
    qcfg = payload["quiz_config"]
    st.session_state["quiz_insert_mode"] = qcfg["insert_mode"]
    st.session_state["quiz_every_n_slides"] = qcfg["every_n_slides"]
    st.session_state["quiz_max_count"] = qcfg["max_count"]
    st.session_state["quiz_max_count_auto"] = False
    st.session_state["step2_confirmed"] = True

    st.session_state["project_source"] = "scorm"
    st.session_state["imported_scorm_name"] = pending["file_name"]
    st.session_state["scorm_zip_sig"] = pending["sig"]
    st.session_state["scorm_import_warnings"] = pending.get("warnings", [])
    st.session_state["scorm_import_success_msg"] = (
        f"✅ Đã khôi phục dự án **{payload['lesson_title']}** từ `{pending['file_name']}` "
        f"({len(payload['pages_img'])} trang, {len(payload['slide_audios'])} tệp âm thanh, "
        f"{len(payload['quizzes'])} câu hỏi trắc nghiệm)."
    )
    st.session_state["last_tts_config"] = (
        st.session_state.get("tts_engine_select", TTS_ENGINE_OPTIONS[0])[1],
        st.session_state.get("voice_profile_select", VOICE_PROFILE_OPTIONS[0])[1],
        st.session_state.get("speech_rate_slider", "+0%"),
        st.session_state.get("speech_pitch_slider", 0),
    )
    st.session_state.pop("pdf_name", None)
    st.session_state.pop("pdf_size", None)
    st.session_state["script_loaded"] = None


_init_session_defaults()
_apply_pending_scorm_import()
_pending_step = st.session_state.pop("_goto_step", None)
if _pending_step in ("step1", "step2", "step3", "step4"):
    st.session_state["active_step"] = _pending_step

# ===================== SIDEBAR =====================
with st.sidebar:
    lesson_title = st.text_input("Tên bài giảng", key="lesson_title_input")

    st.divider()
    st.markdown('<p class="sidebar-section-title">🤖 Kết nối AI (Gemini)</p>', unsafe_allow_html=True)
    system_pool = get_system_api_keys()
    user_api_key = st.text_input(
        "Khóa API Gemini cá nhân" + (" (Tùy chọn)" if system_pool else ""),
        type="password",
        placeholder="AIzaSy...",
        help="Khóa API chỉ lưu tạm trong phiên hiện tại, tuyệt đối không lưu vào gói SCORM.",
    )
    if user_api_key.strip():
        st.markdown(
            '<div class="status-pill ok">● Đã kết nối khóa cá nhân</div>',
            unsafe_allow_html=True,
        )
    elif system_pool:
        st.markdown(
            '<div class="status-pill ok">● Sẵn sàng (Khóa hệ thống)</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="status-pill warn">● Chưa cấu hình API Key</div>',
            unsafe_allow_html=True,
        )
        st.caption("Lấy khóa miễn phí tại [Google AI Studio](https://aistudio.google.com/apikey).")

    narration_style = st.selectbox(
        "Phong cách lời thuyết minh",
        options=NARRATION_STYLE_OPTIONS,
        key="narration_style_select",
    )
    add_intro_outro = st.checkbox(
        "Tự thêm lời chào đầu bài & cảm ơn cuối bài", key="add_intro_outro_cb"
    )

    st.divider()
    st.markdown('<p class="sidebar-section-title">🔊 Cấu hình Giọng đọc TTS (Miền Bắc)</p>', unsafe_allow_html=True)

    # Bảo vệ trạng thái selectbox nếu phiên cũ còn lưu giọng Miền Nam / Tiếng Anh
    if st.session_state.get("voice_profile_select") not in VOICE_PROFILE_OPTIONS:
        st.session_state["voice_profile_select"] = VOICE_PROFILE_OPTIONS[0]

    voice_profile = st.selectbox(
        "Giọng đọc chuẩn Miền Bắc (Miễn phí)",
        options=VOICE_PROFILE_OPTIONS,
        format_func=lambda x: x[0],
        key="voice_profile_select",
    )[1]
    tts_engine = (
        "piper_auto"
        if voice_profile in ("north_piper_female", "north_piper_male")
        else "gtts_direct"
    )
    st.session_state["tts_engine_select"] = (
        TTS_ENGINE_OPTIONS[0] if tts_engine == "piper_auto" else TTS_ENGINE_OPTIONS[1]
    )

    if voice_profile == "north_piper_female":
        st.caption(
            "Piper AI chạy nhẹ trên CPU (ONNX) với giọng Nữ Miền Bắc tự nhiên, tự động phiên âm thuật ngữ tiếng Anh và ngắt nghỉ chuẩn sư phạm; nếu máy chủ chưa tải được model sẽ tự động chuyển sang Google TTS."
        )
    elif voice_profile == "north_piper_male":
        st.caption(
            "Giọng Nam Miền Bắc trầm ấm (ưu tiên mô hình ONNX Nam chuẩn Bắc, tự động chuyển đổi âm sắc bằng ffmpeg nếu mạng chưa tải được checkpoint riêng), tích hợp phiên âm tiếng Anh và ngắt câu chuẩn sư phạm."
        )
    else:
        st.caption(
            "Google TTS (gTTS) giọng Nữ Miền Bắc siêu nhẹ, ổn định trên mọi mạng, tích hợp phiên âm tiếng Anh và chèn khoảng nghỉ giữa các câu."
        )

    speech_rate = st.select_slider(
        "Tốc độ đọc",
        options=SPEECH_RATE_OPTIONS,
        key="speech_rate_slider",
    )
    speech_pitch = 0

    current_tts_config = (tts_engine, voice_profile, speech_rate, speech_pitch)
    if "last_tts_config" not in st.session_state:
        st.session_state.last_tts_config = current_tts_config
    elif st.session_state.last_tts_config != current_tts_config:
        st.session_state.last_tts_config = current_tts_config
        st.session_state.slide_audios = {
            k: v
            for k, v in st.session_state.get("slide_audios", {}).items()
            if v.get("is_custom") or v.get("is_upload")
        }

    img_dpi = st.selectbox("Độ nét ảnh slide (DPI)", options=IMG_DPI_OPTIONS, key="img_dpi_select")

    st.divider()
    st.caption("© 2026 Công cụ Tạo bài giảng SCORM 2004 AI Bro. Phát triển hỗ trợ giảng dạy số.")

# ===================== HERO BANNER =====================
st.markdown(
    """
    <div class="app-hero">
      <div class="app-hero-title">🎓 Tạo gói SCORM 2004 AI Bro</div>
      <p class="app-hero-sub">Chuyển đổi bài giảng PDF thành khóa học SCORM 2004 chuẩn LMS với lời thuyết minh AI, giọng đọc tự nhiên và bài kiểm tra trắc nghiệm.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# ===================== STEP STATUS & KPI CARDS =====================
_pages_img_kpi = st.session_state.get("pages_img", [])
_total_slides_kpi = len(_pages_img_kpi)
_audio_count_kpi = sum(
    1
    for i in range(_total_slides_kpi)
    if st.session_state.get("slide_audios", {}).get(i, {}).get("bytes")
)
_notes_count_kpi = sum(
    1 for i in range(_total_slides_kpi) if _get_slide_narration(i).strip()
)
step1_done = _total_slides_kpi > 0
step2_done = step1_done and (
    bool(st.session_state.get("step2_confirmed", False))
    or _notes_count_kpi > 0
    or _audio_count_kpi > 0
)

_all_q_kpi = [
    normalize_quiz_item(q, max(1, _total_slides_kpi))
    for q in st.session_state.get("quizzes", [])
]
_valid_q_kpi = [q for q in _all_q_kpi if q["question"]]
_selected_q_kpi = [q for q in _valid_q_kpi if q["included"]]
if st.session_state.get("quiz_max_count_auto", True) or "quiz_max_count" not in st.session_state:
    _effective_max_q_kpi = len(_selected_q_kpi)
else:
    _effective_max_q_kpi = max(
        0, min(int(st.session_state.get("quiz_max_count", len(_selected_q_kpi))), len(_selected_q_kpi))
    )
_active_scorm_q_kpi = _selected_q_kpi[:_effective_max_q_kpi]

_mode_kpi = st.session_state.get("quiz_insert_mode", "end")
if len(_active_scorm_q_kpi) == 0:
    _mode_label_kpi = "Không có câu hỏi"
    _mode_sub_kpi = "Chỉ xuất slide & thuyết minh"
elif _mode_kpi == "even":
    _mode_label_kpi = f"Mỗi {st.session_state.get('quiz_every_n_slides', 2)} slide"
    _mode_sub_kpi = "Chèn xen kẽ tự động"
elif _mode_kpi == "custom":
    _positions_unique = sorted({int(q["insert_after_slide"]) for q in _active_scorm_q_kpi})
    _pos_str = ", ".join(str(p) for p in _positions_unique[:4]) + (
        "..." if len(_positions_unique) > 4 else ""
    )
    _mode_label_kpi = "Vị trí tùy chỉnh"
    _mode_sub_kpi = f"Chèn sau Slide {_pos_str}" if _pos_str else "Chọn vị trí từng câu"
else:
    _mode_label_kpi = "Cuối bài"
    _mode_sub_kpi = f"Sau Slide {_total_slides_kpi}" if _total_slides_kpi > 0 else "Sau slide cuối cùng"

_audio_cls = "emerald" if (_total_slides_kpi > 0 and _audio_count_kpi == _total_slides_kpi) else "cobalt"
_source_sub = (
    f"Từ SCORM: {html.escape(str(st.session_state.get('imported_scorm_name', '')))}"
    if st.session_state.get("project_source") == "scorm" and _total_slides_kpi > 0
    else (
        f"Từ PDF: {html.escape(str(st.session_state.get('pdf_name', '')))}"
        if st.session_state.get("project_source") == "pdf" and _total_slides_kpi > 0
        else "Chưa tải bài giảng"
    )
)

st.markdown(
    f"""
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Tổng số Slide</div>
        <div class="kpi-value cobalt">{_total_slides_kpi}</div>
        <div class="kpi-sub">{_source_sub}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Slide đã có âm thanh</div>
        <div class="kpi-value {_audio_cls}">{_audio_count_kpi} / {_total_slides_kpi}</div>
        <div class="kpi-sub">Sẵn sàng đóng gói trực tiếp</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Số câu trắc nghiệm</div>
        <div class="kpi-value emerald">{len(_active_scorm_q_kpi)} / {len(_valid_q_kpi)}</div>
        <div class="kpi-sub">Đang chọn đưa vào SCORM</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Chế độ chèn câu hỏi</div>
        <div class="kpi-value">{_mode_label_kpi}</div>
        <div class="kpi-sub">{_mode_sub_kpi}</div>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ===================== 4-STEP STUDIO NAVIGATION (NO TAB RESET ON RERUN) =====================
_step_labels = {
    "step1": "✅ 1. Nguồn dữ liệu" if step1_done else "📂 1. Nguồn dữ liệu",
    "step2": (
        f"✅ 2. Slide & Thuyết minh ({_total_slides_kpi})"
        if step2_done
        else (
            f"🖼️ 2. Slide & Thuyết minh ({_total_slides_kpi})"
            if step1_done
            else "🔒 2. Slide & Thuyết minh"
        )
    ),
    "step3": (
        f"📝 3. Câu hỏi trắc nghiệm ({len(_valid_q_kpi)})"
        if step2_done
        else "🔒 3. Câu hỏi trắc nghiệm"
    ),
    "step4": "🚀 4. Đóng gói SCORM" if step2_done else "🔒 4. Đóng gói SCORM",
}

active_step = st.segmented_control(
    "Quy trình tạo gói SCORM 2004",
    options=["step1", "step2", "step3", "step4"],
    format_func=lambda s: _step_labels[s],
    key="active_step",
    label_visibility="collapsed",
    width="stretch",
)
if active_step is None:
    active_step = "step1"

pages_img = st.session_state.get("pages_img", [])
pages_text = st.session_state.get("pages_text", [])
ref_combined_cache = st.session_state.get("ref_combined_cache", "")
has_active_project = bool(pages_img)

# ---------- TAB 1: NGUỒN DỮ LIỆU ----------
if active_step == "step1":
    step1_box = st.container(border=True, key="step1_wrapper")
    col_new, col_import = step1_box.columns(2, gap="large")

    with col_new:
        with st.container(border=True):
            st.markdown("#### 📄 Tạo bài giảng mới từ PDF & Tài liệu")
            st.caption("Tải tệp trình chiếu PDF (bắt buộc) và tùy chọn tài liệu tham khảo để AI đối chiếu kiến thức.")

            uploaded_pdf = st.file_uploader(
                "1. Chọn tệp PDF bài giảng (Bắt buộc)", type=["pdf"], key="main_pdf_uploader"
            )
            uploaded_refs = st.file_uploader(
                "2. Tài liệu tham khảo (Hỗ trợ nhiều tệp PDF, Word, TXT)",
                type=["pdf", "docx", "txt"],
                accept_multiple_files=True,
                key="main_refs_uploader",
            )

            # Đọc & cache tài liệu tham khảo (giữ nguyên cache khi quay lại Bước 1)
            if uploaded_refs:
                ref_sig = tuple((f.name, f.size) for f in uploaded_refs)
                if st.session_state.get("ref_sig") != ref_sig:
                    try:
                        ref_combined_new, ref_stats = extract_reference_details(uploaded_refs)
                        st.session_state["ref_sig"] = ref_sig
                        st.session_state["ref_combined_cache"] = ref_combined_new
                        st.session_state["ref_stats"] = ref_stats
                    except Exception as e:
                        st.error(f"❌ Lỗi khi đọc tài liệu tham khảo: {e}")

            ref_stats = st.session_state.get("ref_stats", [])
            if ref_stats:
                readable_files = [s for s in ref_stats if s["chars"] > 0]
                empty_files = [s for s in ref_stats if s["chars"] == 0]
                if readable_files:
                    summary_str = ", ".join(
                        [f"{s['name']} ({s['chars']:,} ký tự)" for s in readable_files]
                    )
                    st.success(f"📚 Đã đọc tài liệu tham khảo: {summary_str}")
                if empty_files:
                    bad_names = ", ".join([s["name"] for s in empty_files])
                    st.warning(
                        f"⚠️ Không trích xuất được chữ từ tệp: **{bad_names}** (có thể là PDF dạng ảnh quét chưa OCR)."
                    )
                if st.button("✖️ Xóa tài liệu tham khảo", key="btn_clear_refs"):
                    st.session_state["ref_combined_cache"] = ""
                    for k in ("ref_sig", "ref_stats"):
                        st.session_state.pop(k, None)
                    st.rerun()

            if uploaded_pdf is not None:
                is_new_pdf = (
                    st.session_state.get("project_source") != "pdf"
                    or st.session_state.get("pdf_name") != uploaded_pdf.name
                    or st.session_state.get("pdf_size") != uploaded_pdf.size
                )
                if is_new_pdf or st.session_state.get("pdf_dpi") != img_dpi:
                    try:
                        uploaded_pdf.seek(0)
                        pdf_bytes = uploaded_pdf.read()
                        if not pdf_bytes:
                            raise ValueError("Tệp PDF tải lên bị rỗng.")
                        if len(pdf_bytes) > MAX_PDF_BYTES:
                            raise ValueError("Dung lượng tệp PDF vượt quá giới hạn 200 MB.")

                        pages_img_new = []
                        pages_text_new = []
                        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
                            if len(doc) == 0:
                                raise ValueError("Tệp PDF không chứa trang nào.")
                            for page in doc:
                                pages_img_new.append(_compress_slide_pixmap(page.get_pixmap(dpi=img_dpi)))
                                pages_text_new.append(page.get_text("text").strip())

                        st.session_state["project_source"] = "pdf"
                        st.session_state["pdf_name"] = uploaded_pdf.name
                        st.session_state["pdf_size"] = uploaded_pdf.size
                        st.session_state["pdf_dpi"] = img_dpi
                        st.session_state["pages_img"] = pages_img_new
                        st.session_state["pages_text"] = pages_text_new
                        if is_new_pdf:
                            _bump_narration_widget_version()
                            st.session_state["permanent_narrations"] = {
                                i: "" for i in range(len(pages_img_new))
                            }
                            st.session_state["slides"] = [
                                {"narration": "", "script": ""} for _ in pages_img_new
                            ]
                            st.session_state["slide_audios"] = {}
                            st.session_state["script_loaded"] = None
                            st.session_state["quizzes"] = []
                            st.session_state["quiz_insert_mode"] = "end"
                            st.session_state["quiz_every_n_slides"] = 2
                            st.session_state["quiz_max_count_auto"] = True
                            st.session_state["step2_confirmed"] = False
                            _clear_quiz_widget_state()
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Không thể đọc tệp PDF: {e}")

            if st.session_state.get("project_source") == "pdf" and st.session_state.get("pages_img"):
                st.info(
                    f"📄 Đang làm việc với PDF: **{st.session_state.get('pdf_name', 'bài giảng.pdf')}** "
                    f"({len(st.session_state['pages_img'])} trang)."
                )
                if st.button("✖️ Đóng bài giảng PDF hiện tại", key="btn_close_pdf_project", width="stretch"):
                    _bump_narration_widget_version()
                    _clear_quiz_widget_state()
                    st.session_state.pop("pdf_name", None)
                    st.session_state.pop("pdf_size", None)
                    st.session_state["pages_img"] = []
                    st.session_state["pages_text"] = []
                    st.session_state["permanent_narrations"] = {}
                    st.session_state["slides"] = []
                    st.session_state["slide_audios"] = {}
                    st.session_state["project_source"] = None
                    st.session_state["quizzes"] = []
                    st.session_state["step2_confirmed"] = False
                    st.rerun()

    with col_import:
        with st.container(border=True):
            st.markdown("#### 📦 Mở / Nhập gói SCORM (.zip) để chỉnh sửa tiếp")
            st.caption(
                "Khôi phục nguyên trạng slide, lời thuyết minh, âm thanh TTS và câu hỏi trắc nghiệm "
                "(kèm vị trí chèn) từ gói SCORM đã xuất trước đó."
            )

            uploaded_scorm_zip = st.file_uploader(
                "Chọn tệp gói SCORM 2004 (.zip) đã xuất từ ứng dụng này",
                type=["zip"],
                key="scorm_zip_uploader",
            )

            if uploaded_scorm_zip is not None:
                zip_sig = (uploaded_scorm_zip.name, uploaded_scorm_zip.size)
                is_new_zip = st.session_state.get("scorm_zip_sig") != zip_sig
                reload_clicked = False
                if not is_new_zip and st.session_state.get("project_source") == "scorm":
                    reload_clicked = st.button(
                        "🔄 Nạp lại nguyên trạng từ gói SCORM này",
                        key="btn_reload_scorm_zip",
                        width="stretch",
                    )

                if is_new_zip or reload_clicked:
                    try:
                        payload, import_warnings = parse_scorm_project_zip(uploaded_scorm_zip)
                        st.session_state["_pending_scorm_import"] = {
                            "payload": payload,
                            "warnings": import_warnings,
                            "file_name": uploaded_scorm_zip.name,
                            "sig": zip_sig,
                        }
                        st.rerun()
                    except ValueError as e:
                        st.error(f"❌ Không thể mở gói SCORM: {e}")
                    except Exception as e:
                        st.error(f"❌ Đã xảy ra lỗi khi giải nén gói SCORM (.zip): {e}")

            if "scorm_import_success_msg" in st.session_state:
                st.success(st.session_state.pop("scorm_import_success_msg"))
            if st.session_state.get("scorm_import_warnings"):
                st.warning(
                    "⚠️ Một số tệp phương tiện bị thiếu khi khôi phục:\n- "
                    + "\n- ".join(st.session_state["scorm_import_warnings"])
                )

            if st.session_state.get("project_source") == "scorm" and st.session_state.get("pages_img"):
                st.info(
                    f"📦 Đang chỉnh sửa dự án SCORM: **{st.session_state.get('imported_scorm_name', 'SCORM.zip')}** "
                    f"({len(st.session_state['pages_img'])} trang)."
                )
                if st.button(
                    "✖️ Đóng dự án SCORM đang mở", key="btn_close_scorm_project", width="stretch"
                ):
                    _bump_narration_widget_version()
                    _clear_quiz_widget_state()
                    st.session_state["pages_img"] = []
                    st.session_state["pages_text"] = []
                    st.session_state["permanent_narrations"] = {}
                    st.session_state["slides"] = []
                    st.session_state["slide_audios"] = {}
                    st.session_state["quizzes"] = []
                    st.session_state["project_source"] = None
                    st.session_state["step2_confirmed"] = False
                    for k in ("imported_scorm_name", "scorm_zip_sig", "scorm_import_warnings"):
                        st.session_state.pop(k, None)
                    st.rerun()

    with st.expander("📖 Hướng dẫn quy trình 4 bước", expanded=False):
        st.markdown(
            """
            - **Bước 1 – Nguồn dữ liệu:** Tải tệp bài giảng `.pdf` (kèm tài liệu tham khảo nếu có) hoặc nhập lại gói SCORM `.zip` cũ để chỉnh sửa tiếp.
            - **Bước 2 – Slide & Thuyết minh:** Bấm **🤖 AI tự động viết lời thuyết minh**, chỉnh sửa nội dung từng trang và tạo/nghe thử âm thanh TTS.
            - **Bước 3 – Câu hỏi trắc nghiệm:** Tạo câu hỏi bằng AI, nhập từ file Word (`.docx` tô đậm đáp án đúng), tải file mẫu hoặc xuất Word để chỉnh sửa.
            - **Bước 4 – Đóng gói SCORM:** Thiết lập điểm đạt, số lượng và vị trí chèn câu hỏi (cuối bài hoặc xen kẽ giữa các slide), kiểm tra tóm tắt rồi bấm xuất tệp `.zip`.
            """
        )

# ---------- TAB 2: SLIDE & THUYẾT MINH ----------
elif active_step == "step2":
    if not step1_done:
        st.markdown(
            '<div class="step-gate-box">🔒 Vui lòng hoàn thành Bước 1: Tải lên tài liệu hoặc nhập gói SCORM trước khi tiếp tục.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🤖 AI tự động viết lời thuyết minh (Đang khóa — cần hoàn thành Bước 1)",
            disabled=True,
            key="btn_locked_tab2",
        )
    else:
        with st.container(border=True):
            st.markdown("**✨ Thanh công cụ Thuyết minh AI & Kịch bản**")
            ai_row1, ai_row2 = st.columns([1.8, 1.5], vertical_alignment="bottom")
            with ai_row1:
                narration_detail_level = st.selectbox(
                    "Mức độ chi tiết lời thuyết minh AI",
                    options=NARRATION_DETAIL_OPTIONS,
                    format_func=lambda x: x[0],
                    key="narration_detail_select",
                )[1]
            with ai_row2:
                run_ai_narr_clicked = st.button(
                    "🤖 AI tự động viết lời thuyết minh",
                    type="primary",
                    width="stretch",
                    key="btn_ai_narrations",
                )

            only_missing_narr = st.checkbox(
                "Chỉ viết lời thuyết minh cho các trang chưa có nội dung (tiếp tục phần còn thiếu, không ghi đè trang đã soạn)",
                value=True,
                key="ai_narr_only_missing_cb",
            )

            if run_ai_narr_clicked:
                active_keys = build_hybrid_api_keys(user_api_key)
                if not active_keys:
                    st.error(
                        "⚠️ Vui lòng nhập **Khóa API Gemini** ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống)."
                    )
                else:
                    existing_list = _get_all_slide_narrations(len(pages_img))
                    missing_before = sum(1 for n in existing_list if not n.strip())

                    if only_missing_narr and missing_before == 0:
                        st.info(
                            "ℹ️ Tất cả các trang đều đã có lời thuyết minh. Bỏ chọn ô phía trên nếu bạn muốn AI viết lại toàn bộ."
                        )
                    else:
                        ai_progress = st.progress(0)
                        ai_status = st.empty()
                        saved_in_run = [0]

                        def _save_batch_immediately(batch_updates: dict[int, str], _model_used: str):
                            for s_idx, clean_note in batch_updates.items():
                                if 0 <= s_idx < len(pages_img):
                                    _set_slide_narration(s_idx, clean_note, clear_widget=True)
                                    saved_in_run[0] += 1

                        try:
                            generated_notes, _ = generate_ai_narrations(
                                api_keys=active_keys,
                                slide_texts=pages_text,
                                ref_text=ref_combined_cache,
                                style_instruction=narration_style,
                                add_intro_outro=add_intro_outro,
                                progress_callback=lambda p, msg: (
                                    ai_progress.progress(p),
                                    ai_status.text(msg),
                                ),
                                slide_images=pages_img,
                                detail_level=narration_detail_level,
                                existing_notes=existing_list,
                                only_missing=only_missing_narr,
                                batch_callback=_save_batch_immediately,
                            )
                            filled_count = 0
                            for i, txt in enumerate(generated_notes):
                                clean_note = str(txt).strip()
                                _set_slide_narration(i, clean_note, clear_widget=True)
                                if clean_note:
                                    filled_count += 1
                            _bump_narration_widget_version()
                            ref_note = (
                                f" (đã kết hợp {len(ref_combined_cache):,} ký tự tài liệu tham khảo)"
                                if ref_combined_cache
                                else ""
                            )
                            st.session_state["ai_narr_done_msg"] = (
                                f"✅ Đã lưu lời thuyết minh cho {filled_count}/{len(pages_img)} trang{ref_note}!"
                            )
                            st.rerun()
                        except Exception as e:
                            if saved_in_run[0] > 0:
                                _bump_narration_widget_version()
                                st.warning(
                                    f"⚠️ Đã lưu an toàn **{saved_in_run[0]} trang** vừa tạo xong trước khi gặp sự cố. "
                                    "Bạn chỉ cần bấm lại nút **🤖 AI tự động viết lời thuyết minh** để tiếp tục viết bổ sung các trang còn trống."
                                )
                            st.error(f"❌ Lỗi khi gọi Gemini AI: {e}")

            tb2, tb3, tb4 = st.columns([1.4, 1.2, 1.5], vertical_alignment="center")

            with tb2:
                if st.button(
                    "🔊 Tạo âm thanh tất cả trang",
                    width="stretch",
                    key="btn_batch_tts",
                ):
                    items_to_gen = [
                        (i, _get_slide_narration(i).strip())
                        for i in range(len(pages_img))
                        if _get_slide_narration(i).strip()
                    ]
                    if not items_to_gen:
                        st.warning("Chưa có trang nào có lời thoại.")
                    else:
                        a_prog = st.progress(0)
                        a_stat = st.empty()
                        a_stat.text(f"Đang tạo song song âm thanh cho {len(items_to_gen)} trang...")
                        try:
                            audio_map, failed_slides = generate_audio_batch(
                                items_to_gen,
                                voice_profile=voice_profile,
                                rate=speech_rate,
                                engine=tts_engine,
                                pitch_offset=speech_pitch,
                                progress_callback=lambda done, tot, idx: (
                                    a_prog.progress(done / tot),
                                    a_stat.text(
                                        f"Đã tạo {done}/{tot} tệp âm thanh (trang {idx + 1})..."
                                    ),
                                ),
                            )
                            for idx_done, (aud_bytes, aud_ext, used_eng) in audio_map.items():
                                st.session_state.slide_audios[idx_done] = {
                                    "bytes": aud_bytes,
                                    "ext": aud_ext,
                                    "source": f"AI ({used_eng})",
                                }
                            if failed_slides:
                                a_stat.warning(
                                    f"⚠️ Đã tạo {len(audio_map)} tệp âm thanh, nhưng có {len(failed_slides)} trang bị lỗi."
                                )
                                st.error("Chi tiết lỗi tạo âm thanh:\n- " + "\n- ".join(failed_slides))
                            else:
                                a_stat.success(f"✅ Đã tạo xong {len(audio_map)} tệp âm thanh!")
                                st.rerun()
                        except Exception as e:
                            st.error(f"❌ Lỗi trong quá trình tạo âm thanh hàng loạt: {e}")

            with tb3:
                current_notes = _get_all_slide_narrations(len(pages_img))
                if any(n.strip() for n in current_notes):
                    docx_bytes = export_notes_to_docx(lesson_title, current_notes)
                    st.download_button(
                        label="💾 Tải kịch bản (.docx)",
                        data=docx_bytes,
                        file_name="Kich_ban_thuyet_minh.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        width="stretch",
                    )
                else:
                    st.button("💾 Tải kịch bản (.docx)", disabled=True, width="stretch")

            with tb4:
                with st.expander("📂 Nạp kịch bản Word / TXT"):
                    st.caption(
                        "Hỗ trợ `Slide 1:`, `Slide 1.`, `[Slide 1]`, `Trang 1:`, `1.` hoặc **bảng 2 cột** (Cột 1: số Slide, Cột 2: lời giảng)."
                    )
                    uploaded_script = st.file_uploader(
                        "Chọn tệp kịch bản (.docx hoặc .txt)",
                        type=["docx", "txt"],
                        key="manual_script_uploader",
                    )
                    if uploaded_script is not None:
                        script_id = f"{uploaded_script.name}_{uploaded_script.size}"
                        reload_script = st.button("🔄 Nạp lại lời giảng", key="btn_reload_script_file")
                        if st.session_state.get("script_loaded") != script_id or reload_script:
                            try:
                                parsed_notes, matched_count = parse_script_file(
                                    uploaded_script, len(pages_img)
                                )
                                st.session_state["script_loaded"] = script_id
                                if matched_count > 0:
                                    for i, txt in enumerate(parsed_notes):
                                        if txt.strip():
                                            _set_slide_narration(i, txt.strip(), clear_widget=True)
                                    _bump_narration_widget_version()
                                    st.session_state["script_import_done_msg"] = (
                                        f"✅ Đã nạp thành công lời giảng cho **{matched_count}/{len(pages_img)} slide** từ `{uploaded_script.name}`!"
                                    )
                                    st.rerun()
                                else:
                                    st.session_state["script_import_err_msg"] = (
                                        f"⚠️ Không tìm thấy đoạn lời giảng nào khớp với {len(pages_img)} slide trong `{uploaded_script.name}`. "
                                        "Hãy đảm bảo mỗi slide bắt đầu bằng `Slide 1:`, `[Slide 1]`, `Trang 1:`, `1.` hoặc dùng bảng 2 cột (Cột 1: Slide, Cột 2: Nội dung)."
                                    )
                                    st.rerun()
                            except Exception as e:
                                st.error(f"❌ Lỗi khi đọc tệp kịch bản: {e}")

            if "ai_narr_done_msg" in st.session_state:
                st.success(st.session_state.pop("ai_narr_done_msg"))
            if "script_import_done_msg" in st.session_state:
                st.success(st.session_state.pop("script_import_done_msg"))
            if "script_import_err_msg" in st.session_state:
                st.warning(st.session_state.pop("script_import_err_msg"))

        with st.container(border=True):
            g_col1, g_col2 = st.columns([2.6, 1.4], vertical_alignment="center")
            with g_col1:
                if step2_done:
                    st.markdown(
                        '<div class="status-pill ok">✓ Bước 2 đã hoàn tất — Đã mở khóa Bước 3 (Trắc nghiệm - tùy chọn) & Bước 4 (Đóng gói SCORM)</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div class="status-pill warn">○ Hãy soạn lời thuyết minh / tạo âm thanh hoặc bấm xác nhận để mở khóa Bước 3 & Bước 4</div>',
                        unsafe_allow_html=True,
                    )
            with g_col2:
                if not step2_done:
                    if st.button(
                        "✅ Hoàn tất Bước 2 & Tiếp tục",
                        type="primary",
                        width="stretch",
                        key="btn_confirm_step2",
                    ):
                        st.session_state["step2_confirmed"] = True
                        st.session_state["_goto_step"] = "step3"
                        st.rerun()
                else:
                    st.caption("Bạn có thể chuyển sang Tab 3 hoặc đi thẳng sang Tab 4.")

        for idx, img_bytes in enumerate(pages_img):
            saved_aud = st.session_state.slide_audios.get(idx)
            with st.container(border=True):
                c1, c2 = st.columns([1.05, 2.0], gap="medium")
                with c1:
                    st.image(img_bytes, caption=f"Trang {idx + 1}", width="stretch")
                    if saved_aud:
                        st.markdown(
                            '<div class="status-pill ok">✓ Đã có âm thanh</div>',
                            unsafe_allow_html=True,
                        )
                    else:
                        st.markdown(
                            '<div class="status-pill warn">○ Chưa có âm thanh</div>',
                            unsafe_allow_html=True,
                        )
                with c2:
                    cur_ver = int(st.session_state.get("narr_widget_ver", 0))
                    default_val = _get_slide_narration(idx)
                    val = st.text_area(
                        f"Lời thuyết minh trang {idx + 1}",
                        value=default_val,
                        height=125,
                        key=f"ta_narr_v{cur_ver}_{idx}",
                    )
                    _set_slide_narration(idx, val, clear_widget=False)

                    b_col1, b_col2, b_col3 = st.columns([1.4, 1.1, 0.8])
                    with b_col1:
                        if st.button(
                            f"🎙️ Tạo / Cập nhật âm thanh trang {idx + 1}",
                            key=f"btn_gen_aud_{idx}",
                            width="stretch",
                        ):
                            txt = _get_slide_narration(idx).strip()
                            if txt:
                                try:
                                    with st.spinner("Đang tạo file âm thanh..."):
                                        aud_bytes, aud_ext, used_engine = generate_audio_bytes(
                                            txt,
                                            voice_profile=voice_profile,
                                            rate=speech_rate,
                                            engine=tts_engine,
                                            pitch_offset=speech_pitch,
                                        )
                                        if aud_bytes:
                                            st.session_state.slide_audios[idx] = {
                                                "bytes": aud_bytes,
                                                "ext": aud_ext,
                                                "source": f"AI ({used_engine})",
                                            }
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"❌ Lỗi tạo âm thanh trang {idx + 1}: {e}")
                            else:
                                st.warning("Vui lòng nhập lời thoại trước.")

                    with b_col2:
                        if saved_aud:
                            ext = saved_aud.get("ext", "mp3")
                            st.download_button(
                                label=f"⬇️ Tải audio trang {idx + 1}",
                                data=saved_aud["bytes"],
                                file_name=f"slide_{idx + 1}_audio.{ext}",
                                mime=f"audio/{ext}",
                                key=f"dl_aud_{idx}",
                                width="stretch",
                            )
                    with b_col3:
                        if saved_aud:
                            if st.button("🗑️ Xóa", key=f"del_aud_{idx}", width="stretch"):
                                st.session_state.slide_audios.pop(idx, None)
                                st.rerun()

                    if saved_aud:
                        st.caption(
                            f"🎵 Nguồn thoại: **{saved_aud['source']}** *(dùng trực tiếp khi xuất SCORM)*"
                        )
                        st.audio(saved_aud["bytes"], format=f"audio/{saved_aud.get('ext', 'mp3')}")

# ---------- TAB 3: CÂU HỎI TRẮC NGHIỆM ----------
elif active_step == "step3":
    if not step1_done:
        st.markdown(
            '<div class="step-gate-box">🔒 Vui lòng hoàn thành Bước 1: Tải lên tài liệu hoặc nhập gói SCORM trước khi tiếp tục.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🤖 Tạo câu hỏi bằng AI (Đang khóa — cần hoàn thành Bước 1)",
            disabled=True,
            key="btn_locked_tab3_s1",
        )
    elif not step2_done:
        st.markdown(
            '<div class="step-gate-box">🔒 Vui lòng hoàn thành Bước 2 (kiểm tra slide, soạn lời thuyết minh hoặc bấm nút "Hoàn tất Bước 2 & Tiếp tục" tại Tab 2) để mở khóa Bước 3.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🤖 Tạo câu hỏi bằng AI (Đang khóa — cần hoàn thành Bước 2)",
            disabled=True,
            key="btn_locked_tab3_s2",
        )
    else:
        num_slides = len(pages_img)
        st.session_state.quizzes = [
            normalize_quiz_item(q, num_slides) for q in st.session_state.get("quizzes", [])
        ]

        with st.container(border=True):
            st.markdown("**🧰 Thanh công cụ Câu hỏi trắc nghiệm**")
            qt1, qt2, qt3, qt4, qt5 = st.columns(
                [0.8, 1.55, 1.05, 1.15, 1.25], vertical_alignment="bottom"
            )
            with qt1:
                num_ai_q = st.number_input("Số câu AI", min_value=1, max_value=20, value=5)
            with qt2:
                if st.button(
                    "🤖 Tạo câu hỏi bằng AI",
                    type="primary",
                    width="stretch",
                    key="btn_ai_quiz",
                ):
                    active_keys = build_hybrid_api_keys(user_api_key)
                    if not active_keys:
                        st.error(
                            "⚠️ Vui lòng nhập **Khóa API Gemini** ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống)."
                        )
                    else:
                        with st.spinner("Gemini AI đang biên soạn câu hỏi trắc nghiệm..."):
                            try:
                                ai_qs, _ = generate_ai_quizzes(
                                    api_keys=active_keys,
                                    slide_texts=pages_text,
                                    ref_text=ref_combined_cache,
                                    num_questions=int(num_ai_q),
                                )
                                st.session_state.quizzes.extend(ai_qs)
                                st.session_state["quiz_max_count_auto"] = True
                                st.session_state["quiz_ai_done_msg"] = (
                                    f"✅ Đã thêm {len(ai_qs)} câu hỏi trắc nghiệm!"
                                )
                                st.rerun()
                            except Exception as e:
                                st.error(f"❌ Lỗi tạo câu hỏi AI: {e}")
            with qt3:
                if st.button("➕ Thêm thủ công", width="stretch", key="btn_add_manual_quiz"):
                    st.session_state.quizzes.append(
                        {
                            "question": "",
                            "options": ["Đáp án A", "Đáp án B", "Đáp án C", "Đáp án D"],
                            "answer": 0,
                            "explanation": "",
                            "included": True,
                            "insert_after_slide": num_slides,
                        }
                    )
                    st.session_state["quiz_max_count_auto"] = True
                    st.rerun()
            with qt4:
                st.download_button(
                    label="📄 File Word mẫu",
                    data=create_sample_quiz_docx(),
                    file_name="Mau_cau_hoi_trac_nghiem.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch",
                    key="dl_sample_quiz_docx",
                )
            with qt5:
                exportable_quizzes = [q for q in st.session_state.quizzes if q["question"].strip()]
                if exportable_quizzes:
                    quiz_docx_bytes = export_quizzes_to_docx(
                        lesson_title,
                        exportable_quizzes,
                        pass_percent=int(st.session_state.get("pass_percent_slider", 80)),
                    )
                    st.download_button(
                        label="💾 Xuất ra Word (.docx)",
                        data=quiz_docx_bytes,
                        file_name="Cau_hoi_trac_nghiem.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        width="stretch",
                        key="dl_export_quiz_docx",
                    )
                else:
                    st.button("💾 Xuất ra Word (.docx)", disabled=True, width="stretch")

            with st.expander("📥 Nhập danh sách câu hỏi từ file Word (.docx — tô đậm đáp án đúng)", expanded=False):
                st.caption(
                    "Nhận diện tự động `Câu 1:`, `1.`, `Bài 1:` và phương án `A.`, `B.`, `C.`, `D.` (riêng dòng hoặc chung hàng). "
                    "**Tô đậm (Bold)** phương án đúng; dòng `Giải thích:` bên dưới là tùy chọn."
                )
                uploaded_quiz_docx = st.file_uploader(
                    "Chọn tệp Word (.docx) chứa danh sách câu hỏi trắc nghiệm",
                    type=["docx"],
                    key="quiz_docx_uploader",
                )
                imp_mode = st.radio(
                    "Chế độ nhập vào danh sách câu hỏi:",
                    options=["append", "overwrite"],
                    format_func=lambda m: (
                        "Thêm nối tiếp vào danh sách đang có"
                        if m == "append"
                        else "Ghi đè toàn bộ danh sách câu hỏi cũ"
                    ),
                    horizontal=True,
                    key="quiz_docx_import_mode",
                )
                if uploaded_quiz_docx is not None:
                    if st.button(
                        "📥 Nhập câu hỏi từ tệp Word",
                        type="primary",
                        key="btn_import_quiz_docx",
                    ):
                        try:
                            imported_qs, imp_warnings = import_quizzes_from_docx(
                                uploaded_quiz_docx, num_slides=num_slides
                            )
                            if imp_mode == "overwrite":
                                st.session_state.quizzes = imported_qs
                                _clear_quiz_widget_state()
                            else:
                                st.session_state.quizzes.extend(imported_qs)
                            st.session_state["quiz_max_count_auto"] = True
                            st.session_state["quiz_docx_import_msg"] = (
                                f"✅ Đã nhập thành công **{len(imported_qs)} câu hỏi** từ `{uploaded_quiz_docx.name}` "
                                f"({'ghi đè' if imp_mode == 'overwrite' else 'thêm nối tiếp'})."
                            )
                            st.session_state["quiz_docx_import_warnings"] = imp_warnings
                            st.rerun()
                        except ValueError as e:
                            st.error(f"❌ Không thể nhập câu hỏi: {e}")
                        except Exception as e:
                            st.error(f"❌ Lỗi khi đọc tệp Word: {e}")

            if "quiz_ai_done_msg" in st.session_state:
                st.success(st.session_state.pop("quiz_ai_done_msg"))
            if "quiz_docx_import_msg" in st.session_state:
                st.success(st.session_state.pop("quiz_docx_import_msg"))
            if st.session_state.get("quiz_docx_import_warnings"):
                st.warning(
                    "⚠️ Lưu ý khi nhập từ Word:\n- "
                    + "\n- ".join(st.session_state.pop("quiz_docx_import_warnings"))
                )

        if not st.session_state.quizzes:
            st.info(
                "Chưa có câu hỏi trắc nghiệm nào. Bạn có thể bấm **🤖 Tạo câu hỏi bằng AI**, **➕ Thêm thủ công** hoặc **📥 Nhập từ file Word (.docx)**."
            )
        else:
            for q_idx, q_item in enumerate(st.session_state.quizzes):
                with st.container(border=True):
                    h_col1, h_col2, h_col3 = st.columns([1.8, 2.4, 0.8], vertical_alignment="center")
                    with h_col1:
                        q_item["included"] = st.checkbox(
                            f"Đưa Câu {q_idx + 1} vào SCORM",
                            value=bool(q_item.get("included", True)),
                            key=f"q_inc_{q_idx}",
                        )
                    with h_col2:
                        ans_letter = chr(65 + q_item["answer"])
                        ans_preview = html.escape(q_item["options"][q_item["answer"]][:55])
                        st.markdown(
                            f'<div class="quiz-answer-badge">✓ Đáp án đúng: {ans_letter}. {ans_preview}</div>',
                            unsafe_allow_html=True,
                        )
                    with h_col3:
                        if st.button("🗑️ Xóa", key=f"del_q_{q_idx}", width="stretch"):
                            st.session_state.quizzes.pop(q_idx)
                            st.session_state["quiz_max_count_auto"] = True
                            _clear_quiz_widget_state()
                            st.rerun()

                    q_item["question"] = st.text_input(
                        f"Nội dung câu hỏi {q_idx + 1}",
                        value=q_item["question"],
                        key=f"q_text_{q_idx}",
                    )

                    opt_cols = st.columns(4)
                    for o_idx in range(4):
                        with opt_cols[o_idx]:
                            opt_lbl = f"Lựa chọn {chr(65 + o_idx)}" + (
                                " ✓" if o_idx == q_item["answer"] else ""
                            )
                            q_item["options"][o_idx] = st.text_input(
                                opt_lbl,
                                value=q_item["options"][o_idx],
                                key=f"q_{q_idx}_opt_{o_idx}",
                            )
                    q_item["answer"] = st.radio(
                        f"Đáp án đúng cho câu {q_idx + 1}:",
                        options=[0, 1, 2, 3],
                        format_func=lambda x: f"Lựa chọn {chr(65 + x)}",
                        index=q_item["answer"],
                        horizontal=True,
                        key=f"q_ans_{q_idx}",
                    )
                    q_item["explanation"] = st.text_input(
                        f"Giải thích ngắn gọn câu {q_idx + 1} (tùy chọn)",
                        value=q_item.get("explanation", ""),
                        key=f"q_exp_{q_idx}",
                    )

# ---------- TAB 4: ĐÓNG GÓI SCORM ----------
else:
    if not step1_done:
        st.markdown(
            '<div class="step-gate-box">🔒 Vui lòng hoàn thành Bước 1: Tải lên tài liệu hoặc nhập gói SCORM trước khi tiếp tục.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip) (Đang khóa — cần hoàn thành Bước 1)",
            disabled=True,
            key="btn_locked_tab4_s1",
        )
    elif not step2_done:
        st.markdown(
            '<div class="step-gate-box">🔒 Vui lòng hoàn thành Bước 2 (soạn lời thuyết minh / tạo âm thanh hoặc bấm nút "Hoàn tất Bước 2 & Tiếp tục" tại Tab 2) trước khi đóng gói SCORM.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip) (Đang khóa — cần hoàn thành Bước 2)",
            disabled=True,
            key="btn_locked_tab4_s2",
        )
    else:
        num_slides = len(pages_img)
        st.session_state.quizzes = [
            normalize_quiz_item(q, num_slides) for q in st.session_state.get("quizzes", [])
        ]

        cfg_left, cfg_right = st.columns([1.25, 1.0], gap="large")

        with cfg_left:
            with st.container(border=True):
                st.markdown("#### 📍 Cấu hình vị trí chèn câu hỏi trắc nghiệm")

                pass_percent = st.slider(
                    "Điểm đạt trắc nghiệm (%)",
                    min_value=50,
                    max_value=100,
                    step=5,
                    key="pass_percent_slider",
                )
                strict_progression = st.checkbox(
                    "Bắt buộc học viên xem/nghe hết nội dung trang hiện tại mới được chuyển sang trang sau",
                    key="strict_progression_cb",
                    help="Slide có âm thanh sẽ chống tua nhanh và bắt buộc nghe hết; slide không có âm thanh sẽ đếm ngược đọc tối thiểu 5 giây.",
                )

                st.divider()

                selected_valid_count = sum(
                    1
                    for q in st.session_state.quizzes
                    if q["question"].strip() and q.get("included", True)
                )
                if (
                    st.session_state.get("quiz_max_count_auto", True)
                    or "quiz_max_count" not in st.session_state
                ):
                    st.session_state["quiz_max_count"] = selected_valid_count
                else:
                    st.session_state["quiz_max_count"] = max(
                        0, min(int(st.session_state["quiz_max_count"]), selected_valid_count)
                    )

                if st.session_state.quizzes:
                    sel_c1, sel_c2 = st.columns(2)
                    with sel_c1:
                        if st.button("☑️ Chọn tất cả câu hỏi", width="stretch", key="btn_sel_all_q"):
                            for i, q_item in enumerate(st.session_state.quizzes):
                                q_item["included"] = True
                                st.session_state[f"q_inc_{i}"] = True
                            st.session_state["quiz_max_count_auto"] = True
                            st.rerun()
                    with sel_c2:
                        if st.button("⬜ Bỏ chọn tất cả", width="stretch", key="btn_desel_all_q"):
                            for i, q_item in enumerate(st.session_state.quizzes):
                                q_item["included"] = False
                                st.session_state[f"q_inc_{i}"] = False
                            st.session_state["quiz_max_count"] = 0
                            st.session_state["quiz_max_count_auto"] = False
                            st.rerun()

                    if selected_valid_count > 0:
                        st.number_input(
                            f"Số lượng câu hỏi đưa vào bài giảng SCORM (tối đa {selected_valid_count} câu đang chọn)",
                            min_value=0,
                            max_value=selected_valid_count,
                            step=1,
                            key="quiz_max_count",
                            on_change=lambda: st.session_state.__setitem__(
                                "quiz_max_count_auto", False
                            ),
                        )
                    else:
                        st.info("Hiện không có câu hỏi nào được chọn — bài giảng sẽ xuất ở chế độ chỉ slide & thuyết minh.")

                    quiz_insert_mode = st.radio(
                        "Chọn cách chèn câu hỏi vào bài giảng SCORM:",
                        options=["end", "even", "custom"],
                        format_func=lambda m: INSERT_MODE_LABELS[m],
                        key="quiz_insert_mode",
                    )

                    if quiz_insert_mode == "even":
                        st.session_state["quiz_every_n_slides"] = max(
                            1,
                            min(
                                int(st.session_state.get("quiz_every_n_slides", 2)),
                                max(1, num_slides),
                            ),
                        )
                        st.number_input(
                            "Số N — Tự động chèn câu hỏi sau mỗi N slide:",
                            min_value=1,
                            max_value=max(1, num_slides),
                            step=1,
                            key="quiz_every_n_slides",
                            help="Ví dụ N = 2 sẽ chèn câu hỏi sau Slide 2, Slide 4, Slide 6... Các câu còn dư sẽ ở cuối bài.",
                        )
                    elif quiz_insert_mode == "custom":
                        st.caption(
                            "Chọn chính xác từng câu hỏi sẽ xuất hiện sau Slide số mấy, hoặc gán nhanh theo danh sách / cả nhóm."
                        )
                        pos_c1, pos_c2 = st.columns([2.5, 1.0], vertical_alignment="bottom")
                        with pos_c1:
                            quick_positions_str = st.text_input(
                                "Gán nhanh vị trí theo thứ tự câu (VD: 2, 3, 5)",
                                placeholder="VD: 2, 3, 5",
                                key="quick_slide_positions_input",
                            )
                        with pos_c2:
                            if st.button("Áp dụng", width="stretch", key="btn_apply_positions"):
                                parsed_pos = [
                                    max(1, min(int(m), num_slides))
                                    for m in re.findall(r"\d+", quick_positions_str)
                                ]
                                if not parsed_pos:
                                    st.warning("Vui lòng nhập ít nhất một số thứ tự slide hợp lệ.")
                                else:
                                    active_indices = [
                                        i
                                        for i, q_item in enumerate(st.session_state.quizzes)
                                        if q_item["question"].strip() and q_item.get("included", True)
                                    ]
                                    for pos_idx, q_i in enumerate(active_indices):
                                        target_s = (
                                            parsed_pos[pos_idx]
                                            if pos_idx < len(parsed_pos)
                                            else parsed_pos[-1]
                                        )
                                        st.session_state.quizzes[q_i]["insert_after_slide"] = target_s
                                        st.session_state[f"q_pos_{q_i}"] = target_s
                                    st.success(
                                        f"Đã cập nhật vị trí chèn cho {len(active_indices)} câu hỏi."
                                    )
                                    st.rerun()

                        grp_c1, grp_c2 = st.columns([2.5, 1.0], vertical_alignment="bottom")
                        slide_options = list(range(1, num_slides + 1))
                        with grp_c1:
                            group_target_slide = st.selectbox(
                                "Hoặc gán toàn bộ nhóm câu hỏi đang chọn vào sau Slide:",
                                options=slide_options,
                                index=len(slide_options) - 1,
                                format_func=lambda s: f"Slide {s}" + (" (Cuối bài)" if s == num_slides else ""),
                                key="group_target_slide_select",
                            )
                        with grp_c2:
                            if st.button("Gán nhóm", width="stretch", key="btn_apply_group_slide"):
                                for q_i, q_item in enumerate(st.session_state.quizzes):
                                    if q_item["question"].strip() and q_item.get("included", True):
                                        q_item["insert_after_slide"] = group_target_slide
                                        st.session_state[f"q_pos_{q_i}"] = group_target_slide
                                st.rerun()

                        for q_i, q_item in enumerate(st.session_state.quizzes):
                            if not (q_item["question"].strip() and q_item.get("included", True)):
                                continue
                            cur_pos = max(
                                1, min(int(q_item.get("insert_after_slide", num_slides)), num_slides)
                            )
                            q_short = q_item["question"][:42] + (
                                "..." if len(q_item["question"]) > 42 else ""
                            )
                            q_item["insert_after_slide"] = st.selectbox(
                                f"Câu hỏi {q_i + 1}: {q_short}",
                                options=slide_options,
                                index=slide_options.index(cur_pos),
                                format_func=lambda s: f"Chèn sau Slide {s}"
                                + (" (Cuối bài)" if s == num_slides else ""),
                                key=f"q_pos_{q_i}",
                            )
                else:
                    st.info(
                        "✨ Bài giảng hiện chưa có câu hỏi trắc nghiệm (Bước 3 là tùy chọn). "
                        "Bạn vẫn có thể bấm **Đóng gói & Xuất tệp SCORM** ngay bên phải."
                    )

        with cfg_right:
            with st.container(border=True):
                st.markdown("#### 📋 Tóm tắt cấu trúc bài giảng")

                all_quizzes_norm = [
                    normalize_quiz_item(q, num_slides) for q in st.session_state.quizzes
                ]
                max_q_cfg = int(st.session_state.get("quiz_max_count", selected_valid_count))
                preview_active_quizzes = get_active_scorm_quizzes(
                    all_quizzes_norm,
                    max_count=max_q_cfg,
                    num_slides=num_slides,
                )
                export_insert_mode = st.session_state.get("quiz_insert_mode", "end")
                export_every_n = int(st.session_state.get("quiz_every_n_slides", 2))
                preview_steps = build_scorm_steps(
                    [{"image": f"assets/slide_{i + 1}.png"} for i in range(num_slides)],
                    preview_active_quizzes,
                    insert_mode=export_insert_mode,
                    every_n_slides=export_every_n,
                )

                slide_notes_export = _get_all_slide_narrations(num_slides)
                notes_filled = sum(1 for n in slide_notes_export if n.strip())
                ready_audio = sum(
                    1
                    for i in range(num_slides)
                    if st.session_state.slide_audios.get(i, {}).get("bytes")
                )
                pending_audio = sum(
                    1
                    for i in range(num_slides)
                    if not st.session_state.slide_audios.get(i, {}).get("bytes")
                    and slide_notes_export[i].strip()
                )

                st.markdown(
                    f"""
                    <div class="summary-grid">
                      <div class="summary-item"><strong>Tên bài giảng:</strong> {html.escape(lesson_title)}</div>
                      <div class="summary-item"><strong>Chuẩn xuất:</strong> SCORM 2004 (3rd Ed)</div>
                      <div class="summary-item"><strong>Tổng số trang:</strong> {num_slides} slide</div>
                      <div class="summary-item"><strong>Số slide đã có lời thuyết minh / phụ đề:</strong> {notes_filled} / {num_slides} slide</div>
                      <div class="summary-item"><strong>Âm thanh sẵn có:</strong> {ready_audio} (tạo thêm {pending_audio})</div>
                      <div class="summary-item"><strong>Trắc nghiệm chèn:</strong> {len(preview_active_quizzes)} câu (Đạt ≥ {pass_percent}%)</div>
                      <div class="summary-item"><strong>Học tuần tự (Strict Lock):</strong> {'Bật' if strict_progression else 'Tắt'}</div>
                      <div class="summary-item"><strong>Tổng bước học:</strong> {len(preview_steps)} bước</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                st.markdown("**🗺️ Sơ đồ xem trước thứ tự trình chiếu:**")
                st.markdown(
                    format_steps_preview_html(preview_steps),
                    unsafe_allow_html=True,
                )

                st.divider()
                if st.button(
                    "🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip)",
                    type="primary",
                    width="stretch",
                    key="btn_export_scorm_zip",
                ):
                    progress_bar = st.progress(0)
                    status_text = st.empty()

                    try:
                        with tempfile.TemporaryDirectory() as tmp_dir:
                            assets_dir = os.path.join(tmp_dir, "assets")
                            media_dir = os.path.join(tmp_dir, "media")
                            os.makedirs(assets_dir, exist_ok=True)
                            os.makedirs(media_dir, exist_ok=True)

                            slides_meta = []
                            project_slides_meta = []
                            asset_files = []
                            export_audio_errors = []
                            export_fallback_warnings = []
                            total = len(pages_img)

                            missing_audio_items = [
                                (idx, slide_notes_export[idx].strip())
                                for idx in range(total)
                                if not (
                                    st.session_state.slide_audios.get(idx)
                                    and st.session_state.slide_audios[idx].get("bytes")
                                )
                                and slide_notes_export[idx].strip()
                            ]
                            generated_audio_map = {}
                            if missing_audio_items:
                                status_text.text(
                                    f"Đang tạo song song âm thanh cho {len(missing_audio_items)} trang..."
                                )
                                generated_audio_map, export_audio_errors = generate_audio_batch(
                                    missing_audio_items,
                                    voice_profile=voice_profile,
                                    rate=speech_rate,
                                    engine=tts_engine,
                                    pitch_offset=speech_pitch,
                                    progress_callback=lambda done, tot, idx: progress_bar.progress(
                                        0.5 * (done / tot)
                                    ),
                                )

                            for idx, img_bytes in enumerate(pages_img):
                                status_text.text(f"Đang đóng gói trang {idx + 1}/{total}...")
                                img_ext = _detect_image_ext(img_bytes)
                                img_rel = f"assets/slide_{idx + 1}.{img_ext}"
                                with open(os.path.join(assets_dir, f"slide_{idx + 1}.{img_ext}"), "wb") as f:
                                    f.write(img_bytes)
                                asset_files.append(img_rel)

                                note_txt = slide_notes_export[idx].strip()
                                saved_aud = st.session_state.slide_audios.get(idx)
                                audio_rel = None
                                audio_ext = ""
                                audio_source = ""

                                if saved_aud and saved_aud.get("bytes"):
                                    audio_ext = saved_aud.get("ext", "mp3").lstrip(".") or "mp3"
                                    audio_source = saved_aud.get("source", "")
                                    audio_rel = f"media/slide_{idx + 1}.{audio_ext}"
                                    with open(
                                        os.path.join(media_dir, f"slide_{idx + 1}.{audio_ext}"), "wb"
                                    ) as f:
                                        f.write(saved_aud["bytes"])
                                    asset_files.append(audio_rel)
                                elif idx in generated_audio_map:
                                    aud_bytes, aud_ext, used_eng = generated_audio_map[idx]
                                    audio_ext = aud_ext.lstrip(".") or "mp3"
                                    audio_source = f"AI ({used_eng})"
                                    audio_rel = f"media/slide_{idx + 1}.{audio_ext}"
                                    with open(
                                        os.path.join(media_dir, f"slide_{idx + 1}.{audio_ext}"), "wb"
                                    ) as f:
                                        f.write(aud_bytes)
                                    asset_files.append(audio_rel)
                                    if voice_profile in ("north_piper_female", "north_piper_male") and "dự phòng" in used_eng:
                                        export_fallback_warnings.append(
                                            f"Trang {idx + 1}: Không tải được model Piper AI nên đã chuyển sang {used_eng}."
                                        )

                                slides_meta.append({
                                    "image": img_rel,
                                    "audio": audio_rel,
                                    "note": note_txt,
                                    "narration": note_txt,
                                    "subtitle": note_txt,
                                })
                                project_slides_meta.append({
                                    "index": idx,
                                    "image": img_rel,
                                    "text": pages_text[idx] if idx < len(pages_text) else "",
                                    "note": note_txt,
                                    "audio": audio_rel,
                                    "audio_ext": audio_ext,
                                    "audio_source": audio_source,
                                })
                                progress_bar.progress(
                                    0.5 + 0.5 * ((idx + 1) / total)
                                    if missing_audio_items
                                    else (idx + 1) / total
                                )

                            status_text.text("Đang tạo gói SCORM 2004...")
                            zip_buf = package_scorm_zip(
                                lesson_title=lesson_title,
                                slides_meta=slides_meta,
                                project_slides_meta=project_slides_meta,
                                asset_files=asset_files,
                                tmp_dir=tmp_dir,
                                active_scorm_quizzes=preview_active_quizzes,
                                all_quizzes_norm=all_quizzes_norm,
                                export_insert_mode=export_insert_mode,
                                export_every_n=export_every_n,
                                max_q_cfg=max_q_cfg,
                                pass_percent=pass_percent,
                                require_audio_finish=strict_progression,
                                strict_progression=strict_progression,
                                settings={
                                    "pass_percent": pass_percent,
                                    "require_audio_finish": strict_progression,
                                    "strict_progression": strict_progression,
                                    "img_dpi": img_dpi,
                                    "tts_engine": tts_engine,
                                    "voice_profile": voice_profile,
                                    "speech_rate": speech_rate,
                                    "speech_pitch": speech_pitch,
                                    "narration_style": narration_style,
                                    "add_intro_outro": add_intro_outro,
                                },
                            )

                        if export_audio_errors:
                            status_text.warning(
                                "⚠️ Đã đóng gói SCORM 2004 nhưng một số trang không tạo được âm thanh."
                            )
                            st.error(
                                "Các trang bị lỗi âm thanh khi đóng gói:\n- "
                                + "\n- ".join(export_audio_errors)
                            )
                        elif export_fallback_warnings:
                            status_text.warning(
                                "⚠️ Đã đóng gói SCORM 2004, nhưng một số trang đã tự chuyển sang giọng Google (nữ)."
                            )
                            st.warning("\n- ".join(export_fallback_warnings))
                        else:
                            status_text.success(
                                "✅ Hoàn tất! Bạn có thể tải xuống gói SCORM 2004 bên dưới."
                            )
                        st.download_button(
                            label="⬇️ Tải xuống gói SCORM 2004 (.zip)",
                            data=zip_buf,
                            file_name="SCORM_2004_Lesson.zip",
                            mime="application/zip",
                            type="primary",
                            width="stretch",
                        )
                    except Exception as e:
                        st.error(f"❌ Lỗi khi đóng gói SCORM 2004: {e}")

st.markdown(
    """
    <div class="footer-copyright">
      © 2026 <strong>Tạo gói SCORM 2004 AI Bro</strong> • Hỗ trợ chuyển đổi bài giảng PDF, tạo thuyết minh AI & đóng gói chuẩn SCORM 2004 (Phiên bản 3).<br/>
      Lưu ý: Người dùng tự chịu trách nhiệm về bản quyền nội dung tài liệu tải lên và bảo mật khóa API cá nhân.
    </div>
    """,
    unsafe_allow_html=True,
)
