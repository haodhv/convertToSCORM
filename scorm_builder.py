import html
import io
import json
import os
from pathlib import PurePosixPath
import zipfile

from word_exporter import normalize_quiz_item

PROJECT_DATA_FILENAME = "project_data.json"
PROJECT_DATA_FORMAT = "scorm2004_ai_bro_project"
PROJECT_DATA_VERSION = 1

MAX_SCORM_ZIP_BYTES = 200 * 1024 * 1024  # 200 MB
MAX_SCORM_UNCOMPRESSED_BYTES = 400 * 1024 * 1024  # 400 MB (anti zip-bomb)
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a"}
ALLOWED_SETTINGS_KEYS = {
    "pass_percent",
    "require_audio_finish",
    "img_dpi",
    "tts_engine",
    "voice_profile",
    "speech_rate",
    "speech_pitch",
    "narration_style",
    "add_intro_outro",
}


def _validate_safe_zip_member(member_path: str) -> str:
    """Chặn đứng Path Traversal / Zip Slip (../, đường dẫn tuyệt đối, ký tự null)."""
    if not member_path or "\x00" in member_path:
        raise ValueError("Phát hiện đường dẫn tệp không hợp lệ bên trong gói nén (.zip).")
    normalized = member_path.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValueError(f"Từ chối đường dẫn tuyệt đối không an toàn trong gói nén: `{member_path}`.")
    posix_path = PurePosixPath(normalized)
    if any(part == ".." for part in posix_path.parts):
        raise ValueError(
            f"Phát hiện nguy cơ Path Traversal (Zip Slip) trong gói nén: `{member_path}`."
        )
    return str(posix_path)


def _safe_json_for_script(data) -> str:
    """Thoát ký tự nguy hiểm trước khi nhúng JSON trực tiếp vào thẻ <script> (chống XSS)."""
    raw = json.dumps(data, ensure_ascii=False)
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _sanitize_settings_for_export(settings: dict) -> dict:
    """Chỉ giữ lại các khóa cấu hình hợp lệ; tuyệt đối không lưu API Key hay bí mật vào gói SCORM."""
    if not isinstance(settings, dict):
        return {}
    clean: dict = {}
    for k, v in settings.items():
        if k in ALLOWED_SETTINGS_KEYS:
            clean[k] = v
    return clean


def get_active_scorm_quizzes(
    quizzes: list[dict], max_count: int | None = None, num_slides: int = 1
) -> list[dict]:
    selected = []
    for q in quizzes:
        norm = normalize_quiz_item(q, num_slides)
        if norm["question"] and norm["included"]:
            selected.append(norm)
    if max_count is not None:
        return selected[: max(0, int(max_count))]
    return selected


def build_scorm_steps(
    slides_meta: list[dict],
    selected_quizzes: list[dict],
    insert_mode: str = "end",
    every_n_slides: int = 2,
) -> list[dict]:
    num_slides = len(slides_meta)
    steps: list[dict] = []

    if num_slides == 0:
        for q_idx, q in enumerate(selected_quizzes):
            steps.append({
                "type": "quiz",
                "quizIndex": q_idx,
                "question": q["question"],
                "options": q["options"],
                "answer": q["answer"],
                "explanation": q.get("explanation", ""),
            })
        return steps

    quizzes_after_slide: dict[int, list[tuple[int, dict]]] = {
        i: [] for i in range(1, num_slides + 1)
    }

    if insert_mode == "even" and selected_quizzes:
        step_n = max(1, int(every_n_slides))
        q_cursor = 0
        for slide_num in range(1, num_slides + 1):
            if q_cursor >= len(selected_quizzes):
                break
            if slide_num % step_n == 0:
                quizzes_after_slide[slide_num].append((q_cursor, selected_quizzes[q_cursor]))
                q_cursor += 1
        while q_cursor < len(selected_quizzes):
            quizzes_after_slide[num_slides].append((q_cursor, selected_quizzes[q_cursor]))
            q_cursor += 1
    elif insert_mode == "custom" and selected_quizzes:
        for q_idx, q in enumerate(selected_quizzes):
            target = max(1, min(int(q.get("insert_after_slide", num_slides)), num_slides))
            quizzes_after_slide[target].append((q_idx, q))
    else:
        for q_idx, q in enumerate(selected_quizzes):
            quizzes_after_slide[num_slides].append((q_idx, q))

    for s_idx, s_meta in enumerate(slides_meta):
        steps.append({
            "type": "slide",
            "slideIndex": s_idx,
            "image": s_meta["image"],
            "audio": s_meta.get("audio"),
            "note": s_meta.get("note", ""),
        })
        for q_idx, q in quizzes_after_slide.get(s_idx + 1, []):
            steps.append({
                "type": "quiz",
                "quizIndex": q_idx,
                "question": q["question"],
                "options": q["options"],
                "answer": q["answer"],
                "explanation": q.get("explanation", ""),
            })

    return steps


def format_steps_preview_html(steps: list[dict], max_items: int = 36) -> str:
    """Sinh HTML sơ đồ xem trước thứ tự trình chiếu trực quan (Slide 1 -> Slide 2 -> [Câu hỏi 1] -> ...)."""
    if not steps:
        return '<span style="color:#64748B;font-size:0.86rem;">Chưa có bước trình chiếu nào.</span>'
    chips = []
    for step in steps[:max_items]:
        if step.get("type") == "slide":
            chips.append(
                f'<span class="flow-chip slide">Slide {int(step["slideIndex"]) + 1}</span>'
            )
        else:
            chips.append(
                f'<span class="flow-chip quiz">[Câu hỏi {int(step["quizIndex"]) + 1}]</span>'
            )
    body = '<span class="flow-arrow">→</span>'.join(chips)
    if len(steps) > max_items:
        body += f'<span class="flow-arrow">→</span><span class="flow-chip more">+{len(steps) - max_items} bước nữa</span>'
    return f'<div class="flow-diagram">{body}</div>'


