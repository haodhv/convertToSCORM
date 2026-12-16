import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
import wave
import zipfile
from docx import Document
import edge_tts
from google import genai
from google.genai import types
from gtts import gTTS
import fitz  # PyMuPDF
import streamlit as st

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


def extract_reference_details(uploaded_files) -> tuple[str, list[dict]]:
    if not uploaded_files:
        return "", []
    all_chunks = []
    file_stats = []
    for f in uploaded_files:
        f.seek(0)
        name_lower = f.name.lower()
        text = ""
        err_msg = ""
        try:
            if name_lower.endswith(".txt"):
                text = f.read().decode("utf-8", errors="ignore")
            elif name_lower.endswith(".docx"):
                doc = Document(f)
                parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
                for table in doc.tables:
                    for row in table.rows:
                        r_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                        if r_txt:
                            parts.append(r_txt)
                text = "\n".join(parts)
            elif name_lower.endswith(".pdf"):
                pdf_doc = fitz.open(stream=f.read(), filetype="pdf")
                parts = [page.get_text("text").strip() for page in pdf_doc if page.get_text("text").strip()]
                text = "\n".join(parts)
        except Exception as e:
            err_msg = str(e)

        clean_t = text.strip()
        file_stats.append({
            "name": f.name,
            "chars": len(clean_t),
            "error": err_msg,
        })
        if clean_t:
            all_chunks.append(f"=== TÀI LIỆU THAM KHẢO: {f.name} ===\n{clean_t}")

    combined = "\n\n".join(all_chunks)
    return combined[:200000], file_stats


_VI_STOPWORDS = {
    "và", "của", "là", "các", "những", "trong", "cho", "với", "được", "một",
    "này", "khi", "để", "từ", "trên", "về", "có", "không", "như", "theo",
    "tại", "bằng", "hoặc", "nếu", "thì", "mà", "đã", "đang", "sẽ", "cũng",
    "rất", "nhiều", "hơn", "nhất", "giữa", "sau", "trước", "vào", "ra", "lại",
    "qua", "bài", "chương", "phần", "mục", "slide", "trang", "hình", "bảng",
}


def _build_ref_chunks(ref_text: str, chunk_size: int = 650) -> list[dict]:
    raw_lines = [ln.strip() for ln in ref_text.splitlines() if ln.strip()]
    chunks = []
    buf = []
    buf_len = 0
    for ln in raw_lines:
        buf.append(ln)
        buf_len += len(ln) + 1
        if buf_len >= chunk_size:
            txt = "\n".join(buf)
            tokens = [w.lower() for w in re.findall(r"\w{2,}", txt) if w.lower() not in _VI_STOPWORDS]
            bigrams = {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}
            chunks.append({"text": txt, "words": set(tokens), "bigrams": bigrams})
            buf = []
            buf_len = 0
    if buf:
        txt = "\n".join(buf)
        tokens = [w.lower() for w in re.findall(r"\w{2,}", txt) if w.lower() not in _VI_STOPWORDS]
        bigrams = {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}
        chunks.append({"text": txt, "words": set(tokens), "bigrams": bigrams})
    return chunks


def _search_ref_for_slide(slide_text: str, ref_chunks: list[dict], max_chars: int = 3800) -> str:
    if not ref_chunks or not slide_text.strip():
        return ""
    tokens = [w.lower() for w in re.findall(r"\w{2,}", slide_text) if w.lower() not in _VI_STOPWORDS]
    if not tokens:
        return ""
    s_words = set(tokens)
    s_bigrams = {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}

    raw_scores = []
    for ch in ref_chunks:
        w_hits = len(s_words & ch["words"])
        b_hits = len(s_bigrams & ch["bigrams"])
        raw_scores.append(w_hits + 3.0 * b_hits)

    ranked = []
    for idx, sc in enumerate(raw_scores):
        neighbor = (raw_scores[idx - 1] if idx > 0 else 0) * 0.35 + (raw_scores[idx + 1] if idx + 1 < len(raw_scores) else 0) * 0.35
        total_sc = sc + neighbor
        if total_sc > 0:
            ranked.append((total_sc, idx))

    if not ranked:
        return ""

    ranked.sort(key=lambda x: (-x[0], x[1]))
    selected = []
    total_len = 0
    for _, idx in ranked:
        txt = ref_chunks[idx]["text"]
        if total_len + len(txt) + 2 > max_chars:
            continue
        selected.append((idx, txt))
        total_len += len(txt) + 2
        if len(selected) >= 5:
            break

    selected.sort(key=lambda x: x[0])
    return "\n\n".join(txt for _, txt in selected)


def select_relevant_ref_for_batch(ref_text: str, slides_payload: list[dict], ref_chunks: list[dict] | None = None, max_chars: int = 55000) -> str:
    if not ref_text.strip():
        return ""
    if len(ref_text) <= max_chars:
        return ref_text

    chunks = ref_chunks if ref_chunks is not None else _build_ref_chunks(ref_text)
    batch_tokens = [
        w.lower()
        for item in slides_payload
        for w in re.findall(r"\w{2,}", item["slide_content"])
        if w.lower() not in _VI_STOPWORDS
    ]
    batch_words = set(batch_tokens)
    batch_bigrams = {f"{batch_tokens[i]} {batch_tokens[i + 1]}" for i in range(len(batch_tokens) - 1)}

    scores = []
    for ch in chunks:
        scores.append(len(batch_words & ch["words"]) + 3.0 * len(batch_bigrams & ch["bigrams"]))

    ranked = []
    for idx, ch in enumerate(chunks):
        neighbor_boost = (scores[idx - 1] if idx > 0 else 0) * 0.4 + (scores[idx + 1] if idx + 1 < len(chunks) else 0) * 0.4
        ranked.append((scores[idx] + neighbor_boost, idx, ch["text"]))

    ranked.sort(key=lambda x: (-x[0], x[1]))
    selected = []
    total_len = 0
    for _, idx, ch_txt in ranked:
        if total_len + len(ch_txt) + 2 > max_chars:
            continue
        selected.append((idx, ch_txt))
        total_len += len(ch_txt) + 2

    selected.sort(key=lambda x: x[0])
    return "\n\n".join(txt for _, txt in selected)


def _clean_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


FREE_GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]


@st.cache_resource
def get_shared_ai_cache() -> dict:
    return {}


def _cache_set(cache: dict, key: str, value, max_entries: int = 100):
    if len(cache) >= max_entries and key not in cache:
        oldest_key = next(iter(cache))
        cache.pop(oldest_key, None)
    cache[key] = value


def _parse_key_items(raw_val) -> list[str]:
    if not raw_val:
        return []
    if isinstance(raw_val, (list, tuple)):
        items = [str(x).strip() for x in raw_val]
    else:
        items = re.split(r"[\s,;]+", str(raw_val).strip())
    return [k for k in items if k]


def get_system_api_keys() -> list[str]:
    keys = []
    try:
        keys.extend(_parse_key_items(st.secrets.get("GEMINI_API_KEYS")))
        keys.extend(_parse_key_items(st.secrets.get("GEMINI_API_KEY")))
    except Exception:
        pass
    keys.extend(_parse_key_items(os.environ.get("GEMINI_API_KEYS", "")))
    keys.extend(_parse_key_items(os.environ.get("GEMINI_API_KEY", "")))

    deduped = []
    for k in keys:
        if k not in deduped:
            deduped.append(k)
    return deduped


