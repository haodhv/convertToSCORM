import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import re
import tempfile
import time

from docx import Document
import edge_tts
import fitz  # PyMuPDF
from google import genai
from google.genai import types
from gtts import gTTS
import streamlit as st

_VI_STOPWORDS = {
    "và", "của", "là", "các", "những", "trong", "cho", "với", "được", "một",
    "này", "khi", "để", "từ", "trên", "về", "có", "không", "như", "theo",
    "tại", "bằng", "hoặc", "nếu", "thì", "mà", "đã", "đang", "sẽ", "cũng",
    "rất", "nhiều", "hơn", "nhất", "giữa", "sau", "trước", "vào", "ra", "lại",
    "qua", "bài", "chương", "phần", "mục", "slide", "trang", "hình", "bảng",
}

FREE_GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]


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
                with fitz.open(stream=f.read(), filetype="pdf") as pdf_doc:
                    parts = []
                    for page in pdf_doc:
                        p_txt = page.get_text("text").strip()
                        if p_txt:
                            parts.append(p_txt)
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


def _tokenize_and_bigrams(text: str) -> tuple[list[str], set[str]]:
    tokens = [w.lower() for w in re.findall(r"\w{2,}", text) if w.lower() not in _VI_STOPWORDS]
    bigrams = {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}
    return tokens, bigrams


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
            tokens, bigrams = _tokenize_and_bigrams(txt)
            chunks.append({"text": txt, "words": set(tokens), "bigrams": bigrams})
            buf = []
            buf_len = 0
    if buf:
        txt = "\n".join(buf)
        tokens, bigrams = _tokenize_and_bigrams(txt)
        chunks.append({"text": txt, "words": set(tokens), "bigrams": bigrams})
    return chunks


def _search_ref_for_slide(slide_text: str, ref_chunks: list[dict], max_chars: int = 3800) -> str:
    if not ref_chunks or not slide_text.strip():
        return ""
    tokens, s_bigrams = _tokenize_and_bigrams(slide_text)
    if not tokens:
        return ""
    s_words = set(tokens)

    raw_scores = [
        len(s_words & ch["words"]) + 3.0 * len(s_bigrams & ch["bigrams"])
        for ch in ref_chunks
    ]

    ranked = []
    for idx, sc in enumerate(raw_scores):
        neighbor = (
            (raw_scores[idx - 1] if idx > 0 else 0) * 0.35
            + (raw_scores[idx + 1] if idx + 1 < len(raw_scores) else 0) * 0.35
        )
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


def select_relevant_ref_for_batch(
    ref_text: str,
    slides_payload: list[dict],
    ref_chunks: list[dict] | None = None,
    max_chars: int = 55000,
) -> str:
    if not ref_text.strip():
        return ""
    if len(ref_text) <= max_chars:
        return ref_text

    chunks = ref_chunks if ref_chunks is not None else _build_ref_chunks(ref_text)
    batch_tokens = []
    for item in slides_payload:
        t, _ = _tokenize_and_bigrams(item["slide_content"])
        batch_tokens.extend(t)
    batch_words = set(batch_tokens)
    batch_bigrams = {f"{batch_tokens[i]} {batch_tokens[i + 1]}" for i in range(len(batch_tokens) - 1)}

    scores = [
        len(batch_words & ch["words"]) + 3.0 * len(batch_bigrams & ch["bigrams"])
        for ch in chunks
    ]

    ranked = []
    for idx, ch in enumerate(chunks):
        neighbor_boost = (
            (scores[idx - 1] if idx > 0 else 0) * 0.4
            + (scores[idx + 1] if idx + 1 < len(chunks) else 0) * 0.4
        )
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


def _sanitize_error_msg(err: Exception | str, secret_keys: list[str] | None = None) -> str:
    msg = re.sub(r"AIza[0-9A-Za-z\-_]{16,}", "AIza***", str(err))
    if secret_keys:
        for k in secret_keys:
            if k and len(k) >= 6:
                msg = msg.replace(k, "***")
    return msg


def _clean_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


@st.cache_resource
def get_shared_ai_cache() -> dict:
    return {}


@st.cache_resource
def get_genai_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


