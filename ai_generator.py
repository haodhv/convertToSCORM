import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave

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

_EN_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "can", "will", "into", "more", "than",
    "such", "when", "where", "how", "what", "which", "their", "these", "those",
    "also", "used", "using", "each", "other", "some", "only", "most", "about",
    "between", "through", "during", "before", "after", "above", "below", "page",
    "figure", "table", "chapter", "section", "slide", "unit", "lesson",
}

_STOPWORDS = _VI_STOPWORDS | _EN_STOPWORDS

DETAIL_LEVEL_INSTRUCTIONS = {
    "standard": (
        "MỨC ĐỘ TIÊU CHUẨN (150–250 từ/slide nội dung, tương đương 45–75 giây giảng bài; "
        "riêng slide tiêu đề mở đầu hoặc slide cảm ơn kết thúc khoảng 60–100 từ): "
        "Giải thích đầy đủ, rõ ràng từng ý trên slide dựa trên định nghĩa, cơ chế và ví dụ từ tài liệu tham khảo."
    ),
    "deep": (
        "MỨC ĐỘ CHUYÊN SÂU / GIẢNG KỸ (250–400 từ/slide nội dung, tương đương 75–120 giây giảng bài; "
        "riêng slide tiêu đề mở đầu hoặc slide cảm ơn kết thúc khoảng 70–110 từ): "
        "Phân tích cặn kẽ mọi chi tiết, làm rõ bản chất, quy trình, số liệu, so sánh và ví dụ minh họa có trong tài liệu tham khảo."
    ),
    "concise": (
        "MỨC ĐỘ NGẮN GỌN (80–120 từ/slide nội dung, tương đương 25–40 giây giảng bài; "
        "riêng slide mở đầu/kết thúc khoảng 50–80 từ): "
        "Tóm tắt súc tích các ý trọng tâm từ slide và tài liệu tham khảo nhưng vẫn diễn giải trọn vẹn, tự nhiên."
    ),
}

FREE_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-pro",
]