def build_hybrid_api_keys(user_api_key: str) -> list[str]:
    system_keys = get_system_api_keys()
    rotated_system = []
    if system_keys:
        offset = st.session_state.get("pool_key_offset", 0) % len(system_keys)
        rotated_system = system_keys[offset:] + system_keys[:offset]
        st.session_state["pool_key_offset"] = (offset + 1) % len(system_keys)

    combined = []
    user_k = user_api_key.strip()
    if user_k:
        combined.append(user_k)
    for k in rotated_system:
        if k not in combined:
            combined.append(k)
    return combined


def call_gemini_with_fallback(
    api_keys: list[str],
    prompt: str,
    primary_model: str = "",
    temperature: float = 0.45,
    status_callback=None,
) -> tuple[str, str]:
    if not api_keys:
        raise RuntimeError("Chưa có Gemini API Key nào được cấu hình.")

    models_chain = [primary_model.strip()] if primary_model and primary_model.strip() else []
    for candidate in FREE_GEMINI_MODELS:
        if candidate not in models_chain:
            models_chain.append(candidate)

    clients = {k: genai.Client(api_key=k) for k in api_keys}
    invalid_keys = set()
    last_error = None
    multi_key = len(api_keys) > 1

    for m_idx, model_name in enumerate(models_chain):
        for k_idx, api_key in enumerate(api_keys):
            if api_key in invalid_keys:
                continue
            client = clients[api_key]
            max_attempts = 1 if multi_key else 2

            for attempt in range(max_attempts):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=temperature,
                        ),
                    )
                    if response and response.text:
                        return _clean_json_text(response.text), model_name
                except Exception as e:
                    last_error = e
                    err_str = str(e).lower()
                    is_invalid_key = any(k in err_str for k in ["api_key_invalid", "invalid api key", "permission_denied", "401", "403"])
                    is_rate_limit = any(k in err_str for k in ["429", "quota", "rate", "resource_exhausted", "overloaded", "503"])

                    if is_invalid_key:
                        invalid_keys.add(api_key)
                        break

                    if is_rate_limit and attempt < max_attempts - 1:
                        wait_sec = 3 * (attempt + 1)
                        if status_callback:
                            status_callback("⏳ Hệ thống đang xử lý, vui lòng đợi trong giây lát...")
                        time.sleep(wait_sec)
                    else:
                        break

    raise RuntimeError(f"Không thể nhận phản hồi từ Gemini AI: {last_error}")


def _make_content_hash(*parts) -> str:
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def generate_ai_narrations(
    api_keys: list[str],
    slide_texts: list[str],
    ref_text: str,
    style_instruction: str,
    add_intro_outro: bool = True,
    progress_callback=None,
) -> tuple[list[str], set[str]]:
    cache = get_shared_ai_cache()
    cache_key = "narr_" + _make_content_hash(slide_texts, ref_text, style_instruction, add_intro_outro)
    cached = cache.get(cache_key)
    if cached:
        if progress_callback:
            progress_callback(1.0, "✅ Hoàn tất tạo lời thuyết minh AI!")
        return list(cached["results"]), set(cached["used_models"])

    total_slides = len(slide_texts)
    results = [""] * total_slides
    used_models = set()
    batch_size = 10
    ref_chunks = _build_ref_chunks(ref_text) if ref_text.strip() else []

    for start_idx in range(0, total_slides, batch_size):
        end_idx = min(start_idx + batch_size, total_slides)
        if progress_callback:
            progress_callback(
                start_idx / total_slides,
                f"🤖 AI đang đối chiếu tài liệu & soạn lời giảng trang {start_idx + 1} đến {end_idx}/{total_slides}...",
            )

        slides_payload = []
        for idx in range(start_idx, end_idx):
            raw_s = slide_texts[idx].strip()
            matched_ref = _search_ref_for_slide(raw_s, ref_chunks) if ref_chunks else ""
            slide_entry = {
                "slide_number": idx + 1,
                "slide_content": raw_s if raw_s else "(Slide chỉ có hình ảnh/sơ đồ hoặc tiêu đề ngắn)",
            }
            if matched_ref:
                slide_entry["matched_reference"] = matched_ref
            slides_payload.append(slide_entry)

        relevant_ref = select_relevant_ref_for_batch(ref_text, slides_payload, ref_chunks=ref_chunks, max_chars=55000)

        if relevant_ref.strip():
            ref_block = f"""NGUỒN TÀI LIỆU LIÊN QUAN CHÍNH THỨC (CƠ SỞ KHOA HỌC BẮT BUỘC):
{relevant_ref}

NHIỆM VỤ ĐỐI CHIẾU TỪNG SLIDE VỚI TÀI LIỆU LIÊN QUAN:
- Mỗi phần tử trong danh sách slide có "slide_content" (ý chính trên bài giảng) và có thể kèm "matched_reference" (các đoạn trích khớp trực tiếp từ tài liệu liên quan cho riêng slide đó).
- Hãy dựa vào từng ý chính trên "slide_content", tra cứu kỹ trong "matched_reference" và NGUỒN TÀI LIỆU LIÊN QUAN để biên soạn bản thuyết minh đầy đủ kiến thức, chính xác về mặt khoa học.
- Bắt buộc làm rõ: khái niệm/định nghĩa chuẩn, bản chất khoa học, cơ chế/nguyên lý hoạt động, điều kiện áp dụng, quy trình các bước, số liệu và ví dụ thực tế có trong tài liệu (nếu có).
- Tuyệt đối KHÔNG chỉ đọc lại vài gạch đầu dòng trên slide và KHÔNG suy diễn sai lệch kiến thức so với tài liệu đã cung cấp."""
        else:
            ref_block = "Không có tài liệu liên quan đính kèm. Hãy xem nội dung từng slide là khung dàn ý chính, từ đó giảng giải đầy đủ, chuẩn xác về mặt khoa học và dễ hiểu."

        intro_outro_rule = ""
        if add_intro_outro:
            if start_idx == 0:
                intro_outro_rule += "- Riêng Slide 1: mở đầu bằng lời chào thân thiện tới người học và giới thiệu tên bài học.\n"
            if end_idx == total_slides:
                intro_outro_rule += f"- Riêng Slide {total_slides}: tóm tắt thông điệp cốt lõi toàn bài và gửi lời cảm ơn người học đã theo dõi.\n"

        prompt = f"""Bạn là giảng viên chuyên ngành đang biên soạn bản thuyết minh khoa học, đầy đủ kiến thức (kịch bản đọc audio) cho bài giảng điện tử E-Learning gồm {total_slides} slide.

{ref_block}

YÊU CẦU PHONG CÁCH GIẢNG:
{style_instruction}

QUY TẮC BẮT BUỘC:
1. Viết bằng tiếng Việt chuẩn mực, văn nói sư phạm mạch lạc, giữ đúng thuật ngữ khoa học (nếu có công thức/ký hiệu thì diễn đạt thành lời tự nhiên để phần mềm đọc âm thanh dễ nghe).
2. Không dùng ký tự đặc biệt (*, #, -, •) hay định dạng markdown. Viết thành câu văn hoàn chỉnh có dấu chấm, dấu phẩy ngắt nghỉ rõ ràng.
{intro_outro_rule}3. Trả về KẾT QUẢ DUY NHẤT là một mảng JSON hợp lệ gồm các object có 2 trường: "slide_number" (số nguyên) và "narration" (chuỗi lời thuyết minh).

DANH SÁCH CÁC SLIDE CẦN BIÊN SOẠN:
{json.dumps(slides_payload, ensure_ascii=False)}
"""

        raw_json, actual_model = call_gemini_with_fallback(
            api_keys=api_keys,
            prompt=prompt,
            temperature=0.3,
            status_callback=lambda msg: progress_callback(start_idx / total_slides, msg) if progress_callback else None,
        )
        used_models.add(actual_model)

        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            list_val = next((v for v in parsed.values() if isinstance(v, list)), None)
            if list_val is not None:
                parsed = list_val
            else:
                parsed = [{"slide_number": k, "narration": v} for k, v in parsed.items()]

        if isinstance(parsed, list):
            for seq_idx, item in enumerate(parsed):
                if not isinstance(item, dict):
                    continue
                raw_num = str(item.get("slide_number", item.get("slide", start_idx + seq_idx + 1)))
                m_num = re.search(r"\d+", raw_num)
                s_num = (int(m_num.group(0)) - 1) if m_num else (start_idx + seq_idx)
                narr = str(item.get("narration", item.get("text", item.get("content", "")))).strip()
                if 0 <= s_num < total_slides and narr:
                    results[s_num] = narr

        if end_idx < total_slides:
            time.sleep(1.5)

    if any(r.strip() for r in results):
        _cache_set(cache, cache_key, {"results": list(results), "used_models": list(used_models)})

    if progress_callback:
        progress_callback(1.0, "✅ Hoàn tất tạo lời thuyết minh AI!")
    return results, used_models


