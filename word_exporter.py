import io
import re
from docx import Document


MAX_DOCX_BYTES = 50 * 1024 * 1024  # 50 MB


def normalize_quiz_item(q: dict, num_slides: int) -> dict:
    max_slide = max(1, int(num_slides))
    raw_opts = q.get("options", [])
    opts = [
        str(raw_opts[i]).strip() if i < len(raw_opts) else f"Đáp án {chr(65 + i)}"
        for i in range(4)
    ]
    try:
        ans_idx = int(q.get("answer", 0)) % 4
    except (TypeError, ValueError):
        ans_idx = 0
    try:
        after_slide = int(q.get("insert_after_slide", max_slide))
    except (TypeError, ValueError):
        after_slide = max_slide
    after_slide = max(1, min(after_slide, max_slide))
    return {
        "question": str(q.get("question", "")).strip(),
        "options": opts,
        "answer": ans_idx,
        "explanation": str(q.get("explanation", "")).strip(),
        "included": bool(q.get("included", True)),
        "insert_after_slide": after_slide,
    }


_SCRIPT_TABLE_HEADER_RE = re.compile(
    r"^\s*(?:stt|số|slide|trang|tiêu\s*đề|nội\s*dung|lời\s*giảng|thuyết\s*minh)\s*$",
    re.IGNORECASE,
)
_SCRIPT_SLIDE_CELL_RE = re.compile(
    r"^\s*[\[\(\*\#]*\s*(?:(?:slide|trang)\s*)?(\d+)\s*[\]\)\*\#:\.\-]*\s*$",
    re.IGNORECASE,
)
_SCRIPT_LINE_HEADER_RE = re.compile(
    r"^\s*[\[\(\*\#]*\s*(?:(?:slide|trang)\s*(\d+)\s*[\]\)\*]*\s*(?:[:\-\.\)]\s*|\s*$)|(\d+)\s*[\.\):\-]\s+)(.*)$",
    re.IGNORECASE,
)


def parse_script_file(uploaded_file, num_pages: int) -> tuple[list[str], int]:
    """Đọc kịch bản lời giảng từ file .docx hoặc .txt.
    Hỗ trợ đa dạng định dạng: Slide 1:, Slide 1., [Slide 1], Trang 1:, 1., và cả bảng (Tables) 2 cột trong Word.
    """
    notes = [""] * max(0, int(num_pages))
    if num_pages <= 0:
        return notes, 0

    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    raw_bytes = uploaded_file.read() if hasattr(uploaded_file, "read") else bytes(uploaded_file)
    if not raw_bytes:
        raise ValueError("Tệp kịch bản tải lên bị rỗng.")
    if len(raw_bytes) > MAX_DOCX_BYTES:
        raise ValueError("Dung lượng tệp kịch bản vượt quá giới hạn cho phép (50 MB).")

    file_name = getattr(uploaded_file, "name", "script.docx").lower()
    loose_lines: list[str] = []

    if file_name.endswith(".txt"):
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        loose_lines = raw_text.splitlines()
    elif file_name.endswith(".docx"):
        try:
            doc = Document(io.BytesIO(raw_bytes))
        except Exception as e:
            raise ValueError(f"Không thể đọc tệp Word (.docx): {e}") from e

        # 1. Đọc bảng (Tables) trước: hỗ trợ bảng 2+ cột (Cột 1: số/tên Slide, Cột 2+: lời giảng)
        for table in doc.tables:
            for row in table.rows:
                cells_txt = [c.text.strip() for c in row.cells]
                non_empty = [t for t in cells_txt if t]
                if not non_empty:
                    continue
                if len(cells_txt) >= 2:
                    first_cell = cells_txt[0]
                    if _SCRIPT_TABLE_HEADER_RE.match(first_cell):
                        continue
                    m_cell = _SCRIPT_SLIDE_CELL_RE.match(first_cell)
                    if m_cell:
                        slide_idx = int(m_cell.group(1)) - 1
                        body_txt = "\n".join(t for t in cells_txt[1:] if t).strip()
                        if 0 <= slide_idx < num_pages and body_txt:
                            notes[slide_idx] = (
                                (notes[slide_idx] + "\n" + body_txt).strip()
                                if notes[slide_idx]
                                else body_txt
                            )
                        continue
                # Bảng 1 cột hoặc không theo dạng [Số slide | Nội dung] -> đưa vào luồng đoạn văn
                loose_lines.append(" ".join(non_empty))

        # 2. Đọc các đoạn văn (Paragraphs)
        for p in doc.paragraphs:
            txt = p.text.strip()
            if txt:
                loose_lines.append(txt)
    else:
        raise ValueError("Định dạng tệp kịch bản không được hỗ trợ. Vui lòng dùng .docx hoặc .txt.")

    # 3. Phân tách các đoạn văn theo tiêu đề Slide 1:, Slide 1., [Slide 1], Trang 1:, 1. ...
    current_slide_idx: int | None = None
    para_buffers: dict[int, list[str]] = {}

    for raw_ln in loose_lines:
        ln = raw_ln.strip()
        if not ln:
            continue
        m_hdr = _SCRIPT_LINE_HEADER_RE.match(ln)
        if m_hdr:
            num_str = m_hdr.group(1) or m_hdr.group(2)
            slide_idx = int(num_str) - 1
            remainder = (m_hdr.group(3) or "").strip()
            if 0 <= slide_idx < num_pages:
                current_slide_idx = slide_idx
                para_buffers.setdefault(slide_idx, [])
                if remainder:
                    para_buffers[slide_idx].append(remainder)
            else:
                current_slide_idx = None
        elif current_slide_idx is not None:
            para_buffers.setdefault(current_slide_idx, []).append(ln)

    for s_idx, parts in para_buffers.items():
        merged = "\n".join(parts).strip()
        if merged and not notes[s_idx]:
            notes[s_idx] = merged
        elif merged and notes[s_idx] and merged not in notes[s_idx]:
            notes[s_idx] = (notes[s_idx] + "\n" + merged).strip()

    matched_count = sum(1 for n in notes if n.strip())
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


