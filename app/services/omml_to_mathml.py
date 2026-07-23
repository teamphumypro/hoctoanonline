"""
Chuyển công thức Word (OMML - Office Math Markup Language, XML bên trong <m:oMath>)
thành MathML chuẩn <math>...</math> để nhúng thẳng vào content HTML và hiển thị
bằng MathJax ở client — giống hệt cách Kingedu lưu công thức (xem HAR:
content chứa trực tiếp "<math><mrow>...</mrow></math>", KHÔNG phải ảnh).

Đây là bộ chuyển đổi tối giản tự viết (không phụ thuộc file OMML2MML.XSL của
Microsoft), bao phủ các cấu trúc thường gặp trong đề toán: phân số, căn, lũy
thừa, chỉ số trên/dưới, ngoặc, tổng/tích (nary), hệ phương trình/ma trận, hàm
số, dấu gạch ngang/mũ vector.
"""
from __future__ import annotations
import re
from typing import Optional

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _children(el, name: str):
    if el is None:
        return []
    return [c for c in el if _local(c.tag) == name]


def _first(el, name: str):
    items = _children(el, name)
    return items[0] if items else None


def _val_attr(el, attr: str = "val", default: Optional[str] = None):
    if el is None:
        return default
    for k, v in el.attrib.items():
        if _local(k) == attr:
            return v
    return default


_TOKEN_RE = re.compile(r"\d+\.\d+|\d+|[A-Za-zΑ-Ωα-ω]+|\s+|.")


def _text_to_mathml(text: str) -> str:
    if not text:
        return ""
    parts = []
    for tok in _TOKEN_RE.findall(text):
        if tok.isspace():
            parts.append('<mtext>&#160;</mtext>')
        elif re.fullmatch(r"\d+(\.\d+)?", tok):
            parts.append(f"<mn>{_esc(tok)}</mn>")
        elif re.fullmatch(r"[A-Za-zΑ-Ωα-ω]+", tok):
            parts.append(f"<mi>{_esc(tok)}</mi>")
        else:
            parts.append(f"<mo>{_esc(tok)}</mo>")
    return "".join(parts)


def _wrap(parts) -> str:
    parts = [p for p in parts if p]
    if not parts:
        return "<mrow></mrow>"
    if len(parts) == 1:
        return parts[0]
    return f"<mrow>{''.join(parts)}</mrow>"


def _convert_children(el) -> str:
    if el is None:
        return "<mrow></mrow>"
    parts = []
    for c in el:
        name = _local(c.tag)
        if name.endswith("Pr"):
            continue
        parts.append(_convert_node(c))
    return _wrap(parts)