@st.cache_resource
def get_model_runtime_state() -> dict:
    return {"preferred_model": "", "unavailable_models": set()}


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

    runtime_state = get_model_runtime_state()
    unavailable_models = runtime_state["unavailable_models"]
    preferred = primary_model.strip() or runtime_state.get("preferred_model", "")

    models_chain = []
    if preferred and preferred not in unavailable_models:
        models_chain.append(preferred)
    for candidate in FREE_GEMINI_MODELS:
        if candidate not in models_chain and candidate not in unavailable_models:
            models_chain.append(candidate)
    if not models_chain:
        unavailable_models.clear()
        models_chain = list(FREE_GEMINI_MODELS)

    invalid_keys = set()
    last_error = None

    for model_name in models_chain:
        model_not_found = False
        for api_key in api_keys:
            if api_key in invalid_keys:
                continue
            client = get_genai_client(api_key)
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
                    runtime_state["preferred_model"] = model_name
                    return _clean_json_text(response.text), model_name
            except Exception as e:
                last_error = e
                err_str = str(e).lower()
                if any(
                    k in err_str
                    for k in ["api_key_invalid", "invalid api key", "permission_denied", "401", "403"]
                ):
                    invalid_keys.add(api_key)
                    continue
                if any(k in err_str for k in ["404", "not_found", "not found", "is not supported"]):
                    unavailable_models.add(model_name)
                    model_not_found = True
                    break
        if model_not_found:
            continue

    raise RuntimeError(
        f"Không thể nhận phản hồi từ Gemini AI: {_sanitize_error_msg(last_error, api_keys)}"
    )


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
    if not slide_texts:
        return [], set()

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
    batch_size = 15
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

        has_per_slide_ref = any("matched_reference" in item for item in slides_payload)
        ref_budget = 12000 if has_per_slide_ref else 22000
        relevant_ref = select_relevant_ref_for_batch(
            ref_text, slides_payload, ref_chunks=ref_chunks, max_chars=ref_budget
        )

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
  "answer": 0,
  "explanation": "Giải thích ngắn gọn lý do đáp án đúng (1-2 câu)."
}}
(Trong đó "answer" là chỉ số của đáp án đúng: 0 là A, 1 là B, 2 là C, 3 là D).
"""

    raw_json, actual_model = call_gemini_with_fallback(
        api_keys=api_keys,
        prompt=prompt,
        temperature=0.3,
    )

    data = json.loads(raw_json)
    if isinstance(data, dict):
        list_val = next((v for v in data.values() if isinstance(v, list)), None)
        data = list_val if list_val is not None else []

    letter_map = {"A": 0, "B": 1, "C": 2, "D": 3}
    clean_quizzes = []
    if isinstance(data, list):
        for q in data:
            if not isinstance(q, dict):
                continue
            opts = q.get("options", [])
            if len(opts) >= 4:
                raw_ans = q.get("answer", 0)
                if isinstance(raw_ans, str) and raw_ans.strip().upper()[:1] in letter_map:
                    ans_idx = letter_map[raw_ans.strip().upper()[:1]]
                else:
                    try:
                        ans_idx = int(raw_ans) % 4
                    except (TypeError, ValueError):
                        ans_idx = 0
                clean_quizzes.append({
                    "question": str(q.get("question", "")).strip(),
                    "options": [str(opts[i]).strip() for i in range(4)],
                    "answer": ans_idx,
                    "explanation": str(q.get("explanation", "")).strip(),
                    "included": True,
                    "insert_after_slide": max(1, len(slide_texts)),
                })
    if clean_quizzes:
        _cache_set(cache, cache_key, {"quizzes": [dict(q) for q in clean_quizzes], "model": actual_model})
    return clean_quizzes, actual_model


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


async def _edge_tts_attempt(text: str, voice: str, rate: str, pitch: str, output_path: str):
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=rate,
        pitch=pitch,
        max_retries=3,
        retry_delay=1.5,
    )
    await communicate.save(output_path)


VOICE_PROFILES: dict[str, dict] = {
    "female_std": {
        "is_male": False,
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "Giọng Microsoft (Hoài My - Nữ)",
    },
    "female_bright": {
        "is_male": False,
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 10,
        "gtts_lang": "vi",
        "label": "Giọng Microsoft (Hoài My - Nữ sáng)",
    },
    "male_std": {
        "is_male": True,
        "edge_voice": "vi-VN-NamMinhNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "Giọng Microsoft (Nam Minh - Nam)",
    },
    "male_deep": {
        "is_male": True,
        "edge_voice": "vi-VN-NamMinhNeural",
        "base_pitch_hz": -10,
        "gtts_lang": "vi",
        "label": "Giọng Microsoft (Nam Minh - Nam trầm)",
    },
    "en_us_jenny": {
        "is_male": False,
        "edge_voice": "en-US-JennyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Jenny - Tiếng Anh Mỹ, Nữ)",
    },
    "en_us_guy": {
        "is_male": True,
        "edge_voice": "en-US-GuyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Guy - Tiếng Anh Mỹ, Nam)",
    },
    "en_us_aria": {
        "is_male": False,
        "edge_voice": "en-US-AriaNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Aria - Tiếng Anh Mỹ, Nữ)",
    },
    "en_gb_sonia": {
        "is_male": False,
        "edge_voice": "en-GB-SoniaNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Sonia - Tiếng Anh Anh, Nữ)",
    },
    "en_gb_ryan": {
        "is_male": True,
        "edge_voice": "en-GB-RyanNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Ryan - Tiếng Anh Anh, Nam)",
    },
}


def _format_pitch_hz(base_hz: int, offset_hz: int = 0) -> str:
    total = max(-40, min(40, int(base_hz) + int(offset_hz)))
    return f"+{total}Hz" if total >= 0 else f"{total}Hz"


def _save_gtts_with_retry(
    text: str, slow: bool, output_path: str, lang: str = "vi", retries: int = 2
):
    last_err = None
    for attempt in range(retries + 1):
        try:
            tts = gTTS(text=text, lang=lang, slow=slow)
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


def generate_audio_bytes(
    text: str,
    voice_profile: str = "female_std",
    rate: str = "+0%",
    engine: str = "gtts",
    pitch_offset: int = 0,
) -> tuple[bytes, str, str]:
    clean_text = _normalize_tts_text(text)
    if not clean_text:
        return b"", "mp3", ""

    profile = VOICE_PROFILES.get(voice_profile, VOICE_PROFILES["female_std"])
    is_male = profile["is_male"]
    edge_voice = profile["edge_voice"]
    pitch = _format_pitch_hz(profile["base_pitch_hz"], pitch_offset)
    gtts_lang = profile["gtts_lang"]
    voice_label = profile["label"]

    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
        tmp_path = tmp.name

    try:
        slow_flag = rate in ("-20%", "-30%")

        # Nguồn Google Translate TTS (gTTS) siêu nhẹ trực tiếp (hỗ trợ cả tiếng Việt & tiếng Anh)
        if engine == "gtts_direct":
            _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
            gtts_lbl = "Google Translate TTS (Tiếng Việt)" if gtts_lang == "vi" else "Google Translate TTS (Tiếng Anh)"
            with open(tmp_path, "rb") as f:
                return f.read(), "mp3", gtts_lbl

        # Giữ nguyên hành vi mặc định: Google TTS cho giọng nữ chuẩn (khi không chỉnh cao độ);
        # các giọng Nam, sắc thái tùy chỉnh hoặc tiếng Anh dùng Microsoft Edge-TTS miễn phí
        if engine == "gtts" and voice_profile == "female_std" and int(pitch_offset) == 0:
            _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
            with open(tmp_path, "rb") as f:
                return f.read(), "mp3", "Giọng Google (Nữ)"

        last_err = None
        for attempt in range(3):
            try:
                _run_async(_edge_tts_attempt(clean_text, edge_voice, rate, pitch, tmp_path))
                if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                    with open(tmp_path, "rb") as f:
                        return f.read(), "mp3", voice_label
            except Exception as e:
                last_err = e
                time.sleep(1.0 * (attempt + 1))

        if engine == "edge_auto" and not is_male:
            try:
                _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
                fallback_lbl = (
                    "Giọng Google (Tiếng Việt - dự phòng)"
                    if gtts_lang == "vi"
                    else "Giọng Google (Tiếng Anh - dự phòng)"
                )
                with open(tmp_path, "rb") as f:
                    return f.read(), "mp3", fallback_lbl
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


def generate_audio_batch(
    items: list[tuple[int, str]],
    voice_profile: str,
    rate: str,
    engine: str,
    max_workers: int = 4,
    progress_callback=None,
    pitch_offset: int = 0,
) -> tuple[dict[int, tuple[bytes, str, str]], list[str]]:
    if not items:
        return {}, []

    results = {}
    errors = []
    total = len(items)
    done_count = 0

    with ThreadPoolExecutor(max_workers=min(max_workers, total)) as executor:
        future_map = {
            executor.submit(
                generate_audio_bytes,
                txt,
                voice_profile=voice_profile,
                rate=rate,
                engine=engine,
                pitch_offset=pitch_offset,
            ): idx
            for idx, txt in items
        }
        for fut in as_completed(future_map):
            idx = future_map[fut]
            try:
                aud_bytes, aud_ext, used_eng = fut.result()
                if aud_bytes:
                    results[idx] = (aud_bytes, aud_ext, used_eng)
            except Exception as e:
                errors.append(f"Trang {idx + 1}: {e}")
            done_count += 1
            if progress_callback:
                progress_callback(done_count, total, idx)

    return results, errors