def export_quizzes_to_docx(title: str, quizzes: list[dict], pass_percent: int = 80) -> bytes:
    """Xuất danh sách câu hỏi trắc nghiệm ra file Word (.docx) theo chuẩn tô đậm (Bold) trực tiếp phương án đúng."""
    doc = Document()
    normal_style = doc.styles["Normal"]
    if normal_style and normal_style.font:
        normal_style.font.name = "Calibri"

    doc.add_heading(f"DANH SÁCH CÂU HỎI TRẮC NGHIỆM: {title}", level=1)
    valid_quizzes = [q for q in quizzes if str(q.get("question", "")).strip()]

    meta_p = doc.add_paragraph()
    meta_run = meta_p.add_run(
        f"Tổng số câu hỏi: {len(valid_quizzes)} | Điểm đạt yêu cầu: {pass_percent}% | "
        "Ghi chú: Phương án đúng được tô đậm (Bold) trực tiếp."
    )
    meta_run.italic = True

    for idx, raw_q in enumerate(valid_quizzes):
        q = normalize_quiz_item(raw_q, 1)
        p_q = doc.add_paragraph()
        r_num = p_q.add_run(f"Câu {idx + 1}: ")
        r_num.bold = True
        p_q.add_run(q["question"])

        for o_idx, opt_txt in enumerate(q["options"]):
            letter = chr(65 + o_idx)
            p_opt = doc.add_paragraph()
            p_opt.paragraph_format.left_indent = 360000  # ~0.4 inch
            is_correct = o_idx == q["answer"]
            r_opt = p_opt.add_run(f"{letter}. {opt_txt}")
            r_opt.bold = bool(is_correct)

        if q["explanation"]:
            p_exp = doc.add_paragraph()
            r_exp_lbl = p_exp.add_run("Giải thích: ")
            r_exp_lbl.bold = True
            r_exp_lbl.italic = True
            r_exp = p_exp.add_run(q["explanation"])
            r_exp.italic = True

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def create_sample_quiz_docx() -> bytes:
    """Tạo động file Word mẫu (.docx) tối giản gồm 3 câu hỏi ví dụ với phương án đúng được tô đậm sẵn."""
    sample_quizzes = [
        {
            "question": "Chuẩn đóng gói bài giảng điện tử SCORM 2004 sử dụng tệp nào để khai báo cấu trúc khóa học?",
            "options": [
                "imsmanifest.xml",
                "package.json",
                "lesson.docx",
                "styles.css",
            ],
            "answer": 0,
            "explanation": "Tệp imsmanifest.xml ở thư mục gốc dùng để khai báo tổ chức bài học và danh sách tài nguyên cho hệ thống LMS.",
        },
        {
            "question": "Trong quy ước nhập trắc nghiệm từ Word của ứng dụng này, cách nào dùng để đánh dấu phương án đúng?",
            "options": [
                "Ghi chú bằng màu xám nhạt",
                "Tô đậm (Bold) chữ cái hoặc nội dung phương án đúng",
                "Đặt phương án đúng luôn ở vị trí cuối cùng",
                "Chèn thêm dấu chấm hỏi ở cuối phương án",
            ],
            "answer": 1,
            "explanation": "",
        },
        {
            "question": "Khi thiết kế câu hỏi tương tác xen kẽ giữa các trang chiếu, mục tiêu chính là gì?",
            "options": [
                "Làm tăng dung lượng tệp nén",
                "Thay thế hoàn toàn nội dung bài giảng",
                "Giúp người học ôn tập và củng cố kiến thức ngay trong quá trình học",
                "Ẩn toàn bộ thanh điều hướng của trình phát",
            ],
            "answer": 2,
            "explanation": "Chèn câu hỏi xen kẽ giúp tăng mức độ tương tác và kiểm tra mức độ hiểu bài theo từng phần.",
        },
    ]

    doc = Document()
    normal_style = doc.styles["Normal"]
    if normal_style and normal_style.font:
        normal_style.font.name = "Calibri"

    doc.add_heading("MẪU NHẬP CÂU HỎI TRẮC NGHIỆM (TÔ ĐẬM ĐÁP ÁN ĐÚNG)", level=1)
    guide_p = doc.add_paragraph()
    guide_run = guide_p.add_run(
        "Hướng dẫn nhanh: Mỗi câu bắt đầu bằng 'Câu 1:', 'Câu 1.' hoặc '1.'. "
        "Các phương án bắt đầu bằng A., B., C., D. (trên từng dòng riêng hoặc chung hàng). "
        "Tô đậm (Bold) phương án đúng. Dòng 'Giải thích:' bên dưới là tùy chọn."
    )
    guide_run.italic = True

    for idx, q in enumerate(sample_quizzes):
        p_q = doc.add_paragraph()
        r_num = p_q.add_run(f"Câu {idx + 1}: ")
        r_num.bold = True
        p_q.add_run(q["question"])

        for o_idx, opt_txt in enumerate(q["options"]):
            letter = chr(65 + o_idx)
            p_opt = doc.add_paragraph()
            p_opt.paragraph_format.left_indent = 360000
            r_opt = p_opt.add_run(f"{letter}. {opt_txt}")
            r_opt.bold = o_idx == q["answer"]

        if q["explanation"]:
            p_exp = doc.add_paragraph()
            r_exp_lbl = p_exp.add_run("Giải thích: ")
            r_exp_lbl.bold = True
            r_exp_lbl.italic = True
            r_exp = p_exp.add_run(q["explanation"])
            r_exp.italic = True

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _extract_paragraph_char_flags(paragraph) -> tuple[str, list[tuple[bool, bool, bool]]]:
    """Trích xuất chuỗi văn bản và cờ định dạng (bold, underline, colored) cho từng ký tự từ các run của đoạn văn."""
    text_parts: list[str] = []
    char_flags: list[tuple[bool, bool, bool]] = []

    for run in paragraph.runs:
        r_text = run.text or ""
        if not r_text:
            continue
        is_bold = bool(run.bold)
        is_underline = bool(run.underline)
        has_color = False
        try:
            rgb = run.font.color.rgb if run.font and run.font.color else None
            if rgb is not None and str(rgb).upper() not in ("000000", "AUTO"):
                has_color = True
            if run.font and run.font.highlight_color is not None:
                has_color = True
        except Exception:
            pass
        text_parts.append(r_text)
        char_flags.extend([(is_bold, is_underline, has_color)] * len(r_text))

    full_text = "".join(text_parts)
    if not full_text and paragraph.text:
        full_text = paragraph.text
        char_flags = [(False, False, False)] * len(full_text)
    return full_text, char_flags