def _convert_node(el) -> str:
    name = _local(el.tag)

    if name in ("oMath", "oMathPara"):
        return _convert_children(el)

    if name == "r":
        # m:r run -> may contain one or more m:t text nodes
        return "".join(_text_to_mathml(t.text or "") for t in _children(el, "t"))

    if name == "t":
        return _text_to_mathml(el.text or "")

    if name == "f":
        num, den = _first(el, "num"), _first(el, "den")
        return f"<mfrac>{_convert_children(num)}{_convert_children(den)}</mfrac>"

    if name == "sSup":
        e, sup = _first(el, "e"), _first(el, "sup")
        return f"<msup>{_convert_children(e)}{_convert_children(sup)}</msup>"

    if name == "sSub":
        e, sub = _first(el, "e"), _first(el, "sub")
        return f"<msub>{_convert_children(e)}{_convert_children(sub)}</msub>"

    if name == "sSubSup":
        e, sub, sup = _first(el, "e"), _first(el, "sub"), _first(el, "sup")
        return f"<msubsup>{_convert_children(e)}{_convert_children(sub)}{_convert_children(sup)}</msubsup>"

    if name == "rad":
        radPr = _first(el, "radPr")
        deg_hide_el = _first(radPr, "degHide") if radPr is not None else None
        deg = _first(el, "deg")
        hidden = _val_attr(deg_hide_el, "val", "0") in ("1", "on", "true") if deg_hide_el is not None else (
            deg is None or len(list(deg)) == 0
        )
        e = _first(el, "e")
        if hidden:
            return f"<msqrt>{_convert_children(e)}</msqrt>"
        return f"<mroot>{_convert_children(e)}{_convert_children(deg)}</mroot>"

    if name == "d":
        dPr = _first(el, "dPr")
        beg = _val_attr(_first(dPr, "begChr"), "val", "(") if dPr is not None else "("
        end = _val_attr(_first(dPr, "endChr"), "val", ")") if dPr is not None else ")"
        sep = _val_attr(_first(dPr, "sepChr"), "val", ",") if dPr is not None else ","
        if beg is None:
            beg = "("
        if end is None:
            end = ")"
        entries = [_convert_children(e) for e in _children(el, "e")]
        joined = f"<mo>{_esc(sep)}</mo>".join(entries)
        beg_mo = f"<mo>{_esc(beg)}</mo>" if beg else ""
        end_mo = f"<mo>{_esc(end)}</mo>" if end else ""
        return f"<mrow>{beg_mo}{joined}{end_mo}</mrow>"

    if name == "nary":
        naryPr = _first(el, "naryPr")
        chr_el = _first(naryPr, "chr") if naryPr is not None else None
        op = _val_attr(chr_el, "val", "&#8721;") or "&#8721;"
        sub, sup, e = _first(el, "sub"), _first(el, "sup"), _first(el, "e")
        sub_html = _convert_children(sub) if sub is not None and len(list(sub)) else ""
        sup_html = _convert_children(sup) if sup is not None and len(list(sup)) else ""
        op_mo = f"<mo>{_esc(op)}</mo>"
        if sub_html and sup_html:
            core = f"<munderover>{op_mo}{sub_html}{sup_html}</munderover>"
        elif sub_html:
            core = f"<munder>{op_mo}{sub_html}</munder>"
        elif sup_html:
            core = f"<mover>{op_mo}{sup_html}</mover>"
        else:
            core = op_mo
        return f"<mrow>{core}{_convert_children(e)}</mrow>"

    if name == "func":
        fName, e = _first(el, "fName"), _first(el, "e")
        return f"<mrow>{_convert_children(fName)}<mo>&#8289;</mo>{_convert_children(e)}</mrow>"

    if name == "limLow":
        e, lim = _first(el, "e"), _first(el, "lim")
        return f"<munder>{_convert_children(e)}{_convert_children(lim)}</munder>"

    if name == "limUpp":
        e, lim = _first(el, "e"), _first(el, "lim")
        return f"<mover>{_convert_children(e)}{_convert_children(lim)}</mover>"

    if name == "bar":
        barPr = _first(el, "barPr")
        pos = _val_attr(_first(barPr, "pos"), "val", "top") if barPr is not None else "top"
        e = _first(el, "e")
        if pos == "bot":
            return f"<munder>{_convert_children(e)}<mo>&#818;</mo></munder>"
        return f"<mover>{_convert_children(e)}<mo>&#175;</mo></mover>"

    if name == "acc":
        accPr = _first(el, "accPr")
        chr_el = _first(accPr, "chr") if accPr is not None else None
        ch = _val_attr(chr_el, "val", "^") or "^"
        e = _first(el, "e")
        return f"<mover>{_convert_children(e)}<mo>{_esc(ch)}</mo></mover>"

    if name == "groupChr":
        gPr = _first(el, "groupChrPr")
        chr_el = _first(gPr, "chr") if gPr is not None else None
        ch = _val_attr(chr_el, "val", "&#9182;") or "&#9182;"
        pos = _val_attr(_first(gPr, "pos"), "val", "top") if gPr is not None else "top"
        e = _first(el, "e")
        if pos == "bot":
            return f"<munder>{_convert_children(e)}<mo>{_esc(ch)}</mo></munder>"
        return f"<mover>{_convert_children(e)}<mo>{_esc(ch)}</mo></mover>"

    if name == "eqArr":
        # Dùng cho hệ phương trình / dãy biểu thức xuống dòng
        rows = _children(el, "e")
        trs = "".join(f"<mtr><mtd>{_convert_children(r)}</mtd></mtr>" for r in rows)
        return f"<mtable columnalign=\"left\">{trs}</mtable>"

    if name == "m":
        # Ma trận: m:mr (hàng) chứa các m:e (ô)
        trs = []
        for mr in _children(el, "mr"):
            cells = _children(mr, "e")
            tds = "".join(f"<mtd>{_convert_children(c)}</mtd>" for c in cells)
            trs.append(f"<mtr>{tds}</mtr>")
        return f"<mtable>{''.join(trs)}</mtable>"

    if name in ("e", "num", "den", "sub", "sup", "deg", "lim", "fName"):
        return _convert_children(el)

    # Fallback: cứ duyệt tiếp con của node lạ, không để mất nội dung
    return _convert_children(el)


def omath_to_mathml(oMath_el) -> str:
    """el: lxml element <m:oMath> (hoặc m:oMathPara) -> trả về chuỗi '<math>...</math>'."""
    return f"<math>{_convert_children(oMath_el)}</math>"