def build_project_data(
    lesson_title: str,
    settings: dict,
    slides_data: list[dict],
    quizzes: list[dict],
    quiz_config: dict,
) -> dict:
    return {
        "format": PROJECT_DATA_FORMAT,
        "version": PROJECT_DATA_VERSION,
        "lesson_title": lesson_title,
        "settings": _sanitize_settings_for_export(settings),
        "slides": slides_data,
        "quiz_config": quiz_config,
        "quizzes": quizzes,
    }


def parse_scorm_project_zip(uploaded_zip) -> tuple[dict, list[str]]:
    if hasattr(uploaded_zip, "seek"):
        uploaded_zip.seek(0)
    raw_bytes = uploaded_zip.read()
    if not raw_bytes:
        raise ValueError("Tệp tải lên bị rỗng.")
    if len(raw_bytes) > MAX_SCORM_ZIP_BYTES:
        raise ValueError("Dung lượng tệp SCORM (.zip) vượt quá giới hạn cho phép (200 MB).")

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
    except zipfile.BadZipFile as e:
        raise ValueError("Tệp không phải định dạng nén .zip hợp lệ.") from e

    warnings: list[str] = []
    with zf:
        total_uncompressed = 0
        safe_member_map: dict[str, str] = {}
        for info in zf.infolist():
            safe_name = _validate_safe_zip_member(info.filename)
            total_uncompressed += max(0, info.file_size)
            if total_uncompressed > MAX_SCORM_UNCOMPRESSED_BYTES:
                raise ValueError(
                    "Tổng dung lượng giải nén vượt quá ngưỡng an toàn (400 MB). Tệp bị từ chối để bảo vệ hệ thống."
                )
            safe_member_map[safe_name] = info.filename

        if PROJECT_DATA_FILENAME not in safe_member_map:
            raise ValueError(
                f"Tệp SCORM (.zip) này không chứa tệp dữ liệu dự án tương thích (`{PROJECT_DATA_FILENAME}`). "
                "Chỉ các gói SCORM được xuất từ phiên bản hỗ trợ lưu dự án của ứng dụng này mới có thể mở lại để chỉnh sửa."
            )

        try:
            project_json = json.loads(
                zf.read(safe_member_map[PROJECT_DATA_FILENAME]).decode("utf-8")
            )
        except Exception as e:
            raise ValueError(f"Không thể đọc dữ liệu trong `{PROJECT_DATA_FILENAME}`: {e}") from e

        if not isinstance(project_json, dict) or project_json.get("format") != PROJECT_DATA_FORMAT:
            raise ValueError(
                "Tệp `project_data.json` không đúng định dạng dự án của ứng dụng SCORM 2004 AI Bro."
            )

        raw_slides = project_json.get("slides")
        if not isinstance(raw_slides, list) or not raw_slides:
            raise ValueError("Dự án trong gói SCORM không chứa dữ liệu trang chiếu nào.")

        pages_img: list[bytes] = []
        pages_text: list[str] = []
        notes: list[str] = []
        slide_audios: dict[int, dict] = {}

        for idx, s_info in enumerate(raw_slides):
            if not isinstance(s_info, dict):
                raise ValueError(f"Dữ liệu trang chiếu số {idx + 1} không hợp lệ.")
            raw_img_path = str(s_info.get("image", ""))
            img_path = _validate_safe_zip_member(raw_img_path)
            img_ext = os.path.splitext(img_path)[1].lower()
            if img_ext not in ALLOWED_IMAGE_EXTS:
                raise ValueError(f"Định dạng ảnh không được hỗ trợ trong gói SCORM: `{img_path}`.")
            if img_path not in safe_member_map:
                raise ValueError(
                    f"Thiếu tệp ảnh trang chiếu `{img_path or f'slide_{idx + 1}'}` trong gói SCORM."
                )
            img_bytes = zf.read(safe_member_map[img_path])
            if not img_bytes:
                raise ValueError(f"Tệp ảnh `{img_path}` trong gói SCORM bị rỗng.")

            pages_img.append(img_bytes)
            pages_text.append(str(s_info.get("text", "")))
            notes.append(str(s_info.get("note", "")))

            raw_aud_path = str(s_info.get("audio") or "").strip()
            if raw_aud_path:
                aud_path = _validate_safe_zip_member(raw_aud_path)
                aud_ext_dot = os.path.splitext(aud_path)[1].lower()
                if aud_ext_dot not in ALLOWED_AUDIO_EXTS:
                    warnings.append(
                        f"Trang {idx + 1}: Bỏ qua tệp âm thanh có định dạng không hợp lệ (`{aud_path}`)."
                    )
                elif aud_path in safe_member_map:
                    aud_bytes = zf.read(safe_member_map[aud_path])
                    if aud_bytes:
                        ext = str(
                            s_info.get("audio_ext") or aud_ext_dot.lstrip(".") or "mp3"
                        )
                        slide_audios[idx] = {
                            "bytes": aud_bytes,
                            "ext": ext,
                            "source": str(s_info.get("audio_source") or "Khôi phục từ gói SCORM"),
                            "is_upload": True,
                        }
                else:
                    warnings.append(
                        f"Trang {idx + 1}: Không tìm thấy tệp âm thanh `{aud_path}` trong gói nén."
                    )

        num_slides = len(pages_img)
        raw_quizzes = project_json.get("quizzes", [])
        quizzes = [
            normalize_quiz_item(q, num_slides)
            for q in raw_quizzes
            if isinstance(q, dict)
        ]

        raw_qcfg = project_json.get("quiz_config", {})
        if not isinstance(raw_qcfg, dict):
            raw_qcfg = {}
        insert_mode = raw_qcfg.get("insert_mode", "end")
        if insert_mode not in ("end", "even", "custom"):
            insert_mode = "end"
        try:
            every_n = max(1, min(int(raw_qcfg.get("every_n_slides", 2)), max(1, num_slides)))
        except (TypeError, ValueError):
            every_n = 2
        selected_count = sum(1 for q in quizzes if q["question"] and q["included"])
        raw_max_count = raw_qcfg.get("max_count", selected_count)
        try:
            max_count = max(0, min(int(raw_max_count), max(0, selected_count)))
        except (TypeError, ValueError):
            max_count = selected_count

        settings = _sanitize_settings_for_export(project_json.get("settings", {}))

        payload = {
            "lesson_title": str(project_json.get("lesson_title", "Bài giảng điện tử SCORM 2004")),
            "settings": settings,
            "pages_img": pages_img,
            "pages_text": pages_text,
            "notes": notes,
            "slide_audios": slide_audios,
            "quizzes": quizzes,
            "quiz_config": {
                "insert_mode": insert_mode,
                "every_n_slides": every_n,
                "max_count": max_count,
            },
        }
        return payload, warnings


