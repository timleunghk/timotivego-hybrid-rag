import io
from docx import Document as DocxDocument
from pypdf import PdfReader


def extract_text_from_upload(uploaded_file) -> str:
    """Extract plain text from uploaded .pdf or .docx files."""
    filename = (uploaded_file.name or "").lower()
    raw_bytes = uploaded_file.read()
    uploaded_file.seek(0)

    if filename.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"--- 第 {idx} 頁 ---\n{text}")
        return "\n\n".join(pages)

    if filename.endswith(".docx"):
        doc = DocxDocument(io.BytesIO(raw_bytes))
        parts = []
        for p in doc.paragraphs:
            t = p.text.strip()
            if t:
                parts.append(t)
        for table in doc.tables:
            for row in table.rows:
                cells = [
                    c.text.strip().replace("\n", " ")
                    for c in row.cells
                    if c.text.strip()
                ]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts)

    raise ValueError("只支援上傳 .pdf 或 .docx 檔案")