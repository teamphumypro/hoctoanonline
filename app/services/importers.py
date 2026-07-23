from pathlib import Path
from typing import Tuple
import html
import io
import re
import shutil
import subprocess
import tempfile
import uuid
from html.parser import HTMLParser

import fitz
import pytesseract
from PIL import Image
from docx import Document


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        value = data.strip()
        if value:
            self.parts.append(value)

    def get_text(self):
        return "\n".join(self.parts)


def _paragraph_html(text: str) -> str:
    return f"<p>{html.escape(text)}</p>" if text.strip() else "<p><br></p>"


def _fallback_docx(path: Path) -> Tuple[str, str]:
    doc = Document(path)
    html_parts = []
    text_parts = []

    for p in doc.paragraphs:
        text = p.text or ""
        text_parts.append(text)
        html_parts.append(_paragraph_html(text))

    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = "".join(f"<td>{html.escape(cell.text)}</td>" for cell in row.cells)
            rows.append(f"<tr>{cells}</tr>")
        html_parts.append(f"<table><tbody>{''.join(rows)}</tbody></table>")

    return "\n".join(html_parts), "\n".join(text_parts)


def _rewrite_lo_asset_urls(html_text: str, export_dir: Path, upload_dir: Path) -> str:
    """Copy LibreOffice-exported assets to /uploads and rewrite their URLs."""
    mapping = {}

    def replace(match):
        quote = match.group(1)
        raw = match.group(2)
        if raw.startswith(("http://", "https://", "data:", "/uploads/")):
            return f"src={quote}{raw}{quote}"

        normalized = raw.replace("file://", "").replace("\\", "/")
        candidate = Path(normalized)
        if not candidate.is_absolute():
            candidate = export_dir / normalized
        candidate = candidate.resolve()

        if not candidate.exists() or not candidate.is_file():
            return f'src={quote}{raw}{quote} data-word-missing="1"'

        key = str(candidate)
        if key not in mapping:
            suffix = candidate.suffix.lower() or ".bin"
            target_name = f"{uuid.uuid4().hex}{suffix}"
            shutil.copy2(candidate, upload_dir / target_name)
            mapping[key] = f"/uploads/{target_name}"
        return f"src={quote}{mapping[key]}{quote}"

    return re.sub(r"src\s*=\s*(['\"])(.*?)\1", replace, html_text, flags=re.I | re.S)


def import_docx(path: Path, upload_dir: Path) -> Tuple[str, str]:
    """
    Prefer LibreOffice HTML export because it renders Word drawings, MathType/OLE
    preview images, tables and inline media much more faithfully than python-docx.
    """
    with tempfile.TemporaryDirectory(prefix="docx-import-") as tmp:
        export_dir = Path(tmp)
        try:
            process = subprocess.run(
                [
                    "libreoffice",
                    "--headless",
                    "--convert-to",
                    "html:XHTML Writer File:UTF8",
                    "--outdir",
                    str(export_dir),
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            html_files = list(export_dir.glob("*.html")) + list(export_dir.glob("*.xhtml"))
            if process.returncode == 0 and html_files:
                html_text = html_files[0].read_text("utf-8", errors="ignore")
                body_match = re.search(r"<body[^>]*>(.*)</body>", html_text, flags=re.I | re.S)
                body = body_match.group(1) if body_match else html_text
                body = _rewrite_lo_asset_urls(body, export_dir, upload_dir)
                body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.I | re.S)
                parser = _TextExtractor()
                parser.feed(body)
                return body, parser.get_text()
        except (OSError, subprocess.SubprocessError):
            pass

    return _fallback_docx(path)


def import_pdf(path: Path) -> Tuple[str, str]:
    pdf = fitz.open(path)
    html_parts, text_parts = [], []

    for page_index, page in enumerate(pdf):
        text = page.get_text("text") or ""
        if not text.strip():
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image = Image.open(io.BytesIO(pix.tobytes("png")))
            text = pytesseract.image_to_string(image, lang="vie+eng")

        text_parts.append(text)
        html_parts.append(f'<section class="imported-page" data-page="{page_index+1}">')
        html_parts.extend(_paragraph_html(line) for line in text.splitlines())
        html_parts.append("</section>")

    return "\n".join(html_parts), "\n".join(text_parts)


def import_image(path: Path) -> Tuple[str, str]:
    image = Image.open(path)
    text = pytesseract.image_to_string(image, lang="vie+eng")
    html_body = f'<p><img src="/uploads/{path.name}" alt="Ảnh đề thi"></p>'
    html_body += "\n".join(_paragraph_html(line) for line in text.splitlines())
    return html_body, text


def import_txt(path: Path) -> Tuple[str, str]:
    text = path.read_text("utf-8", errors="ignore")
    return "\n".join(_paragraph_html(line) for line in text.splitlines()), text


def import_file(path: Path, upload_dir: Path) -> Tuple[str, str]:
    ext = path.suffix.lower()
    if ext == ".docx":
        return import_docx(path, upload_dir)
    if ext == ".pdf":
        return import_pdf(path)
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}:
        return import_image(path)
    if ext == ".txt":
        return import_txt(path)
    raise ValueError("Định dạng file chưa được hỗ trợ")