def _slice_has_flag(text: str, char_flags: list[tuple[bool, bool, bool]], start: int, end: int) -> tuple[bool, bool, bool]:
    has_bold = False
    has_underline = False
    has_color = False
    limit = min(end, len(text), len(char_flags))
    for i in range(max(0, start), limit):
        if text[i].isspace():
            continue
        b, u, c = char_flags[i]
        if b:
            has_bold = True
        if u:
            has_underline = True
        if c:
            has_color = True
    return has_bold, has_underline, has_color


_QUESTION_RE = re.compile(
    r"^\s*(?:(?:Câu|Bài)\s*\d+\s*[:\.\)]\s*|\d+\s*[\.\)]\s*)(.+)$",
    re.IGNORECASE,
)
_EXPLANATION_RE = re.compile(
    r"^\s*(?:Giải\s*thích|Hướng\s*dẫn)\s*[:\.\-]?\s*(.*)$",
    re.IGNORECASE,
)
_ANSWER_LINE_RE = re.compile(
    r"^\s*(?:Đáp\s*án(?:\s*đúng)?|Answer)\s*[:\.\-]?\s*([A-Da-d])(?:\b|[\.\)])",
    re.IGNORECASE,
)
_OPTION_INLINE_RE = re.compile(r"(?:^|(?<=\s))([A-Da-d])\s*[\.\)]\s*")