def generate_ai_quizzes(
    api_keys: list[str],
    slide_texts: list[str],
    ref_text: str,
    num_questions: int = 5,
) -> tuple[list[dict], str]:
    cache = get_shared_ai_cache()
    cache_key = "quiz_" + _make_content_hash(slide_texts, ref_text[:25000], num_questions)
    cached = cache.get(cache_key)
    if cached:
        return [dict(q) for q in cached["quizzes"]], f"{cached['model']} (cache)"

    combined_slides = "\n".join(
        [f"Slide {i + 1}: {t.strip()}" for i, t in enumerate(slide_texts) if t.strip()]
    )[:20000]

    prompt = f"""Dựa trên nội dung bài giảng và tài liệu tham khảo dưới đây, hãy tạo đúng {num_questions} câu hỏi trắc nghiệm khách quan (4 lựa chọn A, B, C, D, chỉ có 1 đáp án đúng) để kiểm tra mức độ hiểu bài của người học. Ưu tiên khai thác các kiến thức trọng tâm từ cả bài giảng và tài liệu tham khảo.

NỘI DUNG BÀI GIẢNG:
{combined_slides}

TÀI LIỆU THAM KHẢO:
{ref_text[:25000]}

YÊU CẦU ĐỊNH DẠNG JSON BẮT BUỘC:
Trả về một mảng JSON gồm {num_questions} phần tử, mỗi phần tử có cấu trúc chính xác:
{{
  "question": "Nội dung câu hỏi?",
  "options": ["Phương án A", "Phương án B", "Phương án C", "Phương án D"],
  "answer": 0
}}
(Trong đó "answer" là chỉ số của đáp án đúng: 0 là A, 1 là B, 2 là C, 3 là D).
"""

    raw_json, actual_model = call_gemini_with_fallback(
        api_keys=api_keys,
        prompt=prompt,
        temperature=0.3,
    )

    data = json.loads(raw_json)
    if isinstance(data, dict) and "questions" in data:
        data = data["questions"]

    clean_quizzes = []
    for q in data:
        opts = q.get("options", [])
        if len(opts) >= 4:
            clean_quizzes.append({
                "question": str(q.get("question", "")).strip(),
                "options": [str(opts[i]).strip() for i in range(4)],
                "answer": int(q.get("answer", 0)) % 4,
            })
    if clean_quizzes:
        _cache_set(cache, cache_key, {"quizzes": [dict(q) for q in clean_quizzes], "model": actual_model})
    return clean_quizzes, actual_model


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


def export_notes_to_docx(title: str, notes: list[str]) -> bytes:
    doc = Document()
    doc.add_heading(f"KỊCH BẢN THUYẾT MINH: {title}", level=1)
    for idx, note in enumerate(notes):
        p = doc.add_paragraph()
        run_label = p.add_run(f"Slide {idx + 1}: ")
        run_label.bold = True
        p.add_run(note.strip() if note.strip() else "(Không có lời thoại)")
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


async def _edge_tts_attempt(text: str, voice: str, rate: str, output_path: str):
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=rate,
        max_retries=3,
        retry_delay=1.5,
    )
    await communicate.save(output_path)


def _save_gtts_with_retry(text: str, slow: bool, output_path: str, retries: int = 2):
    last_err = None
    for attempt in range(retries + 1):
        try:
            tts = gTTS(text=text, lang="vi", slow=slow)
            tts.save(output_path)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return
            last_err = RuntimeError("File âm thanh Google TTS tạo ra bị rỗng.")
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Google TTS thất bại: {last_err}")


