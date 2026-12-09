"""Представление документа и извлечение содержимого из файлов разных форматов."""

from __future__ import annotations

import io
from dataclasses import dataclass, field

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
TEXT_TYPES = {"text/plain", "text/markdown", "text/csv", "text/html", "application/json", "application/xml", "text/xml"}

# Ограничение Claude API на PDF-документ, передаваемый целиком
PDF_INLINE_MAX_BYTES = 30 * 1024 * 1024

EXT_TO_MIME = {
    ".pdf": PDF,
    ".docx": DOCX,
    ".xlsx": XLSX,
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


@dataclass
class Document:
    name: str
    mime_type: str
    file_id: str = ""
    link: str = ""
    text: str | None = None
    # Двоичное вложение, которое Claude читает сам (PDF, изображение): (media_type, bytes)
    attachment: tuple[str, bytes] | None = None
    partial: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(self.attachment) or bool(self.text and self.text.strip())


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _docx_text(data: bytes) -> str:
    import docx  # python-docx

    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t_index, table in enumerate(d.tables, 1):
        parts.append(f"\n[Таблица {t_index}]")
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def _xlsx_text(data: bytes) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        parts.append(f"[Лист «{ws.title}»]")
        for row in ws.iter_rows(values_only=True):
            if any(v is not None for v in row):
                parts.append("\t".join("" if v is None else str(v) for v in row))
    return "\n".join(parts)


def _pdf_text(data: bytes) -> tuple[str, bool]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [(p.extract_text() or "") for p in reader.pages]
    text = "\n\n".join(f"[Страница {i}]\n{t}" for i, t in enumerate(pages, 1))
    # Почти пустой текст на страницу — вероятно скан или чертёж
    looks_scanned = sum(len(t.strip()) for t in pages) < 50 * max(len(pages), 1)
    return text, looks_scanned


def build_document(name: str, mime_type: str, data: bytes, **meta) -> Document:
    """Создаёт Document из байтов файла, выбирая способ чтения по MIME-типу."""
    doc = Document(name=name, mime_type=mime_type, **meta)

    if mime_type == PDF:
        if len(data) <= PDF_INLINE_MAX_BYTES:
            # Claude читает PDF целиком, включая сканы и чертежи
            doc.attachment = (PDF, data)
        else:
            doc.text, scanned = _pdf_text(data)
            doc.partial = True
            doc.notes.append("PDF слишком большой для передачи целиком; проанализирован только извлечённый текст.")
            if scanned:
                doc.notes.append("Похоже, что документ содержит сканы или чертежи без текстового слоя.")
    elif mime_type in IMAGE_TYPES:
        doc.attachment = (mime_type, data)
        doc.notes.append("Документ передан как изображение; мелкий текст мог быть распознан не полностью.")
    elif mime_type == DOCX:
        doc.text = _docx_text(data)
    elif mime_type == XLSX:
        doc.text = _xlsx_text(data)
    elif mime_type in TEXT_TYPES or mime_type.startswith("text/"):
        doc.text = decode_text(data)
    else:
        doc.partial = True
        doc.notes.append(f"Формат файла ({mime_type}) не поддерживается; содержимое не прочитано.")
    return doc


def truncate(doc: Document, max_chars: int) -> Document:
    if doc.text and len(doc.text) > max_chars:
        doc.text = doc.text[:max_chars]
        doc.partial = True
        doc.notes.append(f"Текст документа обрезан до {max_chars} символов.")
    return doc