def _extract_options_from_paragraph(
    text: str, char_flags: list[tuple[bool, bool, bool]]
) -> list[tuple[int, str, bool, bool, bool]]:
    """Tách 1 hoặc nhiều phương án A/B/C/D trong cùng 1 đoạn văn kèm cờ định dạng (bold, underline, color)."""
    stripped = text.lstrip()
    if not stripped or not re.match(r"^[A-Da-d]\s*[\.\)]\s*", stripped):
        return []

    raw_matches = list(_OPTION_INLINE_RE.finditer(text))
    if not raw_matches:
        return []

    letter_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3}
    valid_matches = []
    seen_indices = set()
    last_idx = -1
    for m in raw_matches:
        idx = letter_to_idx[m.group(1).upper()]
        if not valid_matches:
            valid_matches.append((m, idx))
            seen_indices.add(idx)
            last_idx = idx
        elif idx > last_idx and idx not in seen_indices:
            valid_matches.append((m, idx))
            seen_indices.add(idx)
            last_idx = idx

    extracted = []
    for pos, (m, opt_idx) in enumerate(valid_matches):
        seg_start = m.start(1)
        content_start = m.end()
        seg_end = valid_matches[pos + 1][0].start() if pos + 1 < len(valid_matches) else len(text)
        opt_text = text[content_start:seg_end].strip()
        is_bold, is_underline, has_color = _slice_has_flag(text, char_flags, seg_start, seg_end)
        extracted.append((opt_idx, opt_text, is_bold, is_underline, has_color))
    return extracted