def _detect_image_mime(img_bytes: bytes) -> str:
    if img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
        return "image/webp"
    if img_bytes[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return "image/png"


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
                    for p_idx, page in enumerate(pdf_doc):
                        p_txt = page.get_text("text").strip()
                        if p_txt:
                            parts.append(f"--- Trang {p_idx + 1} ---\n{p_txt}")
                    text = "\n\n".join(parts)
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
    return combined[:350000], file_stats


def _tokenize_and_bigrams(text: str) -> tuple[list[str], set[str]]:
    tokens = [w.lower() for w in re.findall(r"\w{2,}", text) if w.lower() not in _STOPWORDS]
    bigrams = {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}
    return tokens, bigrams


def _extract_ref_outline(ref_text: str, max_chars: int = 2500) -> str:
    """Rút trích tóm tắt cấu trúc chung (tiêu đề chương/mục) của tài liệu tham khảo dài."""
    if not ref_text.strip():
        return ""
    heading_re = re.compile(
        r"^(?:===|---|chương\s+\d+|chapter\s+\d+|phần\s+\d+|part\s+\d+|section\s+\d+|mục\s+\d+|\d+(?:\.\d+){0,2}\s+[A-ZÀ-Ỹ])",
        re.IGNORECASE,
    )
    outline_lines = []
    total_len = 0
    for raw_ln in ref_text.splitlines():
        ln = raw_ln.strip()
        if not ln or len(ln) > 140:
            continue
        if heading_re.match(ln):
            if total_len + len(ln) + 1 > max_chars:
                break
            outline_lines.append(ln)
            total_len += len(ln) + 1
    return "\n".join(outline_lines)


def _build_ref_chunks(ref_text: str, chunk_size: int = 800) -> list[dict]:
    raw_lines: list[str] = []
    for raw_ln in ref_text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        while len(ln) > chunk_size:
            cut = ln.rfind(" ", 0, chunk_size)
            if cut <= chunk_size // 2:
                cut = chunk_size
            raw_lines.append(ln[:cut].strip())
            ln = ln[cut:].strip()
        if ln:
            raw_lines.append(ln)

    chunks = []
    buf = []
    buf_len = 0
    for ln in raw_lines:
        if buf and buf_len + len(ln) + 1 > chunk_size:
            txt = "\n".join(buf)
            tokens, bigrams = _tokenize_and_bigrams(txt)
            chunks.append({"text": txt, "words": set(tokens), "bigrams": bigrams})
            buf = []
            buf_len = 0
        buf.append(ln)
        buf_len += len(ln) + 1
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


GROUNDING_SYSTEM_INSTRUCTION = (
    "Bạn là giảng viên đại học Việt Nam giàu kinh nghiệm sư phạm, biên soạn lời thuyết minh E-Learning trung thực tuyệt đối. "
    "QUY TẮC TỐI THƯỢNG: "
    "1) Chỉ được phép sử dụng duy nhất thông tin có trong nội dung Slide (chữ và hình ảnh) và Tài liệu tham khảo đính kèm được cung cấp. "
    "Tuyệt đối KHÔNG tự suy diễn, KHÔNG bổ sung kiến thức bên ngoài, KHÔNG bịa số liệu/ví dụ không có trong tài liệu. "
    "2) Nếu Slide hoặc Tài liệu tham khảo viết bằng tiếng Anh (hoặc ngôn ngữ khác), bắt buộc dịch nghĩa và diễn giải TOÀN BỘ lời thuyết minh "
    "sang tiếng Việt chuẩn mực, tự nhiên như đang giảng bài trực tiếp trên lớp; có thể giữ thuật ngữ chuyên ngành tiếng Anh phổ biến "
    "(như Machine Learning, CPU, API...) kèm giải thích tiếng Việt dễ hiểu. "
    "3) Cấm chỉ đọc lại hoặc dịch khô cứng từng gạch đầu dòng trên slide — phải kết hợp tài liệu tham khảo để giảng giải cặn kẽ, mạch lạc, "
    "đủ độ dài yêu cầu và hoàn toàn không dùng ký hiệu markdown."
)


def call_gemini_with_fallback(
    api_keys: list[str],
    prompt: str | list,
    primary_model: str = "",
    temperature: float = 0.45,
    status_callback=None,
    system_instruction: str = "",
    retry_delays: tuple[int, ...] = (3, 6, 10),
) -> tuple[str, str]:
    if not api_keys:
        raise RuntimeError("Chưa có Gemini API Key nào được cấu hình.")

    runtime_state = get_model_runtime_state()
    unavailable_models = runtime_state["unavailable_models"]
    cached_preferred = runtime_state.get("preferred_model", "")
    if cached_preferred and cached_preferred not in FREE_GEMINI_MODELS:
        cached_preferred = ""
        runtime_state["preferred_model"] = ""
    preferred = primary_model.strip() or cached_preferred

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
    saw_quota_err = False
    saw_overload_err = False
    saw_token_err = False

    for model_name in models_chain:
        model_not_found = False
        for api_key in api_keys:
            if api_key in invalid_keys:
                continue
            client = get_genai_client(api_key)
            max_attempts = 1 + len(retry_delays)
            for attempt in range(max_attempts):
                try:
                    cfg_kwargs = {
                        "response_mime_type": "application/json",
                        "temperature": temperature,
                    }
                    if system_instruction:
                        cfg_kwargs["system_instruction"] = system_instruction
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )
                    if response and response.text:
                        runtime_state["preferred_model"] = model_name
                        return _clean_json_text(response.text), model_name
                    last_error = RuntimeError(f"Model {model_name} trả về phản hồi rỗng.")
                    break
                except Exception as e:
                    last_error = e
                    err_str = str(e).lower()
                    if any(
                        k in err_str
                        for k in ["api_key_invalid", "invalid api key", "permission_denied", "401", "403"]
                    ):
                        invalid_keys.add(api_key)
                        break
                    if any(k in err_str for k in ["404", "not_found", "not found", "is not supported"]):
                        unavailable_models.add(model_name)
                        model_not_found = True
                        break
                    if any(k in err_str for k in ["token", "context length", "too large", "exceeds"]):
                        saw_token_err = True
                        break
                    is_503 = any(
                        k in err_str
                        for k in ["503", "unavailable", "high demand", "overloaded", "temporarily unavailable"]
                    )
                    is_429 = any(
                        k in err_str
                        for k in ["429", "quota", "resource_exhausted", "rate limit"]
                    )
                    if is_503 or is_429:
                        if is_503:
                            saw_overload_err = True
                        if is_429:
                            saw_quota_err = True
                        if attempt < len(retry_delays):
                            delay = retry_delays[attempt]
                            if status_callback:
                                code_lbl = "503 quá tải" if is_503 else "429 giới hạn tốc độ"
                                status_callback(
                                    f"⏳ {model_name} gặp lỗi {code_lbl}, tự động thử lại sau {delay}s "
                                    f"(lần {attempt + 1}/{len(retry_delays)})..."
                                )
                            time.sleep(delay)
                            continue
                        break
                    break
            if model_not_found:
                break
        if model_not_found:
            continue

    safe_detail = _sanitize_error_msg(last_error, api_keys)
    if len(invalid_keys) == len(api_keys):
        raise RuntimeError(f"Khóa API Gemini không hợp lệ hoặc không có quyền truy cập ({safe_detail}).")
    if saw_token_err:
        raise RuntimeError(f"Nội dung gửi lên vượt quá giới hạn token của model Gemini ({safe_detail}).")
    if saw_overload_err:
        raise RuntimeError(
            f"Máy chủ Gemini đang quá tải tạm thời (503 UNAVAILABLE) sau khi đã thử lại và chuyển model dự phòng ({safe_detail})."
        )
    if saw_quota_err:
        raise RuntimeError(f"Đã hết hạn mức (quota/429) gọi Gemini API, vui lòng thử lại sau hoặc nhập khóa cá nhân ({safe_detail}).")
    raise RuntimeError(f"Không thể nhận phản hồi từ Gemini AI: {safe_detail}")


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
    slide_images: list[bytes] | None = None,
    detail_level: str = "standard",
    existing_notes: list[str] | None = None,
    only_missing: bool = False,
    batch_callback=None,
) -> tuple[list[str], set[str]]:
    if not slide_texts:
        return [], set()

    has_any_slide_text = any(t.strip() for t in slide_texts)
    has_any_slide_images = bool(slide_images and any(b for b in slide_images))
    if not has_any_slide_text and not ref_text.strip() and not has_any_slide_images:
        raise RuntimeError(
            "Các trang Slide không có nội dung chữ, không có ảnh slide và bạn chưa tải lên Tài liệu tham khảo. "
            "Vui lòng tải thêm tài liệu tham khảo (PDF/Word/TXT) hoặc nhập lời giảng từ file Word."
        )

    total_slides = len(slide_texts)
    results = [
        str(existing_notes[i]).strip() if (existing_notes and i < len(existing_notes)) else ""
        for i in range(total_slides)
    ]

    if only_missing and existing_notes is not None:
        target_indices = [i for i in range(total_slides) if not results[i]]
    else:
        results = [""] * total_slides
        target_indices = list(range(total_slides))

    if not target_indices:
        if progress_callback:
            progress_callback(1.0, "✅ Tất cả các trang đã có lời thuyết minh!")
        return results, set()

    detail_key = detail_level if detail_level in DETAIL_LEVEL_INSTRUCTIONS else "standard"
    detail_rule = DETAIL_LEVEL_INSTRUCTIONS[detail_key]

    cache = get_shared_ai_cache()
    img_sig = (
        [hashlib.sha1(b[:2048]).hexdigest()[:10] if b else "" for b in slide_images]
        if slide_images
        else []
    )
    use_full_cache = len(target_indices) == total_slides
    cache_key = "narr_" + _make_content_hash(
        slide_texts, ref_text, style_instruction, add_intro_outro, img_sig, detail_key
    )
    if use_full_cache:
        cached = cache.get(cache_key)
        if cached:
            if batch_callback:
                batch_callback({i: cached["results"][i] for i in range(total_slides)}, "cache")
            if progress_callback:
                progress_callback(1.0, "✅ Hoàn tất tạo lời thuyết minh AI!")
            return list(cached["results"]), set(cached["used_models"])

    used_models = set()
    batch_size = 8
    clean_ref = ref_text.strip()
    is_short_ref = bool(clean_ref) and len(clean_ref) <= 30000
    ref_chunks = _build_ref_chunks(clean_ref, chunk_size=800) if (clean_ref and not is_short_ref) else []
    ref_outline = _extract_ref_outline(clean_ref) if (clean_ref and not is_short_ref) else ""

    total_targets = len(target_indices)
    for b_start in range(0, total_targets, batch_size):
        batch_indices = target_indices[b_start : b_start + batch_size]
        first_page_num = batch_indices[0] + 1
        last_page_num = batch_indices[-1] + 1
        if progress_callback:
            progress_callback(
                b_start / total_targets,
                f"🤖 AI đang đối chiếu tài liệu & soạn lời giảng trang {first_page_num} đến {last_page_num}/{total_slides}...",
            )

        slides_payload = []
        for idx in batch_indices:
            raw_s = slide_texts[idx].strip()
            matched_ref = _search_ref_for_slide(raw_s, ref_chunks, max_chars=5000) if ref_chunks else ""
            slide_entry = {
                "slide_number": idx + 1,
                "slide_content": raw_s if raw_s else "(Slide chủ yếu là hình ảnh/sơ đồ/bảng biểu — xem ảnh đính kèm nếu có)",
            }
            if matched_ref:
                slide_entry["matched_reference"] = matched_ref
            slides_payload.append(slide_entry)

        if is_short_ref:
            relevant_ref = clean_ref
        elif clean_ref:
            has_per_slide_ref = any("matched_reference" in item for item in slides_payload)
            ref_budget = 18000 if has_per_slide_ref else 28000
            relevant_ref = select_relevant_ref_for_batch(
                clean_ref, slides_payload, ref_chunks=ref_chunks, max_chars=ref_budget
            )
        else:
            relevant_ref = ""

        if relevant_ref.strip():
            outline_section = (
                f"CẤU TRÚC CHUNG CỦA TÀI LIỆU THAM KHẢO:\n{ref_outline}\n\n"
                if ref_outline
                else ""
            )
            ref_block = f"""{outline_section}NGUỒN TÀI LIỆU THAM KHẢO ĐÍNH KÈM (CƠ SỞ DUY NHẤT BẮT BUỘC — HỖ TRỢ TIẾNG VIỆT & TIẾNG ANH):
{relevant_ref}"""
        else:
            ref_block = (
                "Không có tài liệu tham khảo đính kèm. CHỈ ĐƯỢC PHÉP sử dụng duy nhất nội dung chữ và hình ảnh có trên từng Slide "
                "dưới đây để diễn đạt, chuyển ngữ (nếu là tiếng Anh) và giảng giải tự nhiên bằng tiếng Việt. Tuyệt đối KHÔNG tự bịa kiến thức ngoài."
            )

        intro_outro_rule = ""
        if add_intro_outro:
            if 0 in batch_indices:
                intro_outro_rule += "- Riêng Slide 1: mở đầu bằng lời chào thân thiện tới người học và giới thiệu tên bài học (khoảng 60–100 từ) theo đúng nội dung Slide 1.\n"
            if (total_slides - 1) in batch_indices:
                intro_outro_rule += f"- Riêng Slide {total_slides}: tóm tắt thông điệp cốt lõi có trên bài giảng và gửi lời cảm ơn người học (khoảng 60–100 từ).\n"

        prompt = f"""Bạn là giảng viên đại học Việt Nam đang biên soạn lời thuyết minh (kịch bản đọc audio TTS) cho bài giảng điện tử E-Learning gồm {total_slides} slide.

{ref_block}

YÊU CẦU ĐỘ DÀI & MỨC ĐỘ CHI TIẾT:
{detail_rule}

YÊU CẦU PHONG CÁCH GIẢNG:
{style_instruction}

QUY TRÌNH 4 BƯỚC BẮT BUỘC CHO MỖI SLIDE:
1. ĐỐI CHIẾU KIẾN THỨC ĐA NGÔN NGỮ: Đọc kỹ mọi tiêu đề, gạch đầu dòng, bảng biểu, hình ảnh trên "slide_content" (kể cả khi viết bằng tiếng Anh), sau đó tra cứu toàn bộ định nghĩa, giải thích chuyên sâu, nguyên lý, số liệu hoặc ví dụ minh họa tương ứng trong "matched_reference" và NGUỒN TÀI LIỆU THAM KHẢO ĐÍNH KÈM.
2. CHUYỂN NGỮ & VIỆT HÓA TỰ NHIÊN (ANH -> VIỆT): Nếu Slide hoặc Tài liệu tham khảo viết bằng tiếng Anh (hoặc song ngữ), hãy dịch nghĩa và diễn giải TOÀN BỘ lời thuyết minh sang tiếng Việt chuẩn xác, tự nhiên như giảng viên đại học Việt Nam đang giảng bài. Với thuật ngữ chuyên ngành hoặc từ viết tắt tiếng Anh phổ biến (ví dụ: Machine Learning, CPU, API...), giữ thuật ngữ gốc kèm giải thích tiếng Việt dễ hiểu để giọng đọc TTS phát âm tự nhiên và sinh viên dễ nắm bắt.
3. MỞ RỘNG & DIỄN GIẢI CHI TIẾT (CẤM ĐỌC LẠI NGUYÊN VĂN SLIDE): Không chỉ đọc lại hoặc dịch từng chữ các gạch đầu dòng ngắn gọn trên slide. Phải dùng thông tin từ Tài liệu tham khảo để giải thích cặn kẽ từng ý, có câu dẫn chuyển ý tự nhiên giữa các mục.
4. GROUNDING NGHIÊM NGẶT & ĐỊNH DẠNG TTS:
   - Tuyệt đối KHÔNG tự suy diễn hay bổ sung kiến thức ngoài Slide và Tài liệu tham khảo được cung cấp.
   - Viết thành các đoạn văn nói sư phạm truyền cảm, có dấu chấm, dấu phẩy ngắt nghỉ rõ ràng; tuyệt đối KHÔNG dùng ký hiệu markdown (*, **, #, -, •).
{intro_outro_rule}   - Trả về KẾT QUẢ DUY NHẤT là một mảng JSON hợp lệ gồm các object có 2 trường: "slide_number" (số nguyên) và "narration" (chuỗi lời thuyết minh tiếng Việt).

DANH SÁCH CÁC SLIDE CẦN BIÊN SOẠN:
{json.dumps(slides_payload, ensure_ascii=False)}
"""

        # Đính kèm ảnh Multimodal cho các slide ít chữ / sơ đồ / ảnh quét (tối đa 6 ảnh/batch)
        request_contents: str | list = prompt
        if slide_images and hasattr(types, "Part") and hasattr(types.Part, "from_bytes"):
            multimodal_parts: list = [prompt]
            attached_img_count = 0
            for idx in batch_indices:
                if attached_img_count >= 6:
                    break
                raw_s = slide_texts[idx].strip()
                if len(raw_s) < 80 and idx < len(slide_images) and slide_images[idx]:
                    img_b = slide_images[idx]
                    multimodal_parts.append(
                        f"Hình ảnh trực quan của Slide {idx + 1} (hãy đọc nội dung chữ/sơ đồ/biểu đồ trong ảnh này):"
                    )
                    multimodal_parts.append(
                        types.Part.from_bytes(data=img_b, mime_type=_detect_image_mime(img_b))
                    )
                    attached_img_count += 1
            if attached_img_count > 0:
                request_contents = multimodal_parts

        raw_json, actual_model = call_gemini_with_fallback(
            api_keys=api_keys,
            prompt=request_contents,
            temperature=0.15,
            status_callback=lambda msg, p=b_start / total_targets: progress_callback(p, msg) if progress_callback else None,
            system_instruction=GROUNDING_SYSTEM_INSTRUCTION,
        )
        used_models.add(actual_model)

        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"Phản hồi JSON từ Gemini AI không hợp lệ ở trang {first_page_num}-{last_page_num}: {e}"
            ) from e
        if isinstance(parsed, dict):
            list_val = next((v for v in parsed.values() if isinstance(v, list)), None)
            if list_val is not None:
                parsed = list_val
            else:
                parsed = [{"slide_number": k, "narration": v} for k, v in parsed.items()]

        batch_updates: dict[int, str] = {}
        if isinstance(parsed, list):
            for seq_idx, item in enumerate(parsed):
                if not isinstance(item, dict):
                    continue
                fallback_num = batch_indices[seq_idx] + 1 if seq_idx < len(batch_indices) else (batch_indices[-1] + 1)
                raw_num = str(item.get("slide_number", item.get("slide", fallback_num)))
                m_num = re.search(r"\d+", raw_num)
                s_num = (int(m_num.group(0)) - 1) if m_num else (fallback_num - 1)
                narr = str(item.get("narration", item.get("text", item.get("content", "")))).strip()
                if 0 <= s_num < total_slides and narr:
                    results[s_num] = narr
                    batch_updates[s_num] = narr

        if batch_updates and batch_callback:
            batch_callback(batch_updates, actual_model)

    if not any(r.strip() for r in results):
        raise RuntimeError("Gemini AI không tạo được lời thuyết minh cho trang nào. Vui lòng thử lại.")

    if all(r.strip() for r in results):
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
    "north_piper_female": {
        "is_male": False,
        "provider": "piper",
        "piper_repo": "rhasspy/piper-voices",
        "piper_model": "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx",
        "piper_config": "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx.json",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "[Miền Bắc] Nữ - Piper AI (ONNX)",
    },
    "north_gtts_female": {
        "is_male": False,
        "provider": "gtts",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "[Miền Bắc] Nữ - Google TTS",
    },
    "female_std": {
        "is_male": False,
        "provider": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "[Miền Nam] Nữ - Edge TTS (Hoài My)",
    },
    "female_bright": {
        "is_male": False,
        "provider": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "base_pitch_hz": 10,
        "gtts_lang": "vi",
        "label": "[Miền Nam] Nữ - Edge TTS (Hoài My sáng)",
    },
    "male_std": {
        "is_male": True,
        "provider": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "vi",
        "label": "[Miền Nam] Nam - Edge TTS (Nam Minh)",
    },
    "male_deep": {
        "is_male": True,
        "provider": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "base_pitch_hz": -10,
        "gtts_lang": "vi",
        "label": "[Miền Nam] Nam - Edge TTS (Nam Minh trầm)",
    },
    "en_us_jenny": {
        "is_male": False,
        "provider": "edge",
        "edge_voice": "en-US-JennyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Jenny - Tiếng Anh Mỹ, Nữ)",
    },
    "en_us_guy": {
        "is_male": True,
        "provider": "edge",
        "edge_voice": "en-US-GuyNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Guy - Tiếng Anh Mỹ, Nam)",
    },
    "en_us_aria": {
        "is_male": False,
        "provider": "edge",
        "edge_voice": "en-US-AriaNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Aria - Tiếng Anh Mỹ, Nữ)",
    },
    "en_gb_sonia": {
        "is_male": False,
        "provider": "edge",
        "edge_voice": "en-GB-SoniaNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Sonia - Tiếng Anh Anh, Nữ)",
    },
    "en_gb_ryan": {
        "is_male": True,
        "provider": "edge",
        "edge_voice": "en-GB-RyanNeural",
        "base_pitch_hz": 0,
        "gtts_lang": "en",
        "label": "Giọng Microsoft (Ryan - Tiếng Anh Anh, Nam)",
    },
}