def build_imsmanifest(title: str, asset_files: list[str]) -> str:
    safe_title = html.escape(title, quote=True)
    files_xml = "\n".join([f'      <file href="{html.escape(f, quote=True)}"/>' for f in asset_files])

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


def build_player_html(
    title: str,
    steps: list[dict],
    pass_percent: int,
    require_audio_finish: bool = False,
) -> str:
    scorm_payload = {
        "steps": steps,
        "passPercent": int(pass_percent),
        "requireAudioFinish": bool(require_audio_finish),
    }
    scorm_data_json = _safe_json_for_script(scorm_payload)
    safe_title = html.escape(title, quote=True)

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }}
    body {{ background: #0f172a; color: #f8fafc; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
    header {{ background: linear-gradient(135deg, #1e3a8a, #4c1d95); padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; }}
    header h1 {{ font-size: 16px; font-weight: 600; }}
    .progress-text {{ font-size: 14px; color: #cbd5e1; }}
    main {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 16px; overflow-y: auto; position: relative; }}
    main img {{ max-width: 100%; max-height: 100%; object-fit: contain; border-radius: 8px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); background: #fff; }}
    .start-overlay {{ position: fixed; inset: 0; background: rgba(15, 23, 42, 0.92); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 50; padding: 20px; }}
    .start-card {{ background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 32px 28px; max-width: 480px; width: 100%; text-align: center; box-shadow: 0 20px 45px rgba(0,0,0,0.45); }}
    .start-card h2 {{ font-size: 20px; margin-bottom: 10px; color: #f8fafc; }}
    .start-card p {{ font-size: 14px; color: #cbd5e1; line-height: 1.5; margin-bottom: 22px; }}
    .start-btn {{ background: linear-gradient(135deg, #1d4ed8, #7c3aed); color: #fff; border: none; padding: 12px 28px; border-radius: 10px; font-size: 16px; font-weight: 700; cursor: pointer; }}
    .start-btn:hover {{ filter: brightness(1.08); }}
    .caption-box {{ position: absolute; bottom: 18px; left: 50%; transform: translateX(-50%); background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(6px); color: #f8fafc; padding: 12px 18px; border-radius: 10px; max-width: 84%; width: min(760px, 88%); max-height: 28vh; overflow-y: auto; font-size: 15px; line-height: 1.55; text-align: left; border: 1px solid rgba(148, 163, 184, 0.35); box-shadow: 0 8px 24px rgba(0,0,0,0.4); white-space: pre-wrap; word-wrap: break-word; display: none; z-index: 6; }}
    .caption-box.empty {{ text-align: center; color: #cbd5e1; font-style: italic; }}
    button.secondary.active {{ background: #059669; color: #ffffff; }}
    .slide-summary-banner {{ position: absolute; top: 18px; left: 50%; transform: translateX(-50%); background: rgba(5, 150, 105, 0.94); border: 1px solid #34d399; color: #ecfdf5; padding: 10px 18px; border-radius: 8px; max-width: 85%; font-size: 14px; font-weight: 600; text-align: center; display: none; z-index: 5; }}
    .slide-summary-banner.failed {{ background: rgba(127, 29, 29, 0.94); border-color: #ef4444; color: #fee2e2; }}
    .quiz-container {{ background: #1e293b; padding: 26px; border-radius: 12px; max-width: 720px; width: 100%; border: 1px solid #334155; display: none; }}
    .quiz-container h2 {{ margin-bottom: 14px; font-size: 19px; color: #38bdf8; }}
    .question-text {{ font-size: 17px; font-weight: 600; line-height: 1.5; margin-bottom: 16px; color: #f8fafc; }}
    .quiz-options {{ display: flex; flex-direction: column; gap: 10px; }}
    .quiz-opt-btn {{ width: 100%; text-align: left; padding: 12px 16px; background: #0f172a; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; cursor: pointer; font-size: 15px; line-height: 1.4; transition: border-color 0.15s, background 0.15s; }}
    .quiz-opt-btn:hover:not(:disabled) {{ border-color: #38bdf8; background: #172554; }}
    .quiz-opt-btn:disabled {{ cursor: default; opacity: 1; }}
    .quiz-opt-btn.correct {{ background: #064e3b; border-color: #10b981; color: #d1fae5; }}
    .quiz-opt-btn.wrong {{ background: #7f1d1d; border-color: #ef4444; color: #fee2e2; }}
    .quiz-feedback {{ margin-top: 14px; padding: 12px 14px; border-radius: 8px; font-weight: 600; font-size: 14px; line-height: 1.5; display: none; white-space: pre-line; }}
    .quiz-feedback.ok {{ background: rgba(5, 150, 105, 0.2); border: 1px solid #10b981; color: #6ee7b7; }}
    .quiz-feedback.err {{ background: rgba(220, 38, 38, 0.2); border: 1px solid #ef4444; color: #fca5a5; }}
    .quiz-result {{ margin-top: 16px; padding: 16px; border-radius: 8px; font-weight: 600; font-size: 15px; line-height: 1.5; display: none; }}
    footer {{ background: #1e293b; padding: 10px 20px; display: flex; justify-content: space-between; align-items: center; gap: 12px; border-top: 1px solid #334155; flex-wrap: wrap; }}
    .controls {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
    .footer-right {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .brand-note {{ font-size: 12px; color: #94a3b8; }}
    button {{ background: linear-gradient(135deg, #1d4ed8, #7c3aed); color: white; border: none; padding: 8px 16px; border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 500; }}
    button:hover:not(:disabled) {{ filter: brightness(1.08); }}
    button:disabled {{ background: #475569; cursor: not-allowed; opacity: 0.7; }}
    button.secondary {{ background: #334155; }}
    audio {{ height: 36px; max-width: 240px; }}
  </style>
</head>
<body>
  <div class="start-overlay" id="startOverlay">
    <div class="start-card">
      <h2>🎓 {safe_title}</h2>
      <p id="startDesc">Nhấn nút bên dưới để bắt đầu học và kích hoạt tự động phát âm thanh thuyết minh.</p>
      <button type="button" class="start-btn" id="startLessonBtn">▶ Bắt đầu bài giảng</button>
    </div>
  </div>

  <header>
    <h1>{safe_title}</h1>
    <div class="progress-text" id="pageIndicator">Trang 1 / 1</div>
  </header>

  <main>
    <div class="slide-summary-banner" id="slideSummaryBanner"></div>
    <img id="slideImg" src="" alt="Trang trình chiếu" />
    <div class="caption-box" id="captionBox"></div>

    <div class="quiz-container" id="quizContainer">
      <h2 id="quizHeader">📝 Câu hỏi trắc nghiệm</h2>
      <div class="question-text" id="quizQuestionText"></div>
      <div class="quiz-options" id="quizOptions"></div>
      <div class="quiz-feedback" id="quizFeedback"></div>
      <div class="quiz-result" id="quizResult"></div>
    </div>
  </main>

  <footer>
    <div class="controls">
      <button type="button" id="prevBtn" onclick="changeSlide(-1)">← Trang trước</button>
      <button type="button" id="nextBtn" onclick="changeSlide(1)">Trang sau →</button>
      <button type="button" class="secondary" id="captionBtn" aria-pressed="false">💬 Phụ đề</button>
    </div>
    <div class="footer-right">
      <button type="button" class="secondary" id="audioToggleBtn" onclick="toggleAudioPlay()" style="display:none;">🔊 Phát</button>
      <audio id="audioPlayer" controls preload="auto"></audio>
      <span class="brand-note">Bài giảng điện tử SCORM 2004</span>
    </div>
  </footer>

  <script type="application/json" id="scorm-data">{scorm_data_json}</script>
  <script>
    let scormConfig = {{ steps: [], passPercent: 80, requireAudioFinish: false }};
    try {{
      const dataEl = document.getElementById("scorm-data");
      if (dataEl && dataEl.textContent) {{
        scormConfig = JSON.parse(dataEl.textContent);
      }}
    }} catch (err) {{
      document.body.innerHTML = '<div style="padding:32px;color:#fecaca;font-family:sans-serif;">Lỗi nạp dữ liệu bài giảng SCORM.</div>';
      throw err;
    }}

    const steps = Array.isArray(scormConfig.steps) ? scormConfig.steps : [];
    const passPercent = Number(scormConfig.passPercent || 80);
    const requireAudioFinish = Boolean(scormConfig.requireAudioFinish);
    const totalSteps = steps.length;
    const quizSteps = steps.filter(s => s.type === "quiz");
    const totalQuizzes = quizSteps.length;
    const hasQuiz = totalQuizzes > 0;

    let currentIndex = 0;
    let maxVisited = 0;
    let showCaption = false;
    let scormTerminated = false;
    let lessonFinished = false;
    let lessonStarted = false;
    let autoAdvanceTimer = null;
    const quizAnswers = new Array(totalQuizzes).fill(null);
    const completedAudioSteps = new Set();

    let scormAPI = null;
    let scormVersion = null; // "2004" | "1.2" | null

    function findAPI2004(win) {{
      let attempts = 0;
      try {{
        while ((win.API_1484_11 == null) && (win.parent != null) && (win.parent != win)) {{
          attempts++;
          if (attempts > 10) return null;
          win = win.parent;
        }}
        return win.API_1484_11 || null;
      }} catch (e) {{
        return null;
      }}
    }}

    function findAPI12(win) {{
      let attempts = 0;
      try {{
        while ((win.API == null) && (win.parent != null) && (win.parent != win)) {{
          attempts++;
          if (attempts > 10) return null;
          win = win.parent;
        }}
        return win.API || null;
      }} catch (e) {{
        return null;
      }}
    }}

    function scormGet(key2004, key12) {{
      if (!scormAPI) return "";
      try {{
        if (scormVersion === "2004") return scormAPI.GetValue(key2004) || "";
        if (scormVersion === "1.2") {{
          let val = "";
          try {{ val = scormAPI.LMSGetValue(key12) || ""; }} catch (e1) {{}}
          if (!val && key2004 !== key12) {{
            try {{ val = scormAPI.LMSGetValue(key2004) || ""; }} catch (e2) {{}}
          }}
          return val;
        }}
      }} catch (e) {{}}
      return "";
    }}

    function scormSet(key2004, key12, value) {{
      if (!scormAPI) return;
      const strVal = String(value);
      try {{
        if (scormVersion === "2004") {{
          scormAPI.SetValue(key2004, strVal);
        }} else if (scormVersion === "1.2") {{
          try {{ scormAPI.LMSSetValue(key12, strVal); }} catch (e1) {{}}
          if (key12 === "cmi.core.suspend_data") {{
            try {{ scormAPI.LMSSetValue("cmi.suspend_data", strVal); }} catch (e2) {{}}
          }}
        }}
      }} catch (e) {{}}
    }}

    function scormCommit() {{
      if (!scormAPI) return;
      try {{
        if (scormVersion === "2004") scormAPI.Commit("");
        else if (scormVersion === "1.2") scormAPI.LMSCommit("");
      }} catch (e) {{}}
    }}

    function initSCORM() {{
      const api2004 = findAPI2004(window) || (window.opener ? findAPI2004(window.opener) : null);
      if (api2004) {{
        scormAPI = api2004;
        scormVersion = "2004";
        try {{ scormAPI.Initialize(""); }} catch (e) {{}}
      }} else {{
        const api12 = findAPI12(window) || (window.opener ? findAPI12(window.opener) : null);
        if (api12) {{
          scormAPI = api12;
          scormVersion = "1.2";
          try {{ scormAPI.LMSInitialize(""); }} catch (e) {{}}
        }}
      }}
      if (!scormAPI) return;

      // Khôi phục tiến độ học (Resume) tương thích cả SCORM 2004 & SCORM 1.2
      try {{
        const rawSuspend = scormGet("cmi.suspend_data", "cmi.core.suspend_data");
        if (rawSuspend) {{
          const saved = JSON.parse(rawSuspend);
          if (saved && typeof saved === "object") {{
            if (typeof saved.c === "number" && saved.c >= 0 && saved.c < totalSteps) {{
              currentIndex = saved.c;
            }}
            if (typeof saved.m === "number" && saved.m >= 0 && saved.m < totalSteps) {{
              maxVisited = Math.max(currentIndex, saved.m);
            }}
            if (Array.isArray(saved.q) && saved.q.length === totalQuizzes) {{
              saved.q.forEach((val, idx) => {{
                if (val === null || (typeof val === "number" && val >= 0 && val <= 3)) {{
                  quizAnswers[idx] = val;
                }}
              }});
            }}
            if (Array.isArray(saved.a)) {{
              saved.a.forEach(idx => {{
                if (typeof idx === "number") completedAudioSteps.add(idx);
              }});
            }}
            if (saved.f === 1 || saved.f === true) {{
              lessonFinished = true;
            }}
          }}
        }} else {{
          const loc = parseInt(scormGet("cmi.location", "cmi.core.lesson_location"), 10);
          if (!isNaN(loc) && loc >= 0 && loc < totalSteps) {{
            currentIndex = loc;
            maxVisited = loc;
          }}
        }}
      }} catch (e) {{}}

      if (!lessonFinished) {{
        scormSet("cmi.completion_status", "cmi.core.lesson_status", "incomplete");
      }}
      scormCommit();

      if ((currentIndex > 0 || quizAnswers.some(a => a !== null)) && startLessonBtn) {{
        startLessonBtn.textContent = `▶ Tiếp tục bài giảng (Bước ${{currentIndex + 1}} / ${{totalSteps}})`;
        if (startDesc) {{
          startDesc.textContent = "Hệ thống đã khôi phục tiến độ học trước đó của bạn. Nhấn nút bên dưới để tiếp tục.";
        }}
      }}
    }}

    function saveSuspendState() {{
      if (!scormAPI || totalSteps === 0) return;
      try {{
        // Tối giản dữ liệu để luôn nằm gọn dưới giới hạn 4.096 ký tự của SCORM 1.2
        let stateObj = {{
          c: currentIndex,
          m: maxVisited,
          q: quizAnswers,
          a: Array.from(completedAudioSteps),
          f: lessonFinished ? 1 : 0,
        }};
        let serialized = JSON.stringify(stateObj);
        if (serialized.length > 4000) {{
          stateObj = {{
            c: currentIndex,
            m: maxVisited,
            q: quizAnswers,
            f: lessonFinished ? 1 : 0,
          }};
          serialized = JSON.stringify(stateObj).slice(0, 4000);
        }}
        scormSet("cmi.suspend_data", "cmi.core.suspend_data", serialized);
        scormSet("cmi.location", "cmi.core.lesson_location", String(currentIndex));
        scormSet("cmi.exit", "cmi.core.exit", lessonFinished ? (scormVersion === "1.2" ? "" : "normal") : "suspend");
      }} catch (e) {{}}
    }}

    function isSafeAssetPath(p) {{
      return typeof p === "string" && /^(?:assets|media)\\/[A-Za-z0-9_.\\-]+$/.test(p);
    }}

    function allQuizzesAnswered() {{
      return quizAnswers.every(a => a !== null);
    }}

    function computeQuizSummary() {{
      let correct = 0;
      quizSteps.forEach(q => {{
        if (quizAnswers[q.quizIndex] === q.answer) correct++;
      }});
      const score10 = Number(((correct * 10) / totalQuizzes).toFixed(2));
      const pass10 = Number(((passPercent / 100) * 10).toFixed(2));
      const percent = Math.round((correct / totalQuizzes) * 100);
      const scaled = (correct / totalQuizzes).toFixed(4);
      const passed = percent >= passPercent;
      return {{ correct, score10, pass10, percent, scaled, passed }};
    }}

    function commitQuizScoreToSCORM(summary, markCompleted) {{
      if (!scormAPI) return;
      scormSet("cmi.score.min", "cmi.core.score.min", "0");
      scormSet("cmi.score.max", "cmi.core.score.max", "10");
      scormSet("cmi.score.raw", "cmi.core.score.raw", String(summary.score10));
      if (scormVersion === "2004") {{
        scormSet("cmi.score.scaled", "cmi.core.score.raw", String(summary.scaled));
        scormSet("cmi.success_status", "cmi.core.lesson_status", summary.passed ? "passed" : "failed");
        if (markCompleted) {{
          scormSet("cmi.completion_status", "cmi.core.lesson_status", "completed");
          scormSet("cmi.exit", "cmi.core.exit", "normal");
        }}
      }} else if (scormVersion === "1.2" && markCompleted) {{
        scormSet("cmi.completion_status", "cmi.core.lesson_status", summary.passed ? "passed" : "failed");
        scormSet("cmi.exit", "cmi.core.exit", "");
      }}
      scormCommit();
    }}

    function isLastStepReady() {{
      if (totalSteps === 0) return false;
      if (maxVisited < totalSteps - 1) return false;
      const lastItem = steps[totalSteps - 1];
      if (lastItem.type === "quiz") {{
        return allQuizzesAnswered();
      }}
      const audioOk = !requireAudioFinish || !lastItem.audio || completedAudioSteps.has(totalSteps - 1);
      return audioOk && (!hasQuiz || allQuizzesAnswered());
    }}

    function updateSlideProgress() {{
      if (scormAPI && totalSteps > 0) {{
        if (scormVersion === "2004") {{
          const progress = ((maxVisited + 1) / totalSteps).toFixed(2);
          scormSet("cmi.progress_measure", "cmi.core.lesson_location", progress);
        }}
        saveSuspendState();
      }}

      if (!lessonFinished && isLastStepReady()) {{
        if (!hasQuiz) {{
          lessonFinished = true;
          if (scormAPI) {{
            scormSet("cmi.score.min", "cmi.core.score.min", "0");
            scormSet("cmi.score.max", "cmi.core.score.max", "10");
            scormSet("cmi.score.raw", "cmi.core.score.raw", "10");
            if (scormVersion === "2004") {{
              scormSet("cmi.score.scaled", "cmi.core.score.raw", "1");
              scormSet("cmi.completion_status", "cmi.core.lesson_status", "completed");
              scormSet("cmi.success_status", "cmi.core.lesson_status", "passed");
            }} else {{
              scormSet("cmi.completion_status", "cmi.core.lesson_status", "completed");
            }}
            saveSuspendState();
            scormCommit();
          }}
        }} else if (steps[currentIndex] && steps[currentIndex].type === "slide") {{
          lessonFinished = true;
          const summary = computeQuizSummary();
          commitQuizScoreToSCORM(summary, true);
          saveSuspendState();
          scormCommit();
          const banner = document.getElementById("slideSummaryBanner");
          banner.className = "slide-summary-banner" + (summary.passed ? "" : " failed");
          banner.textContent = `🎉 Hoàn thành bài giảng! Trắc nghiệm: Đúng ${{summary.correct}}/${{totalQuizzes}} câu — Điểm: ${{summary.score10}}/10 (${{summary.percent}}%) - ${{summary.passed ? "ĐẠT" : "CHƯA ĐẠT (Yêu cầu " + summary.pass10 + "/10)"}}.`;
          banner.style.display = "block";
        }}
      }} else {{
        scormCommit();
      }}
    }}

    function terminateSCORM() {{
      if (scormAPI && !scormTerminated) {{
        saveSuspendState();
        scormCommit();
        scormTerminated = true;
        try {{
          if (scormVersion === "2004") scormAPI.Terminate("");
          else if (scormVersion === "1.2") scormAPI.LMSFinish("");
        }} catch (e) {{}}
      }}
    }}

    function closeScormLesson() {{
      terminateSCORM();
      try {{ window.open("", "_self"); }} catch (e) {{}}
      try {{ window.close(); }} catch (e) {{}}
      try {{ if (window.top && window.top !== window) window.top.close(); }} catch (e) {{}}
      const resultDiv = document.getElementById("quizResult");
      if (resultDiv) {{
        const note = document.createElement("div");
        note.style.marginTop = "8px";
        note.style.fontSize = "13px";
        note.style.fontWeight = "400";
        note.textContent = "✅ Đã lưu kết quả và kết thúc phiên SCORM. Nếu trình duyệt chặn tự đóng, bạn có thể đóng cửa sổ này.";
        resultDiv.appendChild(note);
      }}
    }}

    const slideImg = document.getElementById("slideImg");
    const audioPlayer = document.getElementById("audioPlayer");
    const audioToggleBtn = document.getElementById("audioToggleBtn");
    const startOverlay = document.getElementById("startOverlay");
    const startLessonBtn = document.getElementById("startLessonBtn");
    const startDesc = document.getElementById("startDesc");
    const pageIndicator = document.getElementById("pageIndicator");
    const prevBtn = document.getElementById("prevBtn");
    const nextBtn = document.getElementById("nextBtn");
    const captionBox = document.getElementById("captionBox");
    const captionBtn = document.getElementById("captionBtn");
    const quizContainer = document.getElementById("quizContainer");
    const slideSummaryBanner = document.getElementById("slideSummaryBanner");

    function updateAudioBtnState() {{
      if (!audioToggleBtn) return;
      audioToggleBtn.textContent = audioPlayer.paused ? "🔊 Phát" : "⏸ Tạm dừng";
    }}

    function toggleAudioPlay() {{
      if (!audioPlayer.getAttribute("src")) return;
      if (audioPlayer.paused) {{
        audioPlayer.play().catch(() => {{}});
      }} else {{
        audioPlayer.pause();
      }}
      updateAudioBtnState();
    }}

    audioPlayer.addEventListener("play", updateAudioBtnState);
    audioPlayer.addEventListener("pause", updateAudioBtnState);
    audioPlayer.addEventListener("ended", () => {{
      completedAudioSteps.add(currentIndex);
      updateAudioBtnState();
      if (currentIndex < totalSteps - 1) {{
        nextBtn.disabled = false;
        nextBtn.textContent = "Trang sau →";
      }}
      updateSlideProgress();
    }});

    function renderQuizQuestion(stepItem) {{
      const qIdx = stepItem.quizIndex;
      const header = document.getElementById("quizHeader");
      const qText = document.getElementById("quizQuestionText");
      const optBox = document.getElementById("quizOptions");
      const fbBox = document.getElementById("quizFeedback");
      const resultDiv = document.getElementById("quizResult");

      header.textContent = `📝 Câu hỏi ${{qIdx + 1}} / ${{totalQuizzes}}`;
      qText.textContent = stepItem.question;
      fbBox.style.display = "none";
      fbBox.className = "quiz-feedback";
      if (!lessonFinished) resultDiv.style.display = "none";

      const chosen = quizAnswers[qIdx];
      const answered = chosen !== null;

      optBox.textContent = "";
      stepItem.options.forEach((opt, oIdx) => {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "quiz-opt-btn";
        if (answered) {{
          if (oIdx === stepItem.answer) btn.classList.add("correct");
          else if (oIdx === chosen) btn.classList.add("wrong");
          btn.disabled = true;
        }} else {{
          btn.addEventListener("click", () => selectQuizOption(qIdx, oIdx));
        }}
        const label = document.createElement("strong");
        label.textContent = `${{String.fromCharCode(65 + oIdx)}}. `;
        btn.appendChild(label);
        btn.appendChild(document.createTextNode(String(opt)));
        optBox.appendChild(btn);
      }});

      if (answered) {{
        const isCorrect = chosen === stepItem.answer;
        fbBox.style.display = "block";
        fbBox.className = "quiz-feedback " + (isCorrect ? "ok" : "err");
        let fbText = isCorrect
          ? "✅ Chính xác!"
          : `❌ Chưa chính xác! Đáp án đúng là: ${{String.fromCharCode(65 + stepItem.answer)}}. ${{stepItem.options[stepItem.answer]}}`;
        if (stepItem.explanation) {{
          fbText += `\\n💡 Giải thích: ${{stepItem.explanation}}`;
        }}
        fbBox.textContent = fbText;
      }}
    }}

    function selectQuizOption(qIdx, oIdx) {{
      if (quizAnswers[qIdx] !== null) return;
      quizAnswers[qIdx] = oIdx;
      const stepItem = steps[currentIndex];
      renderQuizQuestion(stepItem);

      const isLastStep = currentIndex >= totalSteps - 1;

      if (allQuizzesAnswered()) {{
        const summary = computeQuizSummary();
        if (isLastStep) {{
          finishQuizLesson();
          return;
        }} else {{
          commitQuizScoreToSCORM(summary, false);
        }}
      }}

      saveSuspendState();
      scormCommit();

      if (!isLastStep) {{
        nextBtn.disabled = false;
        nextBtn.textContent = "Tiếp tục →";
      }}
    }}

    function finishQuizLesson() {{
      if (lessonFinished) return;
      lessonFinished = true;
      const summary = computeQuizSummary();

      const resultDiv = document.getElementById("quizResult");
      resultDiv.style.display = "block";
      resultDiv.style.background = summary.passed ? "#065f46" : "#7f1d1d";
      resultDiv.textContent = `Kết quả: Đúng ${{summary.correct}}/${{totalQuizzes}} câu — Điểm: ${{summary.score10}}/10 (${{summary.percent}}%) - ${{summary.passed ? "ĐẠT" : "CHƯA ĐẠT (Yêu cầu " + summary.pass10 + "/10)"}}. Đã lưu kết quả lên hệ thống LMS.`;

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.textContent = "✔ Kết thúc & Đóng bài giảng";
      closeBtn.style.marginTop = "12px";
      closeBtn.style.display = "block";
      closeBtn.addEventListener("click", closeScormLesson);
      resultDiv.appendChild(closeBtn);

      commitQuizScoreToSCORM(summary, true);
      saveSuspendState();
      scormCommit();

      nextBtn.disabled = true;
    }}

    function renderStep(index) {{
      if (autoAdvanceTimer) {{
        clearTimeout(autoAdvanceTimer);
        autoAdvanceTimer = null;
      }}
      if (totalSteps === 0) return;
      currentIndex = index;
      if (currentIndex > maxVisited) maxVisited = currentIndex;

      const item = steps[currentIndex];
      prevBtn.disabled = currentIndex === 0 || (lessonFinished && item.type === "quiz");
      nextBtn.textContent = "Trang sau →";

      if (item.type === "quiz") {{
        slideImg.style.display = "none";
        captionBox.style.display = "none";
        captionBtn.style.display = "none";
        slideSummaryBanner.style.display = "none";
        audioPlayer.pause();
        audioPlayer.style.display = "none";
        audioToggleBtn.style.display = "none";
        quizContainer.style.display = "block";
        renderQuizQuestion(item);
        const answered = quizAnswers[item.quizIndex] !== null;
        if (!answered) {{
          nextBtn.disabled = true;
          nextBtn.textContent = "⏳ Trả lời để tiếp tục";
        }} else {{
          nextBtn.disabled = currentIndex >= totalSteps - 1 || lessonFinished;
        }}
        pageIndicator.textContent = `Câu hỏi ${{item.quizIndex + 1}} / ${{totalQuizzes}} (Bước ${{currentIndex + 1}} / ${{totalSteps}})`;
      }} else {{
        quizContainer.style.display = "none";
        slideImg.style.display = "block";
        captionBtn.style.display = "inline-block";
        if (!lessonFinished) slideSummaryBanner.style.display = "none";

        slideImg.src = isSafeAssetPath(item.image) ? item.image : "";
        pageIndicator.textContent = `Trang ${{item.slideIndex + 1}} (Bước ${{currentIndex + 1}} / ${{totalSteps}})`;
        updateCaptionUI(item);

        if (item.audio && isSafeAssetPath(item.audio)) {{
          audioPlayer.style.display = "block";
          audioToggleBtn.style.display = "inline-block";
          audioPlayer.src = item.audio;
          audioPlayer.load();
          if (lessonStarted) {{
            audioPlayer.play().catch(() => {{}});
          }}
          updateAudioBtnState();
          if (requireAudioFinish && !completedAudioSteps.has(currentIndex)) {{
            nextBtn.disabled = true;
            nextBtn.textContent = "⏳ Nghe hết để tiếp tục";
          }} else {{
            nextBtn.disabled = currentIndex === totalSteps - 1;
          }}
        }} else {{
          audioPlayer.pause();
          audioPlayer.removeAttribute("src");
          audioPlayer.style.display = "none";
          audioToggleBtn.style.display = "none";
          nextBtn.disabled = currentIndex === totalSteps - 1;
        }}
      }}
      updateSlideProgress();
    }}

    function startLesson() {{
      lessonStarted = true;
      if (startOverlay) startOverlay.style.display = "none";
      if (audioPlayer.getAttribute("src")) {{
        audioPlayer.play().catch(() => {{}});
        updateAudioBtnState();
      }}
    }}

    if (startLessonBtn) {{
      startLessonBtn.addEventListener("click", startLesson);
    }}

    function changeSlide(step) {{
      lessonStarted = true;
      if (startOverlay) startOverlay.style.display = "none";
      const next = currentIndex + step;
      if (next >= 0 && next < totalSteps) renderStep(next);
    }}

    function getSlideCaptionText(item) {{
      if (!item || item.type !== "slide") return "";
      const raw = item.note || item.narration || item.script || item.transcript || item.notes || "";
      return String(raw).trim();
    }}

    function updateCaptionUI(item) {{
      if (!captionBox || !captionBtn) return;
      captionBtn.classList.toggle("active", showCaption);
      captionBtn.setAttribute("aria-pressed", showCaption ? "true" : "false");
      captionBtn.textContent = showCaption ? "💬 Phụ đề: Bật" : "💬 Phụ đề";

      if (!showCaption || !item || item.type !== "slide") {{
        captionBox.style.display = "none";
        return;
      }}
      const txt = getSlideCaptionText(item);
      if (txt) {{
        captionBox.classList.remove("empty");
        captionBox.textContent = txt;
      }} else {{
        captionBox.classList.add("empty");
        captionBox.textContent = "Slide này không có lời thuyết minh.";
      }}
      captionBox.scrollTop = 0;
      captionBox.style.display = "block";
    }}

    function toggleCaption() {{
      showCaption = !showCaption;
      updateCaptionUI(steps[currentIndex]);
    }}

    if (captionBtn) {{
      captionBtn.addEventListener("click", toggleCaption);
    }}

    window.addEventListener("load", () => {{
      initSCORM();
      renderStep(currentIndex);
    }});
    window.addEventListener("beforeunload", terminateSCORM);
  </script>
</body>
</html>
"""


def package_scorm_zip(
    lesson_title: str,
    slides_meta: list[dict],
    project_slides_meta: list[dict],
    asset_files: list[str],
    tmp_dir: str,
    active_scorm_quizzes: list[dict],
    all_quizzes_norm: list[dict],
    export_insert_mode: str,
    export_every_n: int,
    max_q_cfg: int,
    pass_percent: int,
    require_audio_finish: bool,
    settings: dict,
) -> io.BytesIO:
    scorm_steps = build_scorm_steps(
        slides_meta,
        active_scorm_quizzes,
        insert_mode=export_insert_mode,
        every_n_slides=export_every_n,
    )
    html_code = build_player_html(
        lesson_title,
        scorm_steps,
        pass_percent,
        require_audio_finish=require_audio_finish,
    )
    project_data = build_project_data(
        lesson_title=lesson_title,
        settings=settings,
        slides_data=project_slides_meta,
        quizzes=all_quizzes_norm,
        quiz_config={
            "insert_mode": export_insert_mode,
            "every_n_slides": export_every_n,
            "max_count": max_q_cfg,
        },
    )
    project_data_json = json.dumps(project_data, ensure_ascii=False, indent=2)
    safe_assets = [_validate_safe_zip_member(rel) for rel in asset_files]
    manifest_files = list(safe_assets) + [PROJECT_DATA_FILENAME]
    manifest_code = build_imsmanifest(lesson_title, manifest_files)

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", manifest_code)
        zf.writestr("index.html", html_code)
        zf.writestr(PROJECT_DATA_FILENAME, project_data_json.encode("utf-8"))
        for safe_rel in safe_assets:
            zf.write(os.path.join(tmp_dir, *safe_rel.split("/")), arcname=safe_rel)

    zip_buf.seek(0)
    return zip_buf