def import_quizzes_from_docx(uploaded_file, num_slides: int = 1) -> tuple[list[dict], list[str]]:
    """Đọc danh sách câu hỏi trắc nghiệm từ file Word (.docx) theo chuẩn tô đậm phương án đúng."""
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    raw_bytes = uploaded_file.read() if hasattr(uploaded_file, "read") else bytes(uploaded_file)
    if not raw_bytes:
        raise ValueError("Tệp Word (.docx) tải lên bị rỗng.")
    if len(raw_bytes) > MAX_DOCX_BYTES:
        raise ValueError("Dung lượng tệp Word (.docx) vượt quá giới hạn cho phép (50 MB).")

    try:
        doc = Document(io.BytesIO(raw_bytes))
    except Exception as e:
        raise ValueError(f"Không thể đọc tệp Word (.docx): {e}") from e

    all_paragraphs = list(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                all_paragraphs.extend(cell.paragraphs)

    raw_items: list[dict] = []
    current: dict | None = None

    def _finalize_current():
        nonlocal current
        if current is not None:
            raw_items.append(current)
            current = None

    for para in all_paragraphs:
        text, char_flags = _extract_paragraph_char_flags(para)
        clean = text.strip()
        if not clean:
            continue

        # 1. Kiểm tra dòng Giải thích / Hướng dẫn
        exp_m = _EXPLANATION_RE.match(clean)
        if exp_m and current is not None:
            exp_txt = exp_m.group(1).strip()
            if current["explanation"]:
                current["explanation"] += " " + exp_txt
            else:
                current["explanation"] = exp_txt
            current["in_explanation"] = True
            continue

        # 2. Kiểm tra dòng Đáp án dự phòng (Đáp án: B)
        ans_m = _ANSWER_LINE_RE.match(clean)
        if ans_m and current is not None:
            current["fallback_answer_letter"] = ans_m.group(1).upper()
            continue

        # 3. Kiểm tra phương án A/B/C/D (1 hoặc nhiều phương án trên cùng dòng)
        opts_found = _extract_options_from_paragraph(text, char_flags)
        if opts_found and current is not None:
            current["in_explanation"] = False
            for opt_idx, opt_txt, is_bold, is_underline, has_color in opts_found:
                current["options"][opt_idx] = opt_txt
                current["bold_flags"][opt_idx] = current["bold_flags"][opt_idx] or is_bold
                current["underline_flags"][opt_idx] = current["underline_flags"][opt_idx] or is_underline
                current["color_flags"][opt_idx] = current["color_flags"][opt_idx] or has_color
            continue

        # 4. Kiểm tra tiêu đề câu hỏi mới
        q_m = _QUESTION_RE.match(clean)
        if q_m:
            _finalize_current()
            current = {
                "question": q_m.group(1).strip(),
                "options": ["", "", "", ""],
                "bold_flags": [False, False, False, False],
                "underline_flags": [False, False, False, False],
                "color_flags": [False, False, False, False],
                "fallback_answer_letter": None,
                "explanation": "",
                "in_explanation": False,
            }
            continue

        # 5. Dòng nối tiếp của câu hỏi hoặc giải thích
        if current is not None:
            if current["in_explanation"]:
                current["explanation"] = (current["explanation"] + " " + clean).strip()
            elif not any(current["options"]):
                current["question"] = (current["question"] + "\n" + clean).strip()

    _finalize_current()

    letter_map = {"A": 0, "B": 1, "C": 2, "D": 3}
    quizzes: list[dict] = []
    warnings: list[str] = []

    for idx, item in enumerate(raw_items):
        if not item["question"].strip():
            continue
        filled_opts = sum(1 for o in item["options"] if o.strip())
        if filled_opts < 2:
            warnings.append(f"Câu {idx + 1}: Bỏ qua vì không đủ phương án lựa chọn A/B/C/D.")
            continue

        # Xác định đáp án đúng: ưu tiên Bold trên A/B/C/D -> dòng Đáp án -> gạch chân -> tô màu
        bold_indices = [i for i, flag in enumerate(item["bold_flags"]) if flag]
        if len(bold_indices) >= 1:
            ans_idx = bold_indices[0]
            if len(bold_indices) > 1:
                warnings.append(
                    f"Câu {len(quizzes) + 1}: Có nhiều hơn 1 phương án được tô đậm, hệ thống tạm chọn {chr(65 + ans_idx)}."
                )
        elif item["fallback_answer_letter"] in letter_map:
            ans_idx = letter_map[item["fallback_answer_letter"]]
        else:
            alt_indices = [
                i
                for i in range(4)
                if item["underline_flags"][i] or item["color_flags"][i]
            ]
            if alt_indices:
                ans_idx = alt_indices[0]
            else:
                ans_idx = 0
                warnings.append(
                    f"Câu {len(quizzes) + 1}: Chưa phát hiện phương án tô đậm/đánh dấu đáp án, tạm đặt mặc định là A."
                )

        opts_final = [
            item["options"][i].strip() if item["options"][i].strip() else f"Đáp án {chr(65 + i)}"
            for i in range(4)
        ]
        quizzes.append(
            normalize_quiz_item(
                {
                    "question": item["question"],
                    "options": opts_final,
                    "answer": ans_idx,
                    "explanation": item["explanation"],
                    "included": True,
                    "insert_after_slide": max(1, int(num_slides)),
                },
                num_slides,
            )
        )

    if not quizzes:
        raise ValueError(
            "Không tìm thấy câu hỏi trắc nghiệm hợp lệ trong tệp Word. "
            "Vui lòng kiểm tra định dạng (Câu 1: ..., A. ..., B. ..., C. ..., D. ...) hoặc tải File Word mẫu để tham khảo."
        )

    return quizzes, warnings