def _normalize_tts_text(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    normalized_lines = []
    for ln in lines:
        ln = re.sub(r"^[\-\*•#]+\s*", "", ln)
        ln = ln.replace("**", "").replace("__", "").replace("`", "")
        ln = re.sub(r"\s+", " ", ln).strip()
        if not ln:
            continue
        if ln[-1] not in ".!?:;…":
            ln += "."
        normalized_lines.append(ln)
    return " ".join(normalized_lines).strip()


def _get_secret_or_env(key_name: str) -> str:
    try:
        val = st.secrets.get(key_name, "")
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.environ.get(key_name, "").strip()


REGION_LABELS = {
    "bac": "Miền Bắc",
    "trung": "Miền Trung",
    "nam": "Miền Nam",
}


def _generate_gemini_tts_wav(
    text: str,
    gender: str,
    region: str,
    rate: str,
    api_keys: list[str],
) -> tuple[bytes, str]:
    if not api_keys:
        raise RuntimeError("Chưa có Khóa API Gemini để tạo giọng đọc Gemini AI.")

    region_prompt_map = {
        "bac": "giọng tiếng Việt miền Bắc (Hà Nội) chuẩn mực, tự nhiên, rõ ràng",
        "trung": "giọng tiếng Việt miền Trung (Huế) truyền cảm, tự nhiên, rõ ràng",
        "nam": "giọng tiếng Việt miền Nam (Sài Gòn) ấm áp, tự nhiên, rõ ràng",
    }
    rate_prompt_map = {
        "-20%": "tốc độ chậm rãi, rõ từng chữ",
        "-10%": "tốc độ hơi chậm, dễ nghe",
        "+0%": "tốc độ vừa phải, tự nhiên",
        "+10%": "tốc độ hơi nhanh, mạch lạc",
        "+20%": "tốc độ nhanh, dứt khoát",
    }
    voice_name = "Puck" if gender == "male" else "Kore"
    styled_prompt = (
        f"Hãy đọc nguyên văn đoạn thuyết minh sau bằng {region_prompt_map.get(region, region_prompt_map['bac'])}, "
        f"với {rate_prompt_map.get(rate, 'tốc độ tự nhiên')}, không thêm bớt nội dung:\n{text}"
    )

    last_err = None
    for api_key in api_keys:
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model="gemini-2.5-flash-preview-tts",
                contents=styled_prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=voice_name
                            )
                        )
                    ),
                ),
            )
            pcm_bytes = response.candidates[0].content.parts[0].inline_data.data
            if pcm_bytes:
                wav_buf = io.BytesIO()
                with wave.open(wav_buf, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(pcm_bytes)
                gender_lbl = "Nam" if gender == "male" else "Nữ"
                return wav_buf.getvalue(), f"Gemini AI ({REGION_LABELS.get(region, 'Miền Bắc')} - {gender_lbl})"
        except Exception as e:
            last_err = e

    raise RuntimeError(f"Không thể tạo giọng đọc bằng Gemini AI TTS: {last_err}")


def _generate_fpt_tts_mp3(
    text: str,
    gender: str,
    region: str,
    rate: str,
    api_key: str,
) -> tuple[bytes, str]:
    if not api_key.strip():
        raise RuntimeError("Vui lòng nhập Khóa API FPT.AI ở thanh cấu hình bên trái.")

    voice_map = {
        ("bac", "female"): ("banmai", "Ban Mai"),
        ("bac", "male"): ("leminh", "Lê Minh"),
        ("trung", "female"): ("myan", "Mỹ An"),
        ("trung", "male"): ("giahuy", "Gia Huy"),
        ("nam", "female"): ("lannhi", "Lan Nhi"),
        ("nam", "male"): ("minhquang", "Minh Quang"),
    }
    speed_map = {"-20%": "-2", "-10%": "-1", "+0%": "0", "+10%": "1", "+20%": "2"}
    voice_code, voice_name = voice_map.get((region, gender), ("banmai", "Ban Mai"))

    req = urllib.request.Request(
        "https://api.fpt.ai/hmi/tts/v5",
        data=text.encode("utf-8"),
        headers={
            "api-key": api_key.strip(),
            "voice": voice_code,
            "speed": speed_map.get(rate, "0"),
            "format": "mp3",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Lỗi FPT.AI TTS ({e.code}): {e.read().decode('utf-8', errors='ignore')}")
    except Exception as e:
        raise RuntimeError(f"Không thể kết nối FPT.AI TTS: {e}")

    async_url = payload.get("async")
    if not async_url:
        raise RuntimeError(f"FPT.AI TTS không trả về tệp âm thanh: {payload.get('message', payload)}")

    # FPT.AI tạo tệp bất đồng bộ, đợi tối đa ~15 giây để tải tệp MP3
    for _ in range(15):
        time.sleep(1.0)
        try:
            with urllib.request.urlopen(async_url, timeout=15) as audio_resp:
                data = audio_resp.read()
                if data and len(data) > 256:
                    return data, f"FPT.AI ({voice_name} - {REGION_LABELS.get(region, '')})"
        except Exception:
            continue

    raise RuntimeError("FPT.AI TTS xử lý quá thời gian chờ. Vui lòng thử lại.")


def _generate_viettel_tts_mp3(
    text: str,
    gender: str,
    region: str,
    rate: str,
    token: str,
) -> tuple[bytes, str]:
    if not token.strip():
        raise RuntimeError("Vui lòng nhập Token Viettel AI ở thanh cấu hình bên trái.")

    voice_map = {
        ("bac", "female"): ("hn-quynhanh", "Quỳnh Anh"),
        ("bac", "male"): ("hn-tienquan", "Tiến Quân"),
        ("trung", "female"): ("hue-maingoc", "Mai Ngọc"),
        ("trung", "male"): ("hue-baoquoc", "Bảo Quốc"),
        ("nam", "female"): ("hcm-diemmy", "Diễm My"),
        ("nam", "male"): ("hcm-minhquan", "Minh Quân"),
    }
    speed_map = {"-20%": 0.8, "-10%": 0.9, "+0%": 1.0, "+10%": 1.1, "+20%": 1.2}
    voice_code, voice_name = voice_map.get((region, gender), ("hn-quynhanh", "Quỳnh Anh"))

    body = json.dumps({
        "text": text,
        "voice": voice_code,
        "speed": speed_map.get(rate, 1.0),
        "tts_return_option": 3,
        "without_filter": False,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://viettelai.vn/tts/speech_synthesis",
        data=body,
        headers={
            "Content-Type": "application/json",
            "token": token.strip(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            if data and len(data) > 256:
                return data, f"Viettel AI ({voice_name} - {REGION_LABELS.get(region, '')})"
            raise RuntimeError("Viettel AI TTS trả về dữ liệu rỗng.")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Lỗi Viettel AI TTS ({e.code}): {e.read().decode('utf-8', errors='ignore')}")
    except Exception as e:
        raise RuntimeError(f"Không thể kết nối Viettel AI TTS: {e}")


def generate_audio_bytes(
    text: str,
    gender: str = "female",
    region: str = "bac",
    rate: str = "+0%",
    engine: str = "gtts",
    gemini_keys: list[str] | None = None,
    fpt_api_key: str = "",
    viettel_token: str = "",
) -> tuple[bytes, str, str]:
    clean_text = _normalize_tts_text(text)
    if not clean_text:
        return b"", "mp3", ""

    if engine == "gemini_tts":
        wav_bytes, label = _generate_gemini_tts_wav(clean_text, gender, region, rate, gemini_keys or [])
        return wav_bytes, "wav", label

    if engine == "fpt_tts":
        mp3_bytes, label = _generate_fpt_tts_mp3(clean_text, gender, region, rate, fpt_api_key)
        return mp3_bytes, "mp3", label

    if engine == "viettel_tts":
        mp3_bytes, label = _generate_viettel_tts_mp3(clean_text, gender, region, rate, viettel_token)
        return mp3_bytes, "mp3", label

    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
        tmp_path = tmp.name

    try:
        slow_flag = rate == "-20%"
        is_male = gender == "male"
        edge_voice = "vi-VN-NamMinhNeural" if is_male else "vi-VN-HoaiMyNeural"

        # Google TTS chỉ có giọng nữ; nếu người dùng chọn giọng Nam thì luôn dùng Edge-TTS NamMinhNeural để xuất đúng giọng
        if engine == "gtts" and not is_male:
            _save_gtts_with_retry(clean_text, slow_flag, tmp_path)
            with open(tmp_path, "rb") as f:
                return f.read(), "mp3", "Giọng Google (Nữ)"

        voice_label = "Giọng Microsoft (Nam Minh - Nam)" if is_male else "Giọng Microsoft (Hoài My - Nữ)"
        last_err = None
        for attempt in range(3):
            try:
                _run_async(_edge_tts_attempt(clean_text, edge_voice, rate, tmp_path))
                if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                    with open(tmp_path, "rb") as f:
                        return f.read(), "mp3", voice_label
            except Exception as e:
                last_err = e
                time.sleep(1.0 * (attempt + 1))

        if engine == "edge_auto" and not is_male:
            try:
                _save_gtts_with_retry(clean_text, slow_flag, tmp_path)
                with open(tmp_path, "rb") as f:
                    return f.read(), "mp3", "Giọng Google (Nữ - dự phòng)"
            except Exception as gtts_err:
                raise RuntimeError(
                    f"Không thể tạo âm thanh (Giọng Microsoft: {last_err}; {gtts_err})"
                )

        if is_male:
            raise RuntimeError(f"Không thể tạo giọng Nam ({voice_label}): {last_err}")
        raise RuntimeError(f"Không thể tạo âm thanh ({voice_label}): {last_err}")
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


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


def build_player_html(
    title: str,
    slides_meta: list[dict],
    quiz_data: list[dict],
    pass_percent: int,
    require_audio_finish: bool = False,
) -> str:
    slides_json = json.dumps(slides_meta, ensure_ascii=False)
    quiz_json = json.dumps(quiz_data, ensure_ascii=False)
    safe_title = title.replace("<", "&lt;").replace(">", "&gt;")
    lock_flag = "true" if require_audio_finish else "false"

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
    .quiz-container {{ background: #1e293b; padding: 26px; border-radius: 12px; max-width: 720px; width: 100%; border: 1px solid #334155; display: none; }}
    .quiz-container h2 {{ margin-bottom: 14px; font-size: 19px; color: #38bdf8; }}
    .question-text {{ font-size: 17px; font-weight: 600; line-height: 1.5; margin-bottom: 16px; color: #f8fafc; }}
    .quiz-options {{ display: flex; flex-direction: column; gap: 10px; }}
    .quiz-opt-btn {{ width: 100%; text-align: left; padding: 12px 16px; background: #0f172a; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; cursor: pointer; font-size: 15px; line-height: 1.4; transition: border-color 0.15s, background 0.15s; }}
    .quiz-opt-btn:hover:not(:disabled) {{ border-color: #38bdf8; background: #172554; }}
    .quiz-opt-btn:disabled {{ cursor: default; opacity: 1; }}
    .quiz-opt-btn.correct {{ background: #14532d; border-color: #22c55e; color: #dcfce7; }}
    .quiz-opt-btn.wrong {{ background: #7f1d1d; border-color: #ef4444; color: #fee2e2; }}
    .quiz-feedback {{ margin-top: 14px; padding: 12px 14px; border-radius: 8px; font-weight: 600; font-size: 14px; display: none; }}
    .quiz-feedback.ok {{ background: rgba(22, 163, 74, 0.2); border: 1px solid #22c55e; color: #86efac; }}
    .quiz-feedback.err {{ background: rgba(220, 38, 38, 0.2); border: 1px solid #ef4444; color: #fca5a5; }}
    .quiz-result {{ margin-top: 16px; padding: 16px; border-radius: 8px; font-weight: 600; font-size: 15px; line-height: 1.5; display: none; }}
    footer {{ background: #1e293b; padding: 10px 20px; display: flex; justify-content: space-between; align-items: center; gap: 12px; border-top: 1px solid #334155; flex-wrap: wrap; }}
    .controls {{ display: flex; gap: 10px; align-items: center; }}
    .footer-right {{ display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }}
    .brand-note {{ font-size: 12px; color: #94a3b8; }}
    button {{ background: #2563eb; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 500; }}
    button:hover:not(:disabled) {{ background: #1d4ed8; }}
    button:disabled {{ background: #475569; cursor: not-allowed; opacity: 0.7; }}
    button.secondary {{ background: #334155; }}
    button.success {{ background: #16a34a; }}
    audio {{ height: 36px; max-width: 260px; }}
  </style>
</head>
<body>
  <header>
    <h1>{safe_title}</h1>
    <div class="progress-text" id="pageIndicator">Trang 1 / 1</div>
  </header>

  <main>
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
      <button id="prevBtn" onclick="changeSlide(-1)">← Trang trước</button>
      <button id="nextBtn" onclick="changeSlide(1)">Trang sau →</button>
      <button class="secondary" id="captionBtn" onclick="toggleCaption()">Phụ đề</button>
    </div>
    <div class="footer-right">
      <audio id="audioPlayer" controls></audio>
      <span class="brand-note">Bài giảng điện tử SCORM 2004</span>
    </div>
  </footer>

  <script>
    const slides = {slides_json};
    const quizzes = {quiz_json};
    const passPercent = {pass_percent};
    const requireAudioFinish = {lock_flag};
    const hasQuiz = quizzes.length > 0;
    const totalSteps = slides.length + quizzes.length;

    let currentIndex = 0;
    let maxVisited = 0;
    let showCaption = false;
    let scormTerminated = false;
    let quizFinished = false;
    let autoAdvanceTimer = null;
    const quizAnswers = new Array(quizzes.length).fill(null);
    const completedAudioSlides = new Set();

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
      if (scormAPI && !scormTerminated) {{
        scormTerminated = true;
        scormAPI.Terminate("");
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
    const pageIndicator = document.getElementById("pageIndicator");
    const prevBtn = document.getElementById("prevBtn");
    const nextBtn = document.getElementById("nextBtn");
    const captionBox = document.getElementById("captionBox");
    const captionBtn = document.getElementById("captionBtn");
    const quizContainer = document.getElementById("quizContainer");

    audioPlayer.addEventListener("ended", () => {{
      completedAudioSlides.add(currentIndex);
      if (currentIndex < totalSteps - 1) {{
        nextBtn.disabled = false;
        nextBtn.textContent = "Trang sau →";
      }}
    }});

    function escapeHtml(str) {{
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    }}

    function renderQuizQuestion(qIdx) {{
      const q = quizzes[qIdx];
      const header = document.getElementById("quizHeader");
      const qText = document.getElementById("quizQuestionText");
      const optBox = document.getElementById("quizOptions");
      const fbBox = document.getElementById("quizFeedback");
      const resultDiv = document.getElementById("quizResult");

      header.textContent = `📝 Câu hỏi ${{qIdx + 1}} / ${{quizzes.length}}`;
      qText.textContent = q.question;
      fbBox.style.display = "none";
      fbBox.className = "quiz-feedback";
      if (!quizFinished) resultDiv.style.display = "none";

      const chosen = quizAnswers[qIdx];
      const answered = chosen !== null;

      optBox.innerHTML = q.options.map((opt, oIdx) => {{
        let cls = "quiz-opt-btn";
        if (answered) {{
          if (oIdx === q.answer) cls += " correct";
          else if (oIdx === chosen) cls += " wrong";
        }}
        const disabledAttr = answered ? "disabled" : "";
        return `<button class="${{cls}}" ${{disabledAttr}} onclick="selectQuizOption(${{qIdx}}, ${{oIdx}})"><strong>${{String.fromCharCode(65 + oIdx)}}.</strong> ${{escapeHtml(opt)}}</button>`;
      }}).join("");

      if (answered) {{
        const isCorrect = chosen === q.answer;
        fbBox.style.display = "block";
        fbBox.className = "quiz-feedback " + (isCorrect ? "ok" : "err");
        fbBox.textContent = isCorrect
          ? "✅ Chính xác!"
          : `❌ Chưa chính xác! Đáp án đúng là: ${{String.fromCharCode(65 + q.answer)}}. ${{q.options[q.answer]}}`;
      }}
    }}

    function selectQuizOption(qIdx, oIdx) {{
      if (quizAnswers[qIdx] !== null) return;
      quizAnswers[qIdx] = oIdx;
      renderQuizQuestion(qIdx);

      const fbBox = document.getElementById("quizFeedback");
      if (qIdx < quizzes.length - 1) {{
        fbBox.textContent += " Đang chuyển sang câu hỏi tiếp theo...";
        autoAdvanceTimer = setTimeout(() => {{
          renderStep(currentIndex + 1);
        }}, 1500);
      }} else {{
        fbBox.textContent += " Đang chấm điểm...";
        autoAdvanceTimer = setTimeout(() => {{
          finishAndCloseQuiz();
        }}, 1200);
      }}
    }}

    function finishAndCloseQuiz() {{
      if (quizFinished) return;
      quizFinished = true;
      let correct = 0;
      quizzes.forEach((q, idx) => {{
        if (quizAnswers[idx] === q.answer) correct++;
      }});

      const percent = Math.round((correct / quizzes.length) * 100);
      const scaled = (correct / quizzes.length).toFixed(2);
      const passed = percent >= passPercent;

      const resultDiv = document.getElementById("quizResult");
      resultDiv.style.display = "block";
      resultDiv.style.background = passed ? "#14532d" : "#7f1d1d";
      resultDiv.textContent = `Kết quả: Đúng ${{correct}}/${{quizzes.length}} câu (${{percent}}%) - ${{passed ? "ĐẠT" : "CHƯA ĐẠT (Yêu cầu " + passPercent + "%)"}}. Bài SCORM sẽ tự động đóng sau 3 giây...`;

      if (scormAPI) {{
        scormAPI.SetValue("cmi.score.raw", String(percent));
        scormAPI.SetValue("cmi.score.min", "0");
        scormAPI.SetValue("cmi.score.max", "100");
        scormAPI.SetValue("cmi.score.scaled", String(scaled));
        scormAPI.SetValue("cmi.completion_status", "completed");
        scormAPI.SetValue("cmi.success_status", passed ? "passed" : "failed");
        scormAPI.SetValue("cmi.exit", "normal");
        scormAPI.Commit("");
      }}

      prevBtn.disabled = true;
      nextBtn.disabled = true;
      setTimeout(closeScormLesson, 3000);
    }}

    function renderStep(index) {{
      if (autoAdvanceTimer) {{
        clearTimeout(autoAdvanceTimer);
        autoAdvanceTimer = null;
      }}
      currentIndex = index;
      if (currentIndex > maxVisited) maxVisited = currentIndex;

      prevBtn.disabled = currentIndex === 0 || quizFinished;
      nextBtn.textContent = "Trang sau →";

      if (hasQuiz && currentIndex >= slides.length) {{
        const qIdx = currentIndex - slides.length;
        slideImg.style.display = "none";
        captionBox.style.display = "none";
        captionBtn.style.display = "none";
        audioPlayer.pause();
        audioPlayer.style.display = "none";
        quizContainer.style.display = "block";
        renderQuizQuestion(qIdx);
        nextBtn.disabled = currentIndex >= totalSteps - 1 || quizAnswers[qIdx] === null || quizFinished;
        pageIndicator.textContent = `Câu hỏi ${{qIdx + 1}} / ${{quizzes.length}} (Trang ${{currentIndex + 1}} / ${{totalSteps}})`;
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
          if (requireAudioFinish && !completedAudioSlides.has(currentIndex)) {{
            nextBtn.disabled = true;
            nextBtn.textContent = "⏳ Nghe hết để tiếp tục";
          }} else {{
            nextBtn.disabled = currentIndex === totalSteps - 1;
          }}
        }} else {{
          audioPlayer.pause();
          audioPlayer.removeAttribute("src");
          audioPlayer.style.display = "none";
          nextBtn.disabled = currentIndex === totalSteps - 1;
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
      renderStep(0);
    }});
    window.addEventListener("beforeunload", terminateSCORM);
  </script>
</body>
</html>
"""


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
        - **Bước 2 – Tải tài liệu:** Tải tệp bài giảng `.pdf` vào ô **1** và tài liệu tham khảo (`.pdf`, `.docx`, `.txt`) vào ô **2**.
        - **Bước 3 – Biên tập lời thoại & Âm thanh:** Bấm **🤖 AI tự động viết lời thuyết minh**, chỉnh sửa trực tiếp hoặc tạo âm thanh cho từng trang.
        - **Bước 4 – Trắc nghiệm & Xuất SCORM:** Tạo câu hỏi ở thẻ trắc nghiệm (tùy chọn) và bấm **🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip)**.
        """
    )

with st.sidebar:
    lesson_title = st.text_input("Tên bài giảng", value="Bài giảng điện tử SCORM 2004")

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
        options=[
            "Sư phạm chuẩn mực, giải thích rõ ràng, khai thác sâu định nghĩa và ví dụ từ tài liệu tham khảo (khoảng 4-6 câu/slide)",
            "Ngắn gọn, súc tích, chắt lọc ý chính từ slide và tài liệu (khoảng 2-3 câu/slide)",
            "Giảng giải chuyên sâu, phân tích kỹ thuật ngữ và dẫn chứng từ tài liệu tham khảo (khoảng 6-8 câu/slide)",
        ],
    )
    add_intro_outro = st.checkbox("Tự thêm lời chào đầu bài & cảm ơn cuối bài", value=True)

    st.divider()
    st.markdown('<p class="sidebar-section-title">🔊 Giọng đọc & Đóng gói</p>', unsafe_allow_html=True)
    tts_engine = st.selectbox(
        "Bộ tạo giọng đọc AI",
        options=[
            ("Google tiếng Việt (Miễn phí, liền mạch)", "gtts"),
            ("Tự động (Ưu tiên Microsoft, lỗi chuyển Google)", "edge_auto"),
            ("Microsoft Edge (Giọng đọc tự nhiên)", "edge_only"),
            ("Gemini AI TTS (Hỗ trợ giọng Bắc / Trung / Nam)", "gemini_tts"),
            ("FPT.AI TTS (Giọng Bắc / Trung / Nam bản địa)", "fpt_tts"),
            ("Viettel AI TTS (Giọng Bắc / Trung / Nam bản địa)", "viettel_tts"),
        ],
        format_func=lambda x: x[0],
    )[1]

    v_col1, v_col2 = st.columns(2)
    with v_col1:
        voice_region = st.selectbox(
            "Vùng miền",
            options=[
                ("Miền Bắc", "bac"),
                ("Miền Trung", "trung"),
                ("Miền Nam", "nam"),
            ],
            format_func=lambda x: x[0],
        )[1]
    with v_col2:
        voice_gender = st.selectbox(
            "Giới tính",
            options=[
                ("Nữ", "female"),
                ("Nam", "male"),
            ],
            format_func=lambda x: x[0],
        )[1]

    fpt_api_key = _get_secret_or_env("FPT_TTS_API_KEY")
    viettel_token = _get_secret_or_env("VIETTEL_TTS_TOKEN")

    if tts_engine == "fpt_tts":
        user_fpt_key = st.text_input(
            "Khóa API FPT.AI" + (" (Tùy chọn)" if fpt_api_key else ""),
            type="password",
            placeholder="Nhập khóa API FPT.AI...",
        ).strip()
        if user_fpt_key:
            fpt_api_key = user_fpt_key
    elif tts_engine == "viettel_tts":
        user_viettel_token = st.text_input(
            "Token Viettel AI" + (" (Tùy chọn)" if viettel_token else ""),
            type="password",
            placeholder="Nhập Token Viettel AI...",
        ).strip()
        if user_viettel_token:
            viettel_token = user_viettel_token
    elif tts_engine in ("gtts", "edge_auto", "edge_only"):
        if voice_region in ("trung", "nam"):
            st.caption("Để có giọng Miền Trung hoặc Miền Nam chuẩn vùng miền, hãy chọn **Gemini AI TTS**, **FPT.AI TTS** hoặc **Viettel AI TTS**.")
        elif tts_engine == "gtts" and voice_gender == "male":
            st.caption("Giọng đọc Google chỉ có giọng Nữ, hệ thống sẽ tự dùng giọng Nam Minh để xuất đúng giọng Nam.")

    speech_rate = st.select_slider(
        "Tốc độ đọc",
        options=["-20%", "-10%", "+0%", "+10%", "+20%"],
        value="+0%",
    )

    current_tts_config = (tts_engine, voice_gender, voice_region, speech_rate)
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
    img_dpi = st.selectbox("Độ nét ảnh slide (DPI)", options=[120, 150, 200], index=1)
    pass_percent = st.slider("Điểm đạt trắc nghiệm (%)", min_value=50, max_value=100, value=80, step=5)
    require_audio_finish = st.checkbox("Khóa nút Trang sau cho đến khi nghe hết âm thanh", value=False)

    st.divider()
    st.caption("© 2026 Công cụ Tạo bài giảng SCORM 2004 AI Bro. Phát triển hỗ trợ giảng dạy số.")

col_up1, col_up2 = st.columns(2)
with col_up1:
    uploaded_pdf = st.file_uploader("1. Chọn tệp PDF bài giảng (Bắt buộc)", type=["pdf"])
with col_up2:
    uploaded_refs = st.file_uploader(
        "2. Tải lên tài liệu liên quan (Hỗ trợ nhiều tệp PDF, Word, TXT)",
        type=["pdf", "docx", "txt"],
        accept_multiple_files=True,
    )

# Hiển thị ngay trạng thái đọc tài liệu tham khảo để người dùng kiểm tra
ref_combined_cache = ""
if uploaded_refs:
    ref_combined_cache, ref_stats = extract_reference_details(uploaded_refs)
    readable_files = [s for s in ref_stats if s["chars"] > 0]
    empty_files = [s for s in ref_stats if s["chars"] == 0]
    if readable_files:
        summary_str = ", ".join([f"{s['name']} ({s['chars']:,} ký tự)" for s in readable_files])
        st.info(f"📚 **Đã đọc thành công tài liệu tham khảo:** {summary_str}")
    if empty_files:
        bad_names = ", ".join([s["name"] for s in empty_files])
        st.warning(f"⚠️ Không trích xuất được chữ từ tệp: **{bad_names}** (có thể là tệp PDF dạng ảnh quét chưa nhận dạng chữ nên AI không đọc được nội dung bên trong).")

if uploaded_pdf is None:
    if "pdf_name" in st.session_state:
        st.session_state.pop("pdf_name", None)
        st.session_state.pop("pdf_size", None)
        st.session_state.quizzes = []
        for k in list(st.session_state.keys()):
            if k.startswith(("q_text_", "q_ans_")) or re.match(r"^q_\d+_opt_\d+$", k):
                st.session_state.pop(k, None)

if uploaded_pdf is not None:
    pdf_bytes = uploaded_pdf.read()
    is_new_pdf = (
        "pdf_name" not in st.session_state
        or st.session_state.pdf_name != uploaded_pdf.name
        or st.session_state.get("pdf_size") != uploaded_pdf.size
    )

    if is_new_pdf or st.session_state.get("pdf_dpi") != img_dpi:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages_img = []
        pages_text = []
        for page in doc:
            pages_img.append(page.get_pixmap(dpi=img_dpi).tobytes("png"))
            pages_text.append(page.get_text("text").strip())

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
            for k in list(st.session_state.keys()):
                if k.startswith(("q_text_", "q_ans_")) or re.match(r"^q_\d+_opt_\d+$", k):
                    st.session_state.pop(k, None)

    pages_img = st.session_state.pages_img
    pages_text = st.session_state.pages_text
    if "slide_audios" not in st.session_state:
        st.session_state.slide_audios = {}

    with st.container(border=True):
        st.markdown("**✨ Tạo & Quản lý lời thuyết minh cho các trang chiếu**")
        ai_col1, ai_col2, ai_col3 = st.columns([1.85, 1.5, 0.65])

        with ai_col1:
            if st.button("🤖 AI tự động viết lời thuyết minh (Đối chiếu Trang chiếu + Tài liệu liên quan)", type="primary"):
                active_keys = build_hybrid_api_keys(user_api_key)
                if not active_keys:
                    st.error("⚠️ Vui lòng nhập **Khóa API Gemini** của bạn ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống).")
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
                            progress_callback=lambda p, msg: (ai_progress.progress(p), ai_status.text(msg)),
                        )
                        filled_count = 0
                        for i, txt in enumerate(generated_notes):
                            clean_note = str(txt).strip()
                            st.session_state[f"note_{i}"] = clean_note
                            if clean_note:
                                filled_count += 1
                        ref_note = f" (đã kết hợp {len(ref_combined_cache):,} ký tự tài liệu tham khảo)" if ref_combined_cache else ""
                        st.session_state["ai_narr_done_msg"] = f"✅ Đã soạn và điền lời thuyết minh cho {filled_count}/{len(pages_img)} trang{ref_note}!"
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
                        parsed_notes, matched_count = parse_script_file(uploaded_script, len(pages_img))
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

    tab1, tab2 = st.tabs([f"🖼️ Trang chiếu, Lời thoại & Âm thanh ({len(pages_img)} trang)", "📝 Câu hỏi trắc nghiệm cuối bài"])

    with tab1:
        batch_a1, _ = st.columns([1.8, 2.2])
        with batch_a1:
            if st.button("🔊 Tạo sẵn âm thanh AI cho tất cả các trang có lời thoại"):
                a_prog = st.progress(0)
                a_stat = st.empty()
                total_p = len(pages_img)
                created_c = 0
                failed_slides = []
                for i in range(total_p):
                    txt = st.session_state.get(f"note_{i}", "").strip()
                    if txt:
                        a_stat.text(f"Đang tạo giọng đọc trang {i + 1}/{total_p}...")
                        try:
                            aud_bytes, aud_ext, used_eng = generate_audio_bytes(
                                txt,
                                gender=voice_gender,
                                region=voice_region,
                                rate=speech_rate,
                                engine=tts_engine,
                                gemini_keys=build_hybrid_api_keys(user_api_key),
                                fpt_api_key=fpt_api_key,
                                viettel_token=viettel_token,
                            )
                            if aud_bytes:
                                st.session_state.slide_audios[i] = {
                                    "bytes": aud_bytes,
                                    "ext": aud_ext,
                                    "source": f"AI ({used_eng})",
                                }
                                created_c += 1
                        except Exception as e:
                            failed_slides.append(f"Trang {i + 1}: {e}")
                        time.sleep(0.2)
                    a_prog.progress((i + 1) / total_p)
                if failed_slides:
                    a_stat.warning(f"⚠️ Đã tạo {created_c} file âm thanh, nhưng có {len(failed_slides)} trang bị lỗi.")
                    st.error("Chi tiết lỗi tạo âm thanh:\n- " + "\n- ".join(failed_slides))
                else:
                    a_stat.success(f"✅ Đã tạo xong {created_c} file âm thanh!")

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
                        height=120,
                        key=f"note_{idx}",
                    )

                    b_col1, b_col2, b_col3 = st.columns([1.3, 1.1, 0.9])
                    with b_col1:
                        if st.button(f"🎙️ Tạo / Cập nhật âm thanh trang {idx + 1}", key=f"btn_gen_aud_{idx}"):
                            txt = st.session_state[f"note_{idx}"].strip()
                            if txt:
                                try:
                                    with st.spinner("Đang tạo file âm thanh..."):
                                        aud_bytes, aud_ext, used_engine = generate_audio_bytes(
                                            txt,
                                            gender=voice_gender,
                                            region=voice_region,
                                            rate=speech_rate,
                                            engine=tts_engine,
                                            gemini_keys=build_hybrid_api_keys(user_api_key),
                                            fpt_api_key=fpt_api_key,
                                            viettel_token=viettel_token,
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
                        st.caption(f"🎵 Tệp thoại hiện tại: **{saved_aud['source']}** *(sẽ dùng trực tiếp khi xuất gói SCORM)*")
                        st.audio(saved_aud["bytes"], format=f"audio/{saved_aud.get('ext', 'mp3')}")

    with tab2:
        if "quizzes" not in st.session_state:
            st.session_state.quizzes = []

        q_top1, q_top2, q_top3 = st.columns([1, 2, 1])
        with q_top1:
            num_ai_q = st.number_input("Số câu AI tạo", min_value=1, max_value=20, value=5)
        with q_top2:
            st.write("")
            st.write("")
            if st.button("🤖 AI tự động tạo câu hỏi trắc nghiệm từ bài giảng"):
                active_keys = build_hybrid_api_keys(user_api_key)
                if not active_keys:
                    st.error("⚠️ Vui lòng nhập **Khóa API Gemini** của bạn ở thanh cấu hình bên trái (hoặc cấu hình khóa hệ thống).")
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
                            st.success(f"✅ Đã thêm {len(ai_qs)} câu hỏi trắc nghiệm!")
                        except Exception as e:
                            st.error(f"❌ Lỗi tạo câu hỏi: {e}")
        with q_top3:
            st.write("")
            st.write("")
            if st.button("➕ Thêm câu thủ công"):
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
    if st.button("🚀 Đóng gói & Xuất tệp SCORM 2004 (.zip)", type="primary"):
        valid_quizzes = [q for q in st.session_state.quizzes if q["question"].strip()]
        progress_bar = st.progress(0)
        status_text = st.empty()

        with tempfile.TemporaryDirectory() as tmp_dir:
            assets_dir = os.path.join(tmp_dir, "assets")
            os.makedirs(assets_dir, exist_ok=True)

            slides_meta = []
            asset_files = []
            export_audio_errors = []
            export_fallback_warnings = []
            total = len(pages_img)

            for idx, img_bytes in enumerate(pages_img):
                status_text.text(f"Đang đóng gói trang {idx + 1}/{total}...")
                img_rel = f"assets/slide_{idx + 1}.png"
                with open(os.path.join(tmp_dir, img_rel), "wb") as f:
                    f.write(img_bytes)
                asset_files.append(img_rel)

                note_txt = st.session_state.get(f"note_{idx}", "").strip()
                saved_aud = st.session_state.slide_audios.get(idx)
                audio_rel = None

                if saved_aud and saved_aud.get("bytes"):
                    ext = saved_aud.get("ext", "mp3")
                    audio_rel = f"assets/audio_{idx + 1}.{ext}"
                    with open(os.path.join(tmp_dir, audio_rel), "wb") as f:
                        f.write(saved_aud["bytes"])
                    asset_files.append(audio_rel)
                elif note_txt:
                    try:
                        aud_bytes, aud_ext, used_eng = generate_audio_bytes(
                            note_txt,
                            gender=voice_gender,
                            region=voice_region,
                            rate=speech_rate,
                            engine=tts_engine,
                            gemini_keys=build_hybrid_api_keys(user_api_key),
                            fpt_api_key=fpt_api_key,
                            viettel_token=viettel_token,
                        )
                        if aud_bytes:
                            audio_rel = f"assets/audio_{idx + 1}.{aud_ext}"
                            with open(os.path.join(tmp_dir, audio_rel), "wb") as f:
                                f.write(aud_bytes)
                            asset_files.append(audio_rel)
                            if voice_gender == "male" and "Google" in used_eng:
                                export_fallback_warnings.append(f"Trang {idx + 1}: Không tạo được giọng Nam nên đã chuyển sang {used_eng}.")
                    except Exception as e:
                        export_audio_errors.append(f"Trang {idx + 1}: {e}")
                    time.sleep(0.25)

                slides_meta.append({"image": img_rel, "audio": audio_rel, "note": note_txt})
                progress_bar.progress((idx + 1) / total)

            status_text.text("Đang tạo gói SCORM 2004...")
            html_code = build_player_html(
                lesson_title,
                slides_meta,
                valid_quizzes,
                pass_percent,
                require_audio_finish=require_audio_finish,
            )
            manifest_code = build_imsmanifest(lesson_title, asset_files)

            zip_buf = io.BytesIO()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("imsmanifest.xml", manifest_code)
                zf.writestr("index.html", html_code)
                for rel in asset_files:
                    zf.write(os.path.join(tmp_dir, rel), arcname=rel)

            zip_buf.seek(0)
            if export_audio_errors:
                status_text.warning("⚠️ Đã đóng gói SCORM 2004 nhưng một số trang không tạo được âm thanh.")
                st.error("Các trang bị lỗi âm thanh khi đóng gói:\n- " + "\n- ".join(export_audio_errors))
            elif export_fallback_warnings:
                status_text.warning("⚠️ Đã đóng gói SCORM 2004, nhưng một số trang đã tự chuyển sang giọng Google (nữ).")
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
