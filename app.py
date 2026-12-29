import os
import re
import sys
import tempfile

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import fitz  # PyMuPDF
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

st.markdown(
    """
    <style>
      .block-container {
        padding-top: 0.45rem !important;
        padding-bottom: 1.5rem !important;
        max-width: 1280px;
      }
      header[data-testid="stHeader"] {
        height: 1.5rem !important;
        background: transparent !important;
      }
      [data-testid="stAppDeployButton"] {
        display: none !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > span {
        font-size: 0 !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > span::after {
        content: "Kéo và thả tệp vào đây";
        font-size: 0.92rem !important;
        font-weight: 500;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > small {
        font-size: 0 !important;
      }
      [data-testid="stFileUploaderDropzoneInstructions"] > div > small::after {
        content: "Giới hạn tối đa 200MB mỗi tệp";
        font-size: 0.8rem !important;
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
        font-weight: 500;
        text-align: center;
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
        font-size: 1.22rem;
        font-weight: 800;
        letter-spacing: 0.015em;
        line-height: 1.25;
        white-space: nowrap;
        text-align: center;
        margin: 0 auto;
        background: linear-gradient(90deg, #1d4ed8 0%, #0284c7 52%, #7c3aed 100%);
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
        font-size: 0.84rem;
        font-weight: 700;
        color: #0369a1;
        background: rgba(14, 165, 233, 0.12);
        border: 1px solid rgba(2, 132, 199, 0.28);
        border-radius: 999px;
        padding: 0.22rem 0.78rem;
        line-height: 1.3;
        margin: 0.1rem auto 0.8rem auto;
      }
      div[data-testid="stMarkdownContainer"] p,
      div[data-testid="stMarkdownContainer"] li {
        line-height: 1.52 !important;
        margin-bottom: 0.42rem !important;
      }
      div[data-testid="stCaptionContainer"] p {
        line-height: 1.42 !important;
        margin-bottom: 0.25rem !important;
      }
      section[data-testid="stSidebar"] hr,
      .main hr {
        margin: 0.9rem 0 !important;
      }
      div[data-testid="stVerticalBlock"] {
        gap: 0.85rem !important;
      }
      section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {
        gap: 0.75rem !important;
      }
      .app-hero {
        padding: 0.8rem 1.15rem;
        border-radius: 12px;
        background: linear-gradient(135deg, rgba(37, 99, 235, 0.12), rgba(14, 165, 233, 0.08));
        border: 1px solid rgba(59, 130, 246, 0.25);
        margin-top: 0;
        margin-bottom: 0.4rem;
      }
      .app-hero-title {
        margin: 0;
        font-size: 1.18rem;
        font-weight: 700;
        line-height: 1.3;
        letter-spacing: -0.01em;
      }
      .app-hero-sub {
        margin: 0.35rem 0 0 0;
        font-size: 0.92rem;
        opacity: 0.85;
        line-height: 1.45;
      }
      .sidebar-title {
        margin: 0 0 0.35rem 0;
        padding: 0;
        font-size: 1.15rem;
        font-weight: 700;
        line-height: 1.35;
      }
      .sidebar-section-title {
        font-size: 0.82rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        opacity: 0.8;
        margin: 0.2rem 0 0.35rem 0;
        padding-bottom: 0.25rem;
        border-bottom: 1px solid rgba(128, 128, 128, 0.2);
        line-height: 1.35;
      }
      div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 10px !important;
      }
      .stButton > button,
      .stDownloadButton > button {
        border-radius: 8px !important;
        font-weight: 600 !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
      }
      [data-testid="stExpander"] summary p {
        white-space: nowrap !important;
      }
      .footer-copyright {
        margin-top: 1.4rem;
        padding: 0.75rem 1rem;
        border-top: 1px solid rgba(128, 128, 128, 0.22);
        text-align: center;
        font-size: 0.82rem;
        line-height: 1.35;
        color: #64748b;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

NARRATION_STYLE_OPTIONS = [
    "Sư phạm chuẩn mực, giải thích rõ ràng, khai thác sâu định nghĩa và ví dụ từ tài liệu tham khảo (khoảng 4-6 câu/slide)",
    "Ngắn gọn, súc tích, chắt lọc ý chính từ slide và tài liệu (khoảng 2-3 câu/slide)",
    "Giảng giải chuyên sâu, phân tích kỹ thuật ngữ và dẫn chứng từ tài liệu tham khảo (khoảng 6-8 câu/slide)",
]

TTS_ENGINE_OPTIONS = [
    ("Google tiếng Việt (Miễn phí, liền mạch)", "gtts"),
    ("Tự động (Ưu tiên Microsoft, lỗi chuyển Google)", "edge_auto"),
    ("Microsoft Edge TTS (edge-tts — Miễn phí, giọng Neural)", "edge_only"),
    ("Google Translate TTS (gTTS — Miễn phí, siêu nhẹ, ổn định)", "gtts_direct"),
]

VOICE_PROFILE_OPTIONS = [
    ("Tiếng Việt: Nữ - Tự nhiên (Google / Hoài My)", "female_std"),
    ("Tiếng Việt: Nữ - Sáng, trẻ trung (Hoài My)", "female_bright"),
    ("Tiếng Việt: Nam - Chuẩn mực (Nam Minh)", "male_std"),
    ("Tiếng Việt: Nam - Trầm ấm (Nam Minh)", "male_deep"),
    ("Tiếng Anh (Mỹ): Nữ - Jenny (en-US-JennyNeural)", "en_us_jenny"),
    ("Tiếng Anh (Mỹ): Nam - Guy (en-US-GuyNeural)", "en_us_guy"),
    ("Tiếng Anh (Mỹ): Nữ - Aria (en-US-AriaNeural)", "en_us_aria"),
    ("Tiếng Anh (Anh): Nữ - Sonia (en-GB-SoniaNeural)", "en_gb_sonia"),
    ("Tiếng Anh (Anh): Nam - Ryan (en-GB-RyanNeural)", "en_gb_ryan"),
]

SPEECH_RATE_OPTIONS = ["-30%", "-20%", "-10%", "+0%", "+10%", "+20%", "+30%"]
IMG_DPI_OPTIONS = [120, 150, 200]


def _clear_quiz_widget_state():
    for k in list(st.session_state.keys()):
        if k.startswith(("q_text_", "q_ans_", "q_exp_", "q_inc_", "q_pos_")) or re.match(
            r"^q_\d+_opt_\d+$", k
        ):
            st.session_state.pop(k, None)


def _clear_note_widget_state():
    for k in list(st.session_state.keys()):
        if re.match(r"^note_\d+$", k):
            st.session_state.pop(k, None)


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

    valid_voices = [x[1] for x in VOICE_PROFILE_OPTIONS]
    if settings.get("voice_profile") in valid_voices:
        st.session_state["voice_profile_select"] = next(
            x for x in VOICE_PROFILE_OPTIONS if x[1] == settings["voice_profile"]
        )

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
    if "require_audio_finish" in settings:
        st.session_state["require_audio_finish_cb"] = bool(settings["require_audio_finish"])

    _clear_note_widget_state()
    _clear_quiz_widget_state()

    st.session_state["pages_img"] = payload["pages_img"]
    st.session_state["pages_text"] = payload["pages_text"]
    st.session_state["slide_audios"] = payload["slide_audios"]
    for i, note_txt in enumerate(payload["notes"]):
        st.session_state[f"note_{i}"] = note_txt

    st.session_state["quizzes"] = payload["quizzes"]
    qcfg = payload["quiz_config"]
    st.session_state["quiz_insert_mode"] = qcfg["insert_mode"]
    st.session_state["quiz_every_n_slides"] = qcfg["every_n_slides"]
    st.session_state["quiz_max_count"] = qcfg["max_count"]
    st.session_state["quiz_max_count_auto"] = False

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


st.session_state.setdefault("lesson_title_input", "Bài giảng điện tử SCORM 2004")
st.session_state.setdefault("narration_style_select", NARRATION_STYLE_OPTIONS[0])
st.session_state.setdefault("add_intro_outro_cb", True)
st.session_state.setdefault("tts_engine_select", TTS_ENGINE_OPTIONS[0])
st.session_state.setdefault("voice_profile_select", VOICE_PROFILE_OPTIONS[0])
st.session_state.setdefault("speech_rate_slider", "+0%")
st.session_state.setdefault("speech_pitch_slider", 0)
st.session_state.setdefault("img_dpi_select", 150)
st.session_state.setdefault("pass_percent_slider", 80)
st.session_state.setdefault("require_audio_finish_cb", False)
st.session_state.setdefault("quiz_insert_mode", "end")
st.session_state.setdefault("quiz_every_n_slides", 2)
st.session_state.setdefault("quiz_max_count_auto", True)
st.session_state.setdefault("project_source", None)

_apply_pending_scorm_import()

st.markdown(
    """
    <div class="app-hero">
      <div class="app-hero-title">🎓 Tạo gói SCORM 2004 AI Bro</div>
      <p class="app-hero-sub">Chuyển đổi bài giảng PDF thành khóa học SCORM 2004 chuẩn LMS với lời thuyết minh AI, giọng đọc tự nhiên và bài kiểm tra trắc nghiệm.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.expander("📖 Hướng dẫn nhanh (4 bước)", expanded=False):
    st.markdown(
        """
        - **Bước 1 – Cấu hình bên trái:** Nhập tên bài giảng, điền **Khóa API Gemini** (nếu cần), chọn phong cách giảng và giọng đọc.
        - **Bước 2 – Tải tài liệu hoặc mở gói SCORM:** Tải tệp bài giảng `.pdf` & tài liệu tham khảo, **hoặc** chuyển sang thẻ **Mở / Nhập gói SCORM (.zip)** để chỉnh sửa tiếp bài giảng đã xuất.
        - **Bước 3 – Biên tập lời thoại & Âm thanh:** Bấm **🤖 AI tự động viết lời thuyết minh**, chỉnh sửa trực tiếp hoặc tạo âm thanh cho từng trang.
        - **Bước 4 – Trắc nghiệm & Xuất SCORM:** Tạo/chỉnh sửa câu hỏi, xuất Word (`.docx`), chọn vị trí chèn xen kẽ hoặc cuối bài rồi bấm **🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip)**.
        """
    )

with st.sidebar:
    lesson_title = st.text_input("Tên bài giảng", key="lesson_title_input")

    st.divider()
    st.markdown('<p class="sidebar-section-title">🤖 Trí tuệ nhân tạo</p>', unsafe_allow_html=True)
    system_pool = get_system_api_keys()
    user_api_key = st.text_input(
        "Khóa API Gemini cá nhân" + (" (Tùy chọn)" if system_pool else ""),
        type="password",
        placeholder="AIzaSy...",
        help="Nhập khóa cá nhân nếu bạn muốn dùng hạn mức riêng.",
    )
    if not system_pool:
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
    st.markdown('<p class="sidebar-section-title">🔊 Giọng đọc & Đóng gói</p>', unsafe_allow_html=True)
    tts_engine = st.selectbox(
        "Bộ tạo giọng đọc AI (Miễn phí)",
        options=TTS_ENGINE_OPTIONS,
        format_func=lambda x: x[0],
        key="tts_engine_select",
    )[1]

    voice_profile = st.selectbox(
        "Giọng đọc (Nam / Nữ & Sắc thái)",
        options=VOICE_PROFILE_OPTIONS,
        format_func=lambda x: x[0],
        key="voice_profile_select",
    )[1]

    if tts_engine == "gtts" and voice_profile != "female_std":
        st.caption(
            "Để xuất đúng giọng Nam hoặc sắc thái tùy chỉnh, hệ thống tự động dùng giọng Microsoft Edge miễn phí."
        )

    speech_rate = st.select_slider(
        "Tốc độ đọc",
        options=SPEECH_RATE_OPTIONS,
        key="speech_rate_slider",
    )

    speech_pitch = st.slider(
        "Cao độ giọng đọc (Hz — Edge TTS)",
        min_value=-20,
        max_value=20,
        step=5,
        key="speech_pitch_slider",
        help="Điều chỉnh cao độ giọng (âm là trầm hơn, dương là cao/sáng hơn). Áp dụng cho Microsoft Edge TTS.",
    )

    if tts_engine == "gtts_direct":
        st.caption(
            "Google Translate TTS (gTTS) hoạt động siêu nhẹ, ổn định trên mọi mạng (tự động chọn tiếng Việt hoặc tiếng Anh theo giọng đang chọn)."
        )

    current_tts_config = (tts_engine, voice_profile, speech_rate, speech_pitch)
    if "last_tts_config" not in st.session_state:
        st.session_state.last_tts_config = current_tts_config
    elif st.session_state.last_tts_config != current_tts_config:
        st.session_state.last_tts_config = current_tts_config
        if "slide_audios" in st.session_state:
            st.session_state.slide_audios = {
                k: v
                for k, v in st.session_state.slide_audios.items()
                if v.get("is_custom") or v.get("is_upload")
            }
    img_dpi = st.selectbox("Độ nét ảnh slide (DPI)", options=IMG_DPI_OPTIONS, key="img_dpi_select")
    pass_percent = st.slider(
        "Điểm đạt trắc nghiệm (%)", min_value=50, max_value=100, step=5, key="pass_percent_slider"
    )
    require_audio_finish = st.checkbox(
        "Khóa nút Trang sau cho đến khi nghe hết âm thanh", key="require_audio_finish_cb"
    )

    st.divider()
    st.caption("© 2026 Công cụ Tạo bài giảng SCORM 2004 AI Bro. Phát triển hỗ trợ giảng dạy số.")

input_tab_pdf, input_tab_scorm = st.tabs(
    ["📄 Tạo mới từ PDF & Tài liệu", "📦 Mở / Nhập gói SCORM (.zip) để chỉnh sửa"]
)

with input_tab_pdf:
    col_up1, col_up2 = st.columns(2)
    with col_up1:
        uploaded_pdf = st.file_uploader("1. Chọn tệp PDF bài giảng (Bắt buộc)", type=["pdf"])
    with col_up2:
        uploaded_refs = st.file_uploader(
            "2. Tải lên tài liệu liên quan (Hỗ trợ nhiều tệp PDF, Word, TXT)",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
        )

    # Lưu cache đọc tài liệu tham khảo theo danh sách tệp để tránh đọc lại PDF/DOCX mỗi lần rerun
    ref_combined_cache = ""
    if uploaded_refs:
        ref_sig = tuple((f.name, f.size) for f in uploaded_refs)
        if st.session_state.get("ref_sig") != ref_sig:
            ref_combined_cache, ref_stats = extract_reference_details(uploaded_refs)
            st.session_state["ref_sig"] = ref_sig
            st.session_state["ref_combined_cache"] = ref_combined_cache
            st.session_state["ref_stats"] = ref_stats
        else:
            ref_combined_cache = st.session_state.get("ref_combined_cache", "")
            ref_stats = st.session_state.get("ref_stats", [])
        readable_files = [s for s in ref_stats if s["chars"] > 0]
        empty_files = [s for s in ref_stats if s["chars"] == 0]
        if readable_files:
            summary_str = ", ".join([f"{s['name']} ({s['chars']:,} ký tự)" for s in readable_files])
            st.info(f"📚 **Đã đọc thành công tài liệu tham khảo:** {summary_str}")
        if empty_files:
            bad_names = ", ".join([s["name"] for s in empty_files])
            st.warning(
                f"⚠️ Không trích xuất được chữ từ tệp: **{bad_names}** (có thể là tệp PDF dạng ảnh quét chưa nhận dạng chữ nên AI không đọc được nội dung bên trong)."
            )
    else:
        for k in ("ref_sig", "ref_combined_cache", "ref_stats"):
            st.session_state.pop(k, None)

with input_tab_scorm:
    st.caption(
        "Tải lên tệp SCORM 2004 (`.zip`) từng được xuất từ ứng dụng này để khôi phục toàn bộ slide, "
        "lời thuyết minh, âm thanh TTS và câu hỏi trắc nghiệm (kèm vị trí chèn) để chỉnh sửa tiếp."
    )
    uploaded_scorm_zip = st.file_uploader(
        "Chọn tệp gói SCORM (.zip) đã xuất từ ứng dụng này",
        type=["zip"],
        key="scorm_zip_uploader",
    )

    if uploaded_scorm_zip is not None:
        zip_sig = (uploaded_scorm_zip.name, uploaded_scorm_zip.size)
        is_new_zip = st.session_state.get("scorm_zip_sig") != zip_sig
        reload_clicked = False
        if not is_new_zip and st.session_state.get("project_source") == "scorm":
            reload_clicked = st.button(
                "🔄 Nạp lại nguyên trạng từ gói SCORM này", key="btn_reload_scorm_zip"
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
                st.error(f"❌ Đã xảy ra lỗi khi đọc tệp SCORM (.zip): {e}")

    if "scorm_import_success_msg" in st.session_state:
        st.success(st.session_state.pop("scorm_import_success_msg"))
    if st.session_state.get("scorm_import_warnings"):
        st.warning(
            "⚠️ Một số tệp phương tiện bị thiếu khi khôi phục:\n- "
            + "\n- ".join(st.session_state["scorm_import_warnings"])
        )

    if st.session_state.get("project_source") == "scorm" and st.session_state.get("pages_img"):
        sc_col1, sc_col2 = st.columns([3.2, 1.0])
        with sc_col1:
            st.info(
                f"📦 Đang chỉnh sửa dự án nhập từ gói SCORM: **{st.session_state.get('imported_scorm_name', 'SCORM.zip')}** "
                f"({len(st.session_state['pages_img'])} trang)."
            )
        with sc_col2:
            if st.button("✖️ Đóng dự án SCORM", key="btn_close_scorm_project", width="stretch"):
                _clear_note_widget_state()
                _clear_quiz_widget_state()
                for k in (
                    "pages_img",
                    "pages_text",
                    "slide_audios",
                    "quizzes",
                    "project_source",
                    "imported_scorm_name",
                    "scorm_zip_sig",
                    "scorm_import_warnings",
                ):
                    st.session_state.pop(k, None)
                st.rerun()

if uploaded_pdf is None:
    if st.session_state.get("project_source") == "pdf" and "pdf_name" in st.session_state:
        st.session_state.pop("pdf_name", None)
        st.session_state.pop("pdf_size", None)
        st.session_state.pop("pages_img", None)
        st.session_state.pop("pages_text", None)
        st.session_state.pop("slide_audios", None)
        st.session_state["project_source"] = None
        st.session_state.quizzes = []
        _clear_note_widget_state()
        _clear_quiz_widget_state()

if uploaded_pdf is not None:
    is_new_pdf = (
        st.session_state.get("project_source") != "pdf"
        or "pdf_name" not in st.session_state
        or st.session_state.pdf_name != uploaded_pdf.name
        or st.session_state.get("pdf_size") != uploaded_pdf.size
    )

    if is_new_pdf or st.session_state.get("pdf_dpi") != img_dpi:
        pdf_bytes = uploaded_pdf.read()
        pages_img = []
        pages_text = []
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            for page in doc:
                pages_img.append(page.get_pixmap(dpi=img_dpi).tobytes("png"))
                pages_text.append(page.get_text("text").strip())

        _clear_note_widget_state()
        st.session_state.project_source = "pdf"
        st.session_state.pdf_name = uploaded_pdf.name
        st.session_state.pdf_size = uploaded_pdf.size
        st.session_state.pdf_dpi = img_dpi
        st.session_state.pages_img = pages_img
        st.session_state.pages_text = pages_text
        st.session_state.slide_audios = {}
        for i in range(len(pages_img)):
            st.session_state[f"note_{i}"] = ""
        st.session_state.script_loaded = None
        if is_new_pdf:
            st.session_state.quizzes = []
            st.session_state.quiz_insert_mode = "end"
            st.session_state.quiz_every_n_slides = 2
            st.session_state.quiz_max_count_auto = True
            _clear_quiz_widget_state()

has_active_project = bool(st.session_state.get("pages_img"))

if has_active_project:
    pages_img = st.session_state.pages_img
    pages_text = st.session_state.pages_text
    if "slide_audios" not in st.session_state:
        st.session_state.slide_audios = {}

    with st.container(border=True):
        st.markdown("**✨ Tạo & Quản lý lời thuyết minh cho các trang chiếu**")
        ai_col1, ai_col2, ai_col3 = st.columns([1.85, 1.5, 0.65])

        with ai_col1:
            if st.button(
                "🤖 AI tự động viết lời thuyết minh (Đối chiếu Trang chiếu + Tài liệu liên quan)",
                type="primary",
            ):
                active_keys = build_hybrid_api_keys(user_api_key)
                if not active_keys:
                    st.error(
                        "⚠️ Vui lòng nhập **Khóa API Gemini** của bạn ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống)."
                    )
                else:
                    ai_progress = st.progress(0)
                    ai_status = st.empty()
                    try:
                        generated_notes, used_models = generate_ai_narrations(
                            api_keys=active_keys,
                            slide_texts=pages_text,
                            ref_text=ref_combined_cache,
                            style_instruction=narration_style,
                            add_intro_outro=add_intro_outro,
                            progress_callback=lambda p, msg: (
                                ai_progress.progress(p),
                                ai_status.text(msg),
                            ),
                        )
                        filled_count = 0
                        for i, txt in enumerate(generated_notes):
                            clean_note = str(txt).strip()
                            st.session_state[f"note_{i}"] = clean_note
                            if clean_note:
                                filled_count += 1
                        ref_note = (
                            f" (đã kết hợp {len(ref_combined_cache):,} ký tự tài liệu tham khảo)"
                            if ref_combined_cache
                            else ""
                        )
                        st.session_state["ai_narr_done_msg"] = (
                            f"✅ Đã soạn và điền lời thuyết minh cho {filled_count}/{len(pages_img)} trang{ref_note}!"
                        )
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Lỗi khi gọi Gemini AI: {e}")
            if "ai_narr_done_msg" in st.session_state:
                st.success(st.session_state.pop("ai_narr_done_msg"))

        with ai_col2:
            with st.expander("📂 Nạp từ tệp Word / Văn bản"):
                uploaded_script = st.file_uploader(
                    "Chọn tệp kịch bản ('Trang 1: ...' hoặc 'Slide 1: ...')",
                    type=["docx", "txt"],
                    key="manual_script_uploader",
                )
                if uploaded_script is not None:
                    script_id = f"{uploaded_script.name}_{uploaded_script.size}"
                    if st.session_state.get("script_loaded") != script_id or st.button("🔄 Nạp lại"):
                        parsed_notes, matched_count = parse_script_file(
                            uploaded_script, len(pages_img)
                        )
                        for i, txt in enumerate(parsed_notes):
                            st.session_state[f"note_{i}"] = txt
                        st.session_state.script_loaded = script_id
                        st.success(f"Đã nạp {matched_count}/{len(pages_img)} trang.")

        with ai_col3:
            current_notes = [st.session_state.get(f"note_{i}", "") for i in range(len(pages_img))]
            if any(n.strip() for n in current_notes):
                docx_bytes = export_notes_to_docx(lesson_title, current_notes)
                st.download_button(
                    label="💾 Tải kịch bản (.docx)",
                    data=docx_bytes,
                    file_name="Kich_ban_thuyet_minh.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )

    tab1, tab2 = st.tabs(
        [
            f"🖼️ Trang chiếu, Lời thoại & Âm thanh ({len(pages_img)} trang)",
            "📝 Câu hỏi trắc nghiệm & Vị trí chèn",
        ]
    )

    with tab1:
        batch_a1, _ = st.columns([1.8, 2.2])
        with batch_a1:
            if st.button("🔊 Tạo sẵn âm thanh AI cho tất cả các trang có lời thoại"):
                items_to_gen = [
                    (i, st.session_state.get(f"note_{i}", "").strip())
                    for i in range(len(pages_img))
                    if st.session_state.get(f"note_{i}", "").strip()
                ]
                if not items_to_gen:
                    st.warning("Chưa có trang nào có lời thoại.")
                else:
                    a_prog = st.progress(0)
                    a_stat = st.empty()
                    a_stat.text(f"Đang tạo song song âm thanh cho {len(items_to_gen)} trang...")
                    audio_map, failed_slides = generate_audio_batch(
                        items_to_gen,
                        voice_profile=voice_profile,
                        rate=speech_rate,
                        engine=tts_engine,
                        pitch_offset=speech_pitch,
                        progress_callback=lambda done, tot, idx: (
                            a_prog.progress(done / tot),
                            a_stat.text(f"Đã tạo {done}/{tot} tệp âm thanh (trang {idx + 1})..."),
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

        for idx, img_bytes in enumerate(pages_img):
            with st.container(border=True):
                c1, c2 = st.columns([1, 2])
                with c1:
                    st.image(img_bytes, caption=f"Trang {idx + 1}", width="stretch")
                with c2:
                    st.text_area(
                        f"Lời thuyết minh trang {idx + 1}",
                        height=120,
                        key=f"note_{idx}",
                    )

                    b_col1, b_col2, b_col3 = st.columns([1.3, 1.1, 0.9])
                    with b_col1:
                        if st.button(
                            f"🎙️ Tạo / Cập nhật âm thanh trang {idx + 1}", key=f"btn_gen_aud_{idx}"
                        ):
                            txt = st.session_state[f"note_{idx}"].strip()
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

                    saved_aud = st.session_state.slide_audios.get(idx)
                    with b_col2:
                        if saved_aud:
                            ext = saved_aud.get("ext", "mp3")
                            st.download_button(
                                label=f"⬇️ Tải âm thanh trang {idx + 1}",
                                data=saved_aud["bytes"],
                                file_name=f"slide_{idx + 1}_audio.{ext}",
                                mime=f"audio/{ext}",
                                key=f"dl_aud_{idx}",
                            )
                    with b_col3:
                        if saved_aud:
                            if st.button("🗑️ Xóa âm thanh", key=f"del_aud_{idx}"):
                                del st.session_state.slide_audios[idx]
                                st.rerun()

                    if saved_aud:
                        st.caption(
                            f"🎵 Tệp thoại hiện tại: **{saved_aud['source']}** *(sẽ dùng trực tiếp khi xuất gói SCORM)*"
                        )
                        st.audio(saved_aud["bytes"], format=f"audio/{saved_aud.get('ext', 'mp3')}")

    with tab2:
        if "quizzes" not in st.session_state:
            st.session_state.quizzes = []

        num_slides = len(pages_img)
        st.session_state.quizzes = [
            normalize_quiz_item(q, num_slides) for q in st.session_state.quizzes
        ]

        q_top1, q_top2, q_top3, q_top4 = st.columns(
            [0.9, 1.85, 1.05, 1.3], vertical_alignment="bottom"
        )
        with q_top1:
            num_ai_q = st.number_input("Số câu AI tạo", min_value=1, max_value=20, value=5)
        with q_top2:
            if st.button("🤖 AI tự động tạo câu hỏi trắc nghiệm từ bài giảng", width="stretch"):
                active_keys = build_hybrid_api_keys(user_api_key)
                if not active_keys:
                    st.error(
                        "⚠️ Vui lòng nhập **Khóa API Gemini** của bạn ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống)."
                    )
                else:
                    with st.spinner("Gemini AI đang biên soạn câu hỏi trắc nghiệm..."):
                        try:
                            ai_qs, used_m = generate_ai_quizzes(
                                api_keys=active_keys,
                                slide_texts=pages_text,
                                ref_text=ref_combined_cache,
                                num_questions=int(num_ai_q),
                            )
                            st.session_state.quizzes.extend(ai_qs)
                            st.session_state["quiz_max_count_auto"] = True
                            st.success(f"✅ Đã thêm {len(ai_qs)} câu hỏi trắc nghiệm!")
                        except Exception as e:
                            st.error(f"❌ Lỗi tạo câu hỏi: {e}")
        with q_top3:
            if st.button("➕ Thêm câu thủ công", width="stretch"):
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
        with q_top4:
            exportable_quizzes = [q for q in st.session_state.quizzes if q["question"].strip()]
            if exportable_quizzes:
                quiz_docx_bytes = export_quizzes_to_docx(
                    lesson_title, exportable_quizzes, pass_percent=pass_percent
                )
                st.download_button(
                    label="💾 Xuất Word câu hỏi trắc nghiệm",
                    data=quiz_docx_bytes,
                    file_name="Cau_hoi_trac_nghiem.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch",
                )

        with st.expander("📥 Nhập câu hỏi từ file Word (.docx) & Tải file mẫu", expanded=False):
            imp_top1, imp_top2 = st.columns([2.4, 1.2], vertical_alignment="center")
            with imp_top1:
                st.caption(
                    "Hỗ trợ định dạng `Câu 1:`, `1.`, `Bài 1:` và các phương án `A.`, `B.`, `C.`, `D.` (riêng dòng hoặc chung hàng). "
                    "**Tô đậm (Bold)** phương án đúng; dòng `Giải thích:` bên dưới là tùy chọn."
                )
            with imp_top2:
                st.download_button(
                    label="📄 Tải file Word mẫu (.docx)",
                    data=create_sample_quiz_docx(),
                    file_name="Mau_cau_hoi_trac_nghiem.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch",
                    key="dl_sample_quiz_docx",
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
                if st.button("📥 Nhập câu hỏi từ tệp Word", type="primary", key="btn_import_quiz_docx"):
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

        if "quiz_docx_import_msg" in st.session_state:
            st.success(st.session_state.pop("quiz_docx_import_msg"))
        if st.session_state.get("quiz_docx_import_warnings"):
            st.warning(
                "⚠️ Lưu ý khi nhập từ Word:\n- "
                + "\n- ".join(st.session_state.pop("quiz_docx_import_warnings"))
            )

        if st.session_state.quizzes:
            with st.container(border=True):
                st.markdown("**⚙️ Tùy chỉnh số lượng & vị trí chèn câu hỏi vào bài giảng SCORM**")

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

                cfg_r1c1, cfg_r1c2, cfg_r1c3 = st.columns(
                    [1.0, 1.0, 2.0], vertical_alignment="bottom"
                )
                with cfg_r1c1:
                    if st.button("☑️ Chọn tất cả câu hỏi", width="stretch"):
                        for i, q_item in enumerate(st.session_state.quizzes):
                            q_item["included"] = True
                            st.session_state[f"q_inc_{i}"] = True
                        st.session_state["quiz_max_count_auto"] = True
                        st.rerun()
                with cfg_r1c2:
                    if st.button("⬜ Bỏ chọn tất cả", width="stretch"):
                        for i, q_item in enumerate(st.session_state.quizzes):
                            q_item["included"] = False
                            st.session_state[f"q_inc_{i}"] = False
                        st.session_state["quiz_max_count"] = 0
                        st.session_state["quiz_max_count_auto"] = False
                        st.rerun()
                with cfg_r1c3:
                    if selected_valid_count > 0:
                        quiz_max_count = st.number_input(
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
                        quiz_max_count = 0
                        st.caption("Chưa có câu hỏi hợp lệ nào được chọn để đưa vào gói SCORM.")

                insert_mode_labels = {
                    "end": "Chèn toàn bộ vào cuối bài giảng (sau trang cuối cùng)",
                    "even": "Chèn xen kẽ tự động — chia đều sau mỗi N trang",
                    "custom": "Chèn xen kẽ thủ công — chọn vị trí sau từng trang cụ thể",
                }
                quiz_insert_mode = st.radio(
                    "Vị trí chèn câu hỏi trong luồng trình chiếu SCORM:",
                    options=["end", "even", "custom"],
                    format_func=lambda m: insert_mode_labels[m],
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
                        "Tự động chèn câu hỏi sau mỗi N trang (slide):",
                        min_value=1,
                        max_value=max(1, num_slides),
                        step=1,
                        key="quiz_every_n_slides",
                        help="Ví dụ N = 2 sẽ chèn câu hỏi sau Trang 2, Trang 4, Trang 6... Các câu còn dư (nếu có) sẽ hiển thị ở cuối bài.",
                    )
                elif quiz_insert_mode == "custom":
                    pos_c1, pos_c2 = st.columns([3.0, 1.0], vertical_alignment="bottom")
                    with pos_c1:
                        quick_positions_str = st.text_input(
                            "Áp dụng nhanh danh sách vị trí trang chèn (cách nhau bằng dấu phẩy, VD: 3, 6, 9)",
                            placeholder="VD: 3, 6, 9",
                            key="quick_slide_positions_input",
                        )
                    with pos_c2:
                        if st.button("Áp dụng vị trí", width="stretch"):
                            parsed_pos = [
                                max(1, min(int(m), num_slides))
                                for m in re.findall(r"\d+", quick_positions_str)
                            ]
                            if not parsed_pos:
                                st.warning(
                                    "Vui lòng nhập ít nhất một số thứ tự trang hợp lệ (VD: 3, 6)."
                                )
                            else:
                                active_indices = [
                                    i
                                    for i, q_item in enumerate(st.session_state.quizzes)
                                    if q_item.get("included", True)
                                ]
                                for pos_idx, q_i in enumerate(active_indices):
                                    target_s = (
                                        parsed_pos[pos_idx]
                                        if pos_idx < len(parsed_pos)
                                        else num_slides
                                    )
                                    st.session_state.quizzes[q_i]["insert_after_slide"] = target_s
                                    st.session_state[f"q_pos_{q_i}"] = target_s
                                st.success(
                                    f"Đã cập nhật vị trí chèn cho {len(active_indices)} câu hỏi đang chọn."
                                )
                                st.rerun()

                preview_active_quizzes = get_active_scorm_quizzes(
                    st.session_state.quizzes,
                    max_count=int(st.session_state.get("quiz_max_count", selected_valid_count)),
                    num_slides=num_slides,
                )
                preview_steps = build_scorm_steps(
                    [{"image": f"slide_{i + 1}.png"} for i in range(num_slides)],
                    preview_active_quizzes,
                    insert_mode=quiz_insert_mode,
                    every_n_slides=int(st.session_state.get("quiz_every_n_slides", 2)),
                )
                flow_labels = [
                    f"Trang {s['slideIndex'] + 1}"
                    if s["type"] == "slide"
                    else f"📝 Câu {s['quizIndex'] + 1}"
                    for s in preview_steps
                ]
                flow_preview = " → ".join(flow_labels[:24]) + (
                    " → ..." if len(flow_labels) > 24 else ""
                )
                st.caption(
                    f"**Xem trước luồng trình chiếu ({len(preview_active_quizzes)} câu hỏi / {len(preview_steps)} bước):** {flow_preview}"
                )

        for q_idx, q_item in enumerate(st.session_state.quizzes):
            with st.container(border=True):
                if st.session_state.get("quiz_insert_mode") == "custom":
                    h_col1, h_col2, h_col3 = st.columns([1.6, 1.8, 0.8], vertical_alignment="center")
                else:
                    h_col1, h_col3 = st.columns([3.4, 0.8], vertical_alignment="center")
                    h_col2 = None

                with h_col1:
                    q_item["included"] = st.checkbox(
                        f"Đưa Câu {q_idx + 1} vào gói SCORM",
                        value=bool(q_item.get("included", True)),
                        key=f"q_inc_{q_idx}",
                    )
                if h_col2 is not None:
                    with h_col2:
                        slide_options = list(range(1, num_slides + 1))
                        cur_pos = max(
                            1, min(int(q_item.get("insert_after_slide", num_slides)), num_slides)
                        )
                        q_item["insert_after_slide"] = st.selectbox(
                            f"Vị trí chèn Câu {q_idx + 1}",
                            options=slide_options,
                            index=slide_options.index(cur_pos),
                            format_func=lambda s: f"Chèn sau Trang {s}"
                            + (" (Cuối bài)" if s == num_slides else ""),
                            key=f"q_pos_{q_idx}",
                        )
                with h_col3:
                    if st.button("🗑️ Xóa", key=f"del_q_{q_idx}", width="stretch"):
                        st.session_state.quizzes.pop(q_idx)
                        st.session_state["quiz_max_count_auto"] = True
                        _clear_quiz_widget_state()
                        st.rerun()

                q_item["question"] = st.text_input(
                    f"Nội dung câu hỏi {q_idx + 1}", value=q_item["question"], key=f"q_text_{q_idx}"
                )

                opt_cols = st.columns(4)
                for o_idx in range(4):
                    with opt_cols[o_idx]:
                        q_item["options"][o_idx] = st.text_input(
                            f"Lựa chọn {chr(65 + o_idx)}",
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
                    f"Giải thích ngắn gọn câu {q_idx + 1} (tùy chọn, hiển thị khi xuất Word & khi làm bài)",
                    value=q_item.get("explanation", ""),
                    key=f"q_exp_{q_idx}",
                )

    st.divider()
    if st.button("🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip)", type="primary"):
        num_slides = len(pages_img)
        all_quizzes_norm = [
            normalize_quiz_item(q, num_slides) for q in st.session_state.get("quizzes", [])
        ]
        selected_valid_total = sum(1 for q in all_quizzes_norm if q["question"] and q["included"])
        max_q_cfg = int(st.session_state.get("quiz_max_count", selected_valid_total))
        active_scorm_quizzes = get_active_scorm_quizzes(
            all_quizzes_norm,
            max_count=max_q_cfg,
            num_slides=num_slides,
        )
        export_insert_mode = st.session_state.get("quiz_insert_mode", "end")
        export_every_n = int(st.session_state.get("quiz_every_n_slides", 2))

        progress_bar = st.progress(0)
        status_text = st.empty()

        with tempfile.TemporaryDirectory() as tmp_dir:
            assets_dir = os.path.join(tmp_dir, "assets")
            os.makedirs(assets_dir, exist_ok=True)

            slides_meta = []
            project_slides_meta = []
            asset_files = []
            export_audio_errors = []
            export_fallback_warnings = []
            total = len(pages_img)

            # Tạo song song các trang chưa có sẵn âm thanh trước khi đóng gói
            missing_audio_items = [
                (idx, st.session_state.get(f"note_{idx}", "").strip())
                for idx in range(total)
                if not (
                    st.session_state.slide_audios.get(idx)
                    and st.session_state.slide_audios[idx].get("bytes")
                )
                and st.session_state.get(f"note_{idx}", "").strip()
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
                img_rel = f"assets/slide_{idx + 1}.png"
                with open(os.path.join(tmp_dir, img_rel), "wb") as f:
                    f.write(img_bytes)
                asset_files.append(img_rel)

                note_txt = st.session_state.get(f"note_{idx}", "").strip()
                saved_aud = st.session_state.slide_audios.get(idx)
                audio_rel = None
                audio_ext = ""
                audio_source = ""

                if saved_aud and saved_aud.get("bytes"):
                    audio_ext = saved_aud.get("ext", "mp3")
                    audio_source = saved_aud.get("source", "")
                    audio_rel = f"assets/audio_{idx + 1}.{audio_ext}"
                    with open(os.path.join(tmp_dir, audio_rel), "wb") as f:
                        f.write(saved_aud["bytes"])
                    asset_files.append(audio_rel)
                elif idx in generated_audio_map:
                    aud_bytes, aud_ext, used_eng = generated_audio_map[idx]
                    audio_ext = aud_ext
                    audio_source = f"AI ({used_eng})"
                    audio_rel = f"assets/audio_{idx + 1}.{aud_ext}"
                    with open(os.path.join(tmp_dir, audio_rel), "wb") as f:
                        f.write(aud_bytes)
                    asset_files.append(audio_rel)
                    if voice_profile.startswith("male_") and "Google" in used_eng:
                        export_fallback_warnings.append(
                            f"Trang {idx + 1}: Không tạo được giọng Nam nên đã chuyển sang {used_eng}."
                        )

                slides_meta.append({"image": img_rel, "audio": audio_rel, "note": note_txt})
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
                    0.5 + 0.5 * ((idx + 1) / total) if missing_audio_items else (idx + 1) / total
                )

            status_text.text("Đang tạo gói SCORM 2004...")
            zip_buf = package_scorm_zip(
                lesson_title=lesson_title,
                slides_meta=slides_meta,
                project_slides_meta=project_slides_meta,
                asset_files=asset_files,
                tmp_dir=tmp_dir,
                active_scorm_quizzes=active_scorm_quizzes,
                all_quizzes_norm=all_quizzes_norm,
                export_insert_mode=export_insert_mode,
                export_every_n=export_every_n,
                max_q_cfg=max_q_cfg,
                pass_percent=pass_percent,
                require_audio_finish=require_audio_finish,
                settings={
                    "pass_percent": pass_percent,
                    "require_audio_finish": require_audio_finish,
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
                    "Các trang bị lỗi âm thanh khi đóng gói:\n- " + "\n- ".join(export_audio_errors)
                )
            elif export_fallback_warnings:
                status_text.warning(
                    "⚠️ Đã đóng gói SCORM 2004, nhưng một số trang đã tự chuyển sang giọng Google (nữ)."
                )
                st.warning("\n- ".join(export_fallback_warnings))
            else:
                status_text.success("✅ Hoàn tất! Bạn có thể tải gói SCORM 2004 bên dưới.")
            st.download_button(
                label="⬇️ Tải xuống gói SCORM 2004 (.zip)",
                data=zip_buf,
                file_name="SCORM_2004_Lesson.zip",
                mime="application/zip",
            )

st.markdown(
    """
    <div class="footer-copyright">
      © 2026 <strong>Tạo gói SCORM 2004 AI Bro</strong> • Hỗ trợ chuyển đổi bài giảng PDF, tạo thuyết minh AI & đóng gói chuẩn SCORM 2004 (Phiên bản 3).<br/>
      Lưu ý: Người dùng tự chịu trách nhiệm về bản quyền nội dung tài liệu tải lên và bảo mật khóa API cá nhân.
    </div>
    """,
    unsafe_allow_html=True,
)