def _rate_to_piper_length_scale(rate: str) -> float:
    """Chuyển đổi chuỗi tốc độ (-30%..+30%) sang length_scale của Piper TTS."""
    m = re.search(r"([+-]?\d+)", str(rate or "+0%"))
    pct = int(m.group(1)) if m else 0
    pct = max(-50, min(50, pct))
    speed_factor = max(0.5, 1.0 + pct / 100.0)
    return round(1.0 / speed_factor, 2)


@st.cache_resource
def _load_piper_voice(repo_id: str, model_file: str, config_file: str):
    from huggingface_hub import hf_hub_download
    from piper.voice import PiperVoice

    model_path = hf_hub_download(repo_id=repo_id, filename=model_file)
    config_path = hf_hub_download(repo_id=repo_id, filename=config_file)
    return PiperVoice.load(model_path, config_path=config_path, use_cuda=False)


def _synthesize_piper_wav_bytes(text: str, profile: dict, rate: str = "+0%") -> bytes:
    """Sinh âm thanh WAV chuẩn từ Piper TTS ONNX (hỗ trợ cả piper-tts v1.2 và v1.3+)."""
    voice = _load_piper_voice(
        profile["piper_repo"], profile["piper_model"], profile["piper_config"]
    )
    length_scale = _rate_to_piper_length_scale(rate)

    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wav_file:
        # Thử API piper-tts v1.3+ (SynthesisConfig / synthesize_wav) rồi fallback sang v1.2 (synthesize)
        try:
            from piper.config import SynthesisConfig

            syn_cfg = SynthesisConfig(length_scale=length_scale)
            if hasattr(voice, "synthesize_wav"):
                voice.synthesize_wav(text, wav_file, syn_config=syn_cfg)
            else:
                voice.synthesize(text, wav_file, length_scale=length_scale)
        except ImportError:
            if hasattr(voice, "synthesize_wav"):
                voice.synthesize_wav(text, wav_file)
            else:
                voice.synthesize(text, wav_file, length_scale=length_scale)

    wav_bytes = wav_buf.getvalue()
    if len(wav_bytes) <= 44:
        raise RuntimeError("Dữ liệu WAV từ Piper TTS bị rỗng.")
    return wav_bytes


