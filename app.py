import asyncio
import io
import json
import os
import re
import tempfile
import time
import zipfile
from docx import Document
import edge_tts
from gtts import gTTS
import fitz  # PyMuPDF
import streamlit as st

st.set_page_config(page_title="PDF sang SCORM 2004 Pro", layout="wide")

# --- GIẢM KHOẢNG TRẮNG PHÍA TRÊN NHƯNG VẪN GIỮ NÚT ẨN/HIỆN SIDEBAR ---
st.markdown(
    """
    <style>
      .block-container {
        padding-top: 1.1rem !important;
        padding-bottom: 1.5rem !important;
      }
      header[data-testid="stHeader"] {
        height: 2rem !important;
        background: transparent !important;
      }
      section[data-testid="stSidebar"] > div:first-child {
        padding-top: 0 !important;
      }
      div[data-testid="stSidebarHeader"] {
        padding: 0.25rem 0.5rem 0 0.5rem !important;
        height: 1.8rem !important;
        min-height: 1.8rem !important;
        margin-bottom: 0 !important;
      }
      div[data-testid="stSidebarUserContent"] {
        padding-top: 0 !important;
        margin-top: -0.4rem !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


# --- HÀM ĐỌC KỊCH BẢN TỪ FILE DOCX HOẶC TXT ---
def parse_script_file(uploaded_file, num_pages: int) -> tuple[list[str], int]:
    notes = [""] * num_pages
    uploaded_file.seek(0)

    if uploaded_file.name.lower().endswith(".txt"):
        raw_text = uploaded_file.read().decode("utf-8", errors="ignore")
    elif uploaded_file.name.lower().endswith(".docx"):
        doc = Document(uploaded_file)
        lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        raw_text = "\n".join(lines)
    else:
        return notes, 0

    pattern = re.compile(r"(?:^|\n)\s*(?:Slide|Trang)\s*(\d+)\s*[:\-\.]\s*", re.IGNORECASE)
    matches = list(pattern.finditer(raw_text))

    matched_count = 0
    for i, match in enumerate(matches):
        slide_num = int(match.group(1)) - 1
        start_pos = match.end()
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(raw_text)
        content = raw_text[start_pos:end_pos].strip()
        if 0 <= slide_num < num_pages:
            notes[slide_num] = content
            if content:
                matched_count += 1

    return notes, matched_count


# --- HÀM TẠO GIỌNG ĐỌC AI CÓ CƠ CHẾ THỬ LẠI & DỰ PHÒNG GTTS ---
async def _edge_tts_attempt(text: str, voice: str, rate: str, output_path: str):
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=rate,
        max_retries=4,
        retry_delay=2.0,
    )
    await communicate.save(output_path)


def generate_audio_sync(
    text: str,
    voice: str,
    rate: str,
    output_path: str,
    engine: str = "edge_auto",
) -> str:
    clean_text = re.sub(r"\s+", " ", text).strip()
    if not clean_text:
        return ""

    if engine == "gtts":
        tts = gTTS(text=clean_text, lang="vi", slow=(rate in ["-20%", "-10%"]))
        tts.save(output_path)
        return "gTTS"

    voices_to_try = [voice]
    alt_voice = "vi-VN-NamMinhNeural" if voice == "vi-VN-HoaiMyNeural" else "vi-VN-HoaiMyNeural"
    if engine == "edge_auto":
        voices_to_try.append(alt_voice)

    last_err = None
    for v in voices_to_try:
        for attempt in range(2):
            try:
                asyncio.run(_edge_tts_attempt(clean_text, v, rate, output_path))
                if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                    return f"edge-tts ({v})"
            except Exception as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))

    if engine == "edge_auto":
        tts = gTTS(text=clean_text, lang="vi", slow=(rate in ["-20%", "-10%"]))
        tts.save(output_path)
        return "gTTS (dự phòng)"

    raise RuntimeError(f"Không thể tạo âm thanh từ Edge-TTS: {last_err}")


# --- HÀM TẠO IMSMANIFEST.XML CHUẨN SCORM 2004 (3RD EDITION) ---
def build_imsmanifest(title: str, asset_files: list[str]) -> str:
    safe_title = (
        title.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    files_xml = "\n".join([f'      <file href="{f}"/>' for f in asset_files])

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="com.scorm2004.lesson" version="1.0"
          xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"
          xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
          xmlns:adlnav="http://www.adlnav.org/xsd/adlnav_v1p3"
          xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd
                              http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd
                              http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd
                              http://www.adlnav.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd
                              http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>2004 3rd Edition</schemaversion>
  </metadata>
  <organizations default="ORG-1">
    <organization identifier="ORG-1">
      <title>{safe_title}</title>
      <item identifier="ITEM-1" identifierref="RES-1">
        <title>{safe_title}</title>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES-1" type="webcontent" adlcp:scormType="sco" href="index.html">
      <file href="index.html"/>
{files_xml}
    </resource>
  </resources>
</manifest>
"""


# --- HÀM TẠO TRÌNH CHIẾU INDEX.HTML CÓ QUIZ & SCORM 2004 ---
def build_player_html(title: str, slides_meta: list[dict], quiz_data: list[dict], pass_percent: int) -> str:
    slides_json = json.dumps(slides_meta, ensure_ascii=False)
    quiz_json = json.dumps(quiz_data, ensure_ascii=False)
    safe_title = title.replace("<", "&lt;").replace(">", "&gt;")

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }}
    body {{ background: #0f172a; color: #f8fafc; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
    header {{ background: #1e293b; padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; }}
    header h1 {{ font-size: 16px; font-weight: 600; }}
    .progress-text {{ font-size: 14px; color: #94a3b8; }}
    main {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 16px; overflow-y: auto; position: relative; }}
    main img {{ max-width: 100%; max-height: 100%; object-fit: contain; border-radius: 8px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); background: #fff; }}
    .caption-box {{ position: absolute; bottom: 20px; left: 50%; transform: translateX(-50%); background: rgba(15, 23, 42, 0.9); padding: 10px 18px; border-radius: 8px; max-width: 80%; font-size: 14px; line-height: 1.5; text-align: center; border: 1px solid #334155; display: none; }}
    .quiz-container {{ background: #1e293b; padding: 24px; border-radius: 12px; max-width: 720px; width: 100%; border: 1px solid #334155; display: none; }}
    .quiz-container h2 {{ margin-bottom: 16px; font-size: 20px; color: #38bdf8; }}
    .question-block {{ margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid #334155; }}
    .question-block p {{ font-weight: 600; margin-bottom: 10px; }}
    .option-label {{ display: block; padding: 8px 12px; margin: 6px 0; background: #0f172a; border-radius: 6px; cursor: pointer; border: 1px solid #334155; }}
    .option-label:hover {{ border-color: #38bdf8; }}
    .quiz-result {{ margin-top: 16px; padding: 14px; border-radius: 8px; font-weight: 600; display: none; }}
    footer {{ background: #1e293b; padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; gap: 12px; border-top: 1px solid #334155; flex-wrap: wrap; }}
    .controls {{ display: flex; gap: 10px; align-items: center; }}
    button {{ background: #2563eb; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 500; }}
    button:hover:not(:disabled) {{ background: #1d4ed8; }}
    button:disabled {{ background: #475569; cursor: not-allowed; opacity: 0.7; }}
    button.secondary {{ background: #334155; }}
    button.success {{ background: #16a34a; }}
    audio {{ height: 36px; max-width: 280px; }}
  </style>
</head>
<body>
  <header>
    <h1>{safe_title}</h1>
    <div class="progress-text" id="pageIndicator">Trang 1 / 1</div>
  </header>

  <main>
    <img id="slideImg" src="" alt="Slide" />
    <div class="caption-box" id="captionBox"></div>

    <div class="quiz-container" id="quizContainer">
      <h2>📝 Bài kiểm tra củng cố kiến thức</h2>
      <div id="quizQuestions"></div>
      <button class="success" onclick="submitQuiz()">Nộp bài & Xem điểm</button>
      <div class="quiz-result" id="quizResult"></div>
    </div>
  </main>

  <footer>
    <div class="controls">
      <button id="prevBtn" onclick="changeSlide(-1)">← Trang trước</button>
      <button id="nextBtn" onclick="changeSlide(1)">Trang sau →</button>
      <button class="secondary" id="captionBtn" onclick="toggleCaption()">Phụ đề</button>
    </div>
    <audio id="audioPlayer" controls></audio>
  </footer>

  <script>
    const slides = {slides_json};
    const quizzes = {quiz_json};
    const passPercent = {pass_percent};
    const hasQuiz = quizzes.length > 0;
    const totalSteps = slides.length + (hasQuiz ? 1 : 0);

    let currentIndex = 0;
    let maxVisited = 0;
    let showCaption = false;

    let scormAPI = null;
    function findAPI(win) {{
      let attempts = 0;
      while ((win.API_1484_11 == null) && (win.parent != null) && (win.parent != win)) {{
        attempts++;
        if (attempts > 10) return null;
        win = win.parent;
      }}
      return win.API_1484_11 || null;
    }}

    function initSCORM() {{
      scormAPI = findAPI(window) || (window.opener ? findAPI(window.opener) : null);
      if (scormAPI) {{
        scormAPI.Initialize("");
        scormAPI.SetValue("cmi.completion_status", "incomplete");
        scormAPI.Commit("");
      }}
    }}

    function updateSlideProgress() {{
      if (!scormAPI) return;
      const progress = ((maxVisited + 1) / totalSteps).toFixed(2);
      scormAPI.SetValue("cmi.progress_measure", progress);
      scormAPI.SetValue("cmi.location", String(currentIndex));

      if (!hasQuiz && maxVisited === slides.length - 1) {{
        scormAPI.SetValue("cmi.completion_status", "completed");
        scormAPI.SetValue("cmi.success_status", "passed");
        scormAPI.SetValue("cmi.score.scaled", "1");
      }}
      scormAPI.Commit("");
    }}

    function terminateSCORM() {{
      if (scormAPI) scormAPI.Terminate("");
    }}

    const slideImg = document.getElementById("slideImg");
    const audioPlayer = document.getElementById("audioPlayer");
    const pageIndicator = document.getElementById("pageIndicator");
    const prevBtn = document.getElementById("prevBtn");
    const nextBtn = document.getElementById("nextBtn");
    const captionBox = document.getElementById("captionBox");
    const captionBtn = document.getElementById("captionBtn");
    const quizContainer = document.getElementById("quizContainer");

    function renderQuiz() {{
      const container = document.getElementById("quizQuestions");
      container.innerHTML = quizzes.map((q, qIdx) => `
        <div class="question-block">
          <p>Câu ${{qIdx + 1}}: ${{q.question}}</p>
          ${{q.options.map((opt, oIdx) => `
            <label class="option-label">
              <input type="radio" name="q_${{qIdx}}" value="${{oIdx}}" /> ${{opt}}
            </label>
          `).join("")}}
        </div>
      `).join("");
    }}

    function submitQuiz() {{
      let correct = 0;
      quizzes.forEach((q, qIdx) => {{
        const selected = document.querySelector(`input[name="q_${{qIdx}}"]:checked`);
        if (selected && parseInt(selected.value) === q.answer) {{
          correct++;
        }}
      }});

      const percent = Math.round((correct / quizzes.length) * 100);
      const scaled = (correct / quizzes.length).toFixed(2);
      const passed = percent >= passPercent;

      const resultDiv = document.getElementById("quizResult");
      resultDiv.style.display = "block";
      resultDiv.style.background = passed ? "#14532d" : "#7f1d1d";
      resultDiv.textContent = `Kết quả: Đúng ${{correct}}/${{quizzes.length}} câu (${{percent}}%) - ${{passed ? "ĐẠT" : "CHƯA ĐẠT (Yêu cầu " + passPercent + "%)"}}`;

      if (scormAPI) {{
        scormAPI.SetValue("cmi.score.raw", String(percent));
        scormAPI.SetValue("cmi.score.min", "0");
        scormAPI.SetValue("cmi.score.max", "100");
        scormAPI.SetValue("cmi.score.scaled", String(scaled));
        scormAPI.SetValue("cmi.completion_status", "completed");
        scormAPI.SetValue("cmi.success_status", passed ? "passed" : "failed");
        scormAPI.Commit("");
      }}
    }}

    function renderStep(index) {{
      currentIndex = index;
      if (currentIndex > maxVisited) maxVisited = currentIndex;

      prevBtn.disabled = currentIndex === 0;
      nextBtn.disabled = currentIndex === totalSteps - 1;

      if (hasQuiz && currentIndex === slides.length) {{
        slideImg.style.display = "none";
        captionBox.style.display = "none";
        captionBtn.style.display = "none";
        audioPlayer.pause();
        audioPlayer.style.display = "none";
        quizContainer.style.display = "block";
        pageIndicator.textContent = `Bài kiểm tra (${{totalSteps}} / ${{totalSteps}})`;
      }} else {{
        quizContainer.style.display = "none";
        slideImg.style.display = "block";
        captionBtn.style.display = "inline-block";

        const item = slides[currentIndex];
        slideImg.src = item.image;
        pageIndicator.textContent = `Trang ${{currentIndex + 1}} / ${{totalSteps}}`;
        captionBox.textContent = item.note || "";
        captionBox.style.display = (showCaption && item.note) ? "block" : "none";

        if (item.audio) {{
          audioPlayer.style.display = "block";
          audioPlayer.src = item.audio;
          audioPlayer.play().catch(() => {{}});
        }} else {{
          audioPlayer.pause();
          audioPlayer.removeAttribute("src");
          audioPlayer.style.display = "none";
        }}
      }}
      updateSlideProgress();
    }}

    function changeSlide(step) {{
      const next = currentIndex + step;
      if (next >= 0 && next < totalSteps) renderStep(next);
    }}

    function toggleCaption() {{
      showCaption = !showCaption;
      const item = slides[currentIndex];
      captionBox.style.display = (showCaption && item.note) ? "block" : "none";
    }}

    window.addEventListener("load", () => {{
      initSCORM();
      if (hasQuiz) renderQuiz();
      renderStep(0);
    }});
    window.addEventListener("beforeunload", terminateSCORM);
  </script>
</body>
</html>
"""


# --- GIAO DIỆN CHÍNH STREAMLIT ---
st.markdown(
    '<h3 style="margin-top: 0; padding-top: 0; font-size: 1.5rem; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">🎓 Tạo gói SCORM 2004 Pro từ PDF + Kịch bản + Trắc nghiệm</h3>',
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown('<h3 style="margin-top: 0; padding-top: 0; font-size: 1.25rem;">⚙️ Cấu hình bài giảng</h3>', unsafe_allow_html=True)
    lesson_title = st.text_input("Tên bài giảng", value="Bài giảng điện tử SCORM 2004")

    tts_engine = st.selectbox(
        "Bộ tạo giọng đọc AI",
        options=[
            ("Tự động (Ưu tiên Edge-TTS, lỗi tự chuyển Google TTS)", "edge_auto"),
            ("Google TTS tiếng Việt (Ổn định, không bị chặn IP)", "gtts"),
            ("Chỉ dùng Microsoft Edge-TTS", "edge_only"),
        ],
        format_func=lambda x: x[0],
    )[1]

    voice_option = st.selectbox(
        "Giọng đọc Edge-TTS",
        options=[
            ("Nữ miền Bắc - Hoài My", "vi-VN-HoaiMyNeural"),
            ("Nam miền Bắc - Nam Minh", "vi-VN-NamMinhNeural"),
        ],
        format_func=lambda x: x[0],
    )[1]

    speech_rate = st.select_slider(
        "Tốc độ đọc",
        options=["-20%", "-10%", "+0%", "+10%", "+20%"],
        value="+0%",
    )
    img_dpi = st.selectbox("Độ nét ảnh slide (DPI)", options=[120, 150, 200], index=1)
    pass_percent = st.slider("Điểm đạt trắc nghiệm (%)", min_value=50, max_value=100, value=80, step=5)

col_up1, col_up2 = st.columns(2)
with col_up1:
    uploaded_pdf = st.file_uploader("1. Chọn file PDF bài giảng (Bắt buộc)", type=["pdf"])
with col_up2:
    uploaded_script = st.file_uploader(
        "2. Tải file Word/Text lời thoại (Tùy chọn - định dạng 'Slide 1: ...')",
        type=["docx", "txt"],
    )

if uploaded_pdf is not None:
    pdf_bytes = uploaded_pdf.read()

    if (
        "pdf_name" not in st.session_state
        or st.session_state.pdf_name != uploaded_pdf.name
        or st.session_state.get("pdf_dpi") != img_dpi
    ):
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages_img = [page.get_pixmap(dpi=img_dpi).tobytes("png") for page in doc]
        st.session_state.pdf_name = uploaded_pdf.name
        st.session_state.pdf_dpi = img_dpi
        st.session_state.pages_img = pages_img
        for i in range(len(pages_img)):
            st.session_state[f"note_{i}"] = ""
        st.session_state.script_loaded = None

    pages_img = st.session_state.pages_img

    if uploaded_script is not None:
        script_id = f"{uploaded_script.name}_{uploaded_script.size}"
        col_msg, col_btn = st.columns([4, 1])
        with col_btn:
            force_reload = st.button("🔄 Nạp lại kịch bản")

        if st.session_state.get("script_loaded") != script_id or force_reload:
            parsed_notes, matched_count = parse_script_file(uploaded_script, len(pages_img))
            for i, txt in enumerate(parsed_notes):
                st.session_state[f"note_{i}"] = txt
            st.session_state.script_loaded = script_id
            st.session_state.matched_count = matched_count

        with col_msg:
            count = st.session_state.get("matched_count", 0)
            if count > 0:
                st.success(f"✅ Đã tự động tách và điền lời thoại cho **{count}/{len(pages_img)} trang** từ file `{uploaded_script.name}`.")
            else:
                st.warning("⚠️ Không tìm thấy mục nào bắt đầu bằng `Slide 1:`, `Slide 2:`... trong file kịch bản.")

    tab1, tab2 = st.tabs([f"🖼️ Slide & Thuyết minh ({len(pages_img)} trang)", "📝 Câu hỏi trắc nghiệm cuối bài"])

    with tab1:
        for idx, img_bytes in enumerate(pages_img):
            if f"note_{idx}" not in st.session_state:
                st.session_state[f"note_{idx}"] = ""
            with st.container(border=True):
                c1, c2 = st.columns([1, 2])
                with c1:
                    st.image(img_bytes, caption=f"Trang {idx + 1}", use_container_width=True)
                with c2:
                    st.text_area(
                        f"Lời thuyết minh trang {idx + 1}",
                        height=140,
                        key=f"note_{idx}",
                    )
                    if st.button(f"🔊 Nghe thử trang {idx + 1}", key=f"btn_play_{idx}"):
                        txt = st.session_state[f"note_{idx}"].strip()
                        if txt:
                            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
                                used_engine = generate_audio_sync(
                                    txt, voice_option, speech_rate, tmp.name, engine=tts_engine
                                )
                                st.caption(f"Đã tạo bằng: {used_engine}")
                                st.audio(tmp.name, format="audio/mp3")
                        else:
                            st.warning("Chưa có lời thoại ở trang này.")

    with tab2:
        st.write("Thêm câu hỏi trắc nghiệm để tự động chấm điểm và gửi `cmi.score.scaled` về hệ thống LMS.")
        if "quizzes" not in st.session_state:
            st.session_state.quizzes = []

        if st.button("➕ Thêm câu hỏi mới"):
            st.session_state.quizzes.append(
                {"question": "", "options": ["Đáp án A", "Đáp án B", "Đáp án C", "Đáp án D"], "answer": 0}
            )

        for q_idx, q_item in enumerate(st.session_state.quizzes):
            with st.container(border=True):
                q_col1, q_col2 = st.columns([5, 1])
                with q_col1:
                    q_item["question"] = st.text_input(
                        f"Nội dung câu hỏi {q_idx + 1}", value=q_item["question"], key=f"q_text_{q_idx}"
                    )
                with q_col2:
                    if st.button("🗑️ Xóa", key=f"del_q_{q_idx}"):
                        st.session_state.quizzes.pop(q_idx)
                        st.rerun()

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

    st.divider()
    if st.button("🚀 Đóng gói & Xuất file SCORM 2004 (.zip)", type="primary"):
        valid_quizzes = [q for q in st.session_state.quizzes if q["question"].strip()]
        progress_bar = st.progress(0)
        status_text = st.empty()

        with tempfile.TemporaryDirectory() as tmp_dir:
            assets_dir = os.path.join(tmp_dir, "assets")
            os.makedirs(assets_dir, exist_ok=True)

            slides_meta = []
            asset_files = []
            total = len(pages_img)

            for idx, img_bytes in enumerate(pages_img):
                status_text.text(f"Đang xử lý trang {idx + 1}/{total}...")
                img_rel = f"assets/slide_{idx + 1}.png"
                with open(os.path.join(tmp_dir, img_rel), "wb") as f:
                    f.write(img_bytes)
                asset_files.append(img_rel)

                note_txt = st.session_state.get(f"note_{idx}", "").strip()
                audio_rel = None
                if note_txt:
                    audio_rel = f"assets/audio_{idx + 1}.mp3"
                    generate_audio_sync(
                        note_txt,
                        voice_option,
                        speech_rate,
                        os.path.join(tmp_dir, audio_rel),
                        engine=tts_engine,
                    )
                    asset_files.append(audio_rel)
                    time.sleep(0.4)

                slides_meta.append({"image": img_rel, "audio": audio_rel, "note": note_txt})
                progress_bar.progress((idx + 1) / total)

            status_text.text("Đang tạo gói SCORM 2004...")
            html_code = build_player_html(lesson_title, slides_meta, valid_quizzes, pass_percent)
            manifest_code = build_imsmanifest(lesson_title, asset_files)

            zip_buf = io.BytesIO()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("imsmanifest.xml", manifest_code)
                zf.writestr("index.html", html_code)
                for rel in asset_files:
                    zf.write(os.path.join(tmp_dir, rel), arcname=rel)

            zip_buf.seek(0)
            status_text.success("✅ Hoàn tất! Bạn có thể tải gói SCORM 2004 bên dưới.")
            st.download_button(
                label="⬇️ Tải xuống SCORM_2004_Lesson.zip",
                data=zip_buf,
                file_name="SCORM_2004_Lesson.zip",
                mime="application/zip",
            )
