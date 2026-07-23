"""
Import DOCX "kiểu Kingedu": đọc trực tiếp XML của file Word (không qua LibreOffice),
giữ công thức MathType/Equation dưới dạng MathML thật (không phải ảnh — xem
app/services/omml_to_mathml.py), tách tự động thành từng câu hỏi kèm phương án
và đáp án đúng, giống định dạng dữ liệu quan sát được ở API
`POST /admin/questions/import` của Kingedu (content/explain dạng HTML chứa
<math>, answers: [{content, isCorrect}]).
"""
from __future__ import annotations
import re
import uuid
from pathlib import Path
from typing import List, Dict, Optional

from docx import Document
from docx.oxml.ns import qn

from .omml_to_mathml import omath_to_mathml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _ns(tag: str) -> str:
    return tag.split("}")[0] + "}" if "}" in tag else ""


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _RichParagraph:
    __slots__ = ("html", "text", "is_table")

    def __init__(self, html: str, text: str, is_table: bool = False):
        self.html = html
        self.text = text
        self.is_table = is_table


def _run_to_html(r, part, upload_dir: Path) -> str:
    text_parts, plain_parts = [], []
    for c in r:
        name, ns = _local(c.tag), _ns(c.tag)
        if ns != W:
            continue
        if name == "t":
            text_parts.append(_esc(c.text or ""))
            plain_parts.append(c.text or "")
        elif name == "br":
            text_parts.append("<br>")
            plain_parts.append("\n")
        elif name == "tab":
            text_parts.append("&#9;")
            plain_parts.append("\t")

    text = "".join(text_parts)

    rpr = None
    for c in r:
        if _local(c.tag) == "rPr" and _ns(c.tag) == W:
            rpr = c
            break
    bold = rpr is not None and any(_local(c.tag) == "b" for c in rpr)
    italic = rpr is not None and any(_local(c.tag) == "i" for c in rpr)
    underline = rpr is not None and any(_local(c.tag) == "u" for c in rpr)
    if text:
        if bold:
            text = f"<strong>{text}</strong>"
        if italic:
            text = f"<em>{text}</em>"
        if underline:
            text = f"<u>{text}</u>"

    img_html = ""
    for blip in r.iter(f"{A}blip"):
        rid = blip.get(qn("r:embed"))
        if not rid:
            continue
        try:
            image_part = part.related_part(rid)
            blob = image_part.blob
            ext = (image_part.content_type.split("/")[-1] or "png").split("+")[0]
            if ext == "x-emf":
                ext = "png"  # trình duyệt không hiển thị được emf, bỏ qua an toàn hơn là vỡ ảnh
            name = f"{uuid.uuid4().hex}.{ext}"
            (upload_dir / name).write_bytes(blob)
            img_html += f'<img src="/uploads/{name}" alt="Hình trong đề">'
        except Exception:
            continue

    return img_html + text, "".join(plain_parts)


def _walk_inline(el, part, upload_dir: Path):
    """Trả về (html, text) cho 1 phần tử con trực tiếp của <w:p>."""
    name, ns = _local(el.tag), _ns(el.tag)

    if ns == W and name == "r":
        return _run_to_html(el, part, upload_dir)

    if ns == W and name in ("hyperlink", "smartTag", "ins", "fldSimple"):
        htmls, texts = [], []
        for c in el:
            h, t = _walk_inline(c, part, upload_dir)
            htmls.append(h)
            texts.append(t)
        return "".join(htmls), "".join(texts)

    if ns == M and name == "oMath":
        return omath_to_mathml(el), " "

    if ns == M and name == "oMathPara":
        htmls = []
        for c in el:
            if _local(c.tag) == "oMath":
                htmls.append(omath_to_mathml(c))
        return "".join(htmls), " "

    return "", ""


def _paragraph_to_rich(p_el, part, upload_dir: Path) -> _RichParagraph:
    htmls, texts = [], []
    for c in p_el:
        if _local(c.tag) == "pPr":
            continue
        h, t = _walk_inline(c, part, upload_dir)
        htmls.append(h)
        texts.append(t)
    html = "".join(htmls).strip()
    text = "".join(texts).strip()
    return _RichParagraph(f"<p>{html}</p>" if html else "<p><br></p>", text)


def _table_to_rich(tbl_el, part, upload_dir: Path) -> _RichParagraph:
    rows_html = []
    cell_texts = []
    for tr in tbl_el.findall(f"{W}tr"):
        cells_html = []
        for tc in tr.findall(f"{W}tc"):
            inner_paras = [_paragraph_to_rich(p, part, upload_dir) for p in tc.findall(f"{W}p")]
            cells_html.append("<td>" + "".join(rp.html for rp in inner_paras) + "</td>")
            cell_texts.append(" ".join(rp.text for rp in inner_paras))
        rows_html.append(f"<tr>{''.join(cells_html)}</tr>")
    html = f"<table>{''.join(rows_html)}</table>"
    return _RichParagraph(html, " | ".join(cell_texts), is_table=True)


def extract_docx_blocks(path: Path, upload_dir: Path) -> List[_RichParagraph]:
    doc = Document(str(path))
    part = doc.part
    body = doc.element.body
    blocks: List[_RichParagraph] = []
    for child in body:
        name, ns = _local(child.tag), _ns(child.tag)
        if ns != W:
            continue
        if name == "p":
            blocks.append(_paragraph_to_rich(child, part, upload_dir))
        elif name == "tbl":
            blocks.append(_table_to_rich(child, part, upload_dir))
    return blocks