def _maybe_compress_wav_to_mp3(wav_bytes: bytes) -> tuple[bytes, str]:
    """Nếu máy chủ có ffmpeg, nén WAV sang MP3 64kbps mono để giảm ~5 lần dung lượng gói SCORM."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return wav_bytes, "wav"
    wav_tmp = None
    mp3_tmp = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f_in:
            f_in.write(wav_bytes)
            wav_tmp = f_in.name
        mp3_tmp = wav_tmp[:-4] + ".mp3"
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", wav_tmp, "-ac", "1", "-b:a", "64k", mp3_tmp],
            capture_output=True,
            timeout=30,
        )
        if proc.returncode == 0 and os.path.exists(mp3_tmp) and os.path.getsize(mp3_tmp) > 0:
            with open(mp3_tmp, "rb") as f_out:
                return f_out.read(), "mp3"
    except Exception:
        pass
    finally:
        for p in (wav_tmp, mp3_tmp):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
    return wav_bytes, "wav"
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
        provider = profile.get("provider", "edge")

        # 1. Giọng Miền Bắc Piper AI (ONNX) — có cơ chế fallback an toàn sang gTTS nếu thiếu model/mạng
        if provider == "piper" and engine != "gtts_direct":
            try:
                wav_bytes = _synthesize_piper_wav_bytes(clean_text, profile, rate=rate)
                comp_bytes, comp_ext = _maybe_compress_wav_to_mp3(wav_bytes)
                return comp_bytes, comp_ext, voice_label
            except Exception:
                _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
                with open(tmp_path, "rb") as f:
                    return f.read(), "mp3", "[Miền Bắc] Nữ - Google TTS (dự phòng Piper)"

        # 2. Giọng Miền Bắc Google TTS trực tiếp hoặc nguồn gtts_direct
        if provider == "gtts" or engine == "gtts_direct":
            _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
            gtts_lbl = (
                "[Miền Bắc] Nữ - Google TTS"
                if gtts_lang == "vi"
                else "Google Translate TTS (Tiếng Anh)"
            )
            with open(tmp_path, "rb") as f:
                return f.read(), "mp3", gtts_lbl

        # 3. Giữ nguyên hành vi mặc định cho engine='gtts' + female_std (khi không chỉnh cao độ)
        if engine == "gtts" and voice_profile == "female_std" and int(pitch_offset) == 0:
            _save_gtts_with_retry(clean_text, slow_flag, tmp_path, lang=gtts_lang)
            with open(tmp_path, "rb") as f:
                return f.read(), "mp3", "[Miền Bắc] Nữ - Google TTS"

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

    profile = VOICE_PROFILES.get(voice_profile, VOICE_PROFILES["female_std"])
    # Piper ONNX chạy trên CPU: giới hạn 1 luồng để tránh tranh chấp CPU và phình RAM
    effective_workers = 1 if profile.get("provider") == "piper" else min(max_workers, total)

    with ThreadPoolExecutor(max_workers=effective_workers) as executor:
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
