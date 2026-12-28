import io
import re
from docx import Document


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


def export_quizzes_to_docx(title: str, quizzes: list[dict], pass_percent: int = 80) -> bytes:
    doc = Document()
    normal_style = doc.styles["Normal"]
    if normal_style and normal_style.font:
        normal_style.font.name = "Calibri"

    doc.add_heading(f"DANH SÁCH CÂU HỎI TRẮC NGHIỆM: {title}", level=1)
    valid_quizzes = [q for q in quizzes if str(q.get("question", "")).strip()]

    meta_p = doc.add_paragraph()
    meta_run = meta_p.add_run(
        f"Tổng số câu hỏi: {len(valid_quizzes)} | Điểm đạt yêu cầu: {pass_percent}%"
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
            r_opt = p_opt.add_run(
                f"{letter}. {opt_txt}" + ("  [Đáp án đúng]" if is_correct else "")
            )
            if is_correct:
                r_opt.bold = True

        ans_letter = chr(65 + q["answer"])
        p_ans = doc.add_paragraph()
        r_ans_lbl = p_ans.add_run("Đáp án đúng: ")
        r_ans_lbl.bold = True
        p_ans.add_run(f"{ans_letter}. {q['options'][q['answer']]}")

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