# ---------------------------------------------------------------------------
# Tách câu hỏi từ danh sách block (paragraph/table) đã dựng lại
# ---------------------------------------------------------------------------

QUESTION_RE = re.compile(r"^\s*(câu|bài)\s*(\d+)\s*[\.:\)]?\s*(.*)$", re.I)
OPTION_RE = re.compile(r"^\s*([A-D])\s*[\.\):]\s*(.*)$")
ANSWER_INLINE_RE = re.compile(r"^\s*(đáp án đúng|đáp án|chọn đáp án|chọn|answer)\s*[:\-]?\s*(?:là\s*)?([A-D])\b", re.I)
ANSWER_KEY_ITEM_RE = re.compile(r"\b(?:câu\s*)?(\d{1,3})\s*[\.\-:]\s*([A-D])\b")
TRUE_FALSE_HINT_RE = re.compile(r"đúng\s*[/\-]\s*sai|true\s*[/\-]\s*false", re.I)


def _new_question(number: int) -> Dict:
    return {
        "number": number,
        "content_parts": [],
        "options": [],  # [{key, parts:[html], bold_all:bool}]
        "explain_parts": [],
        "mode": "content",  # content -> options -> explain
        "type_hint": "",
    }


def split_questions(blocks: List[_RichParagraph]) -> Dict:
    questions: List[Dict] = []
    current: Optional[Dict] = None
    answer_key: Dict[int, str] = {}
    tail_text_for_key = []

    def flush():
        nonlocal current
        if current is not None:
            questions.append(current)
            current = None

    for block in blocks:
        text = block.text.strip()

        if not block.is_table:
            qm = QUESTION_RE.match(text) if text else None
        else:
            qm = None

        if qm:
            flush()
            current = _new_question(int(qm.group(2)))
            rest = qm.group(3).strip()
            if TRUE_FALSE_HINT_RE.search(text):
                current["type_hint"] = "true_false"
            if rest:
                current["content_parts"].append(f"<p>{_esc(rest)}</p>")
            continue

        if current is None:
            tail_text_for_key.append(text)
            continue

        om = OPTION_RE.match(text) if (text and not block.is_table) else None
        if om:
            current["mode"] = "options"
            key = om.group(1).upper()
            rest = om.group(2)
            current["options"].append({"key": key, "html": f"<p>{_esc(rest)}</p>", "bold_all": text.upper().startswith(key + ".") and rest.strip() != "" and _looks_bold(block)})
            continue

        am = ANSWER_INLINE_RE.match(text) if text else None
        if am and current["options"]:
            correct_key = am.group(2).upper()
            for opt in current["options"]:
                opt["is_correct_inline"] = (opt["key"] == correct_key)
            current["mode"] = "explain"
            current["explain_parts"].append(block.html)
            continue

        if current["mode"] == "options":
            # dòng tiếp tục của phương án cuối (VD phương án nhiều dòng / bảng)
            if current["options"]:
                current["options"][-1]["html"] += block.html
            else:
                current["content_parts"].append(block.html)
            continue

        if current["mode"] == "explain":
            current["explain_parts"].append(block.html)
            continue

        current["content_parts"].append(block.html)

    flush()

    # Bảng đáp án tổng ở đầu/cuối file (VD: "1.A 2.C 3.B ...")
    key_source = " ".join(tail_text_for_key)
    for m in ANSWER_KEY_ITEM_RE.finditer(key_source):
        answer_key[int(m.group(1))] = m.group(2).upper()

    result = []
    for q in questions:
        options = q["options"]
        correct_letter = None
        for opt in options:
            if opt.get("is_correct_inline"):
                correct_letter = opt["key"]
        if correct_letter is None:
            bolded = [o["key"] for o in options if o.get("bold_all")]
            if len(bolded) == 1:
                correct_letter = bolded[0]
        if correct_letter is None and q["number"] in answer_key:
            correct_letter = answer_key[q["number"]]

        if q["type_hint"] == "true_false":
            qtype = "type_true_false"
        elif options:
            qtype = "type_single_choice"
        else:
            qtype = "type_typing"

        result.append({
            "number": q["number"],
            "type": qtype,
            "content": "".join(q["content_parts"]) or "<p></p>",
            "explain": "".join(q["explain_parts"]),
            "answers": [
                {"content": o["html"], "isCorrect": (o["key"] == correct_letter)}
                for o in options
            ],
            "needs_review": correct_letter is None and bool(options),
        })

    return {"questions": result, "answer_key_found": bool(answer_key)}


def _looks_bold(block: _RichParagraph) -> bool:
    return "<strong>" in block.html and "</strong>" in block.html and block.html.count("<strong>") == 1 and (
        block.html.replace("<p>", "").replace("</p>", "").startswith("<strong>")
    )


def import_docx_kingedu(path: Path, upload_dir: Path) -> Dict:
    blocks = extract_docx_blocks(path, upload_dir)
    document_html = "\n".join(b.html for b in blocks)
    raw_text = "\n".join(b.text for b in blocks if b.text)
    split = split_questions(blocks)
    return {
        "document_html": document_html,
        "raw_text": raw_text,
        "questions": split["questions"],
        "answer_key_found": split["answer_key_found"],
    }
