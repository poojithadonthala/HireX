"""Plain-text extraction from uploaded PDF, DOCX and TXT documents (embedded text only, no OCR)."""
from __future__ import annotations

import io

# What each accepted extension must start with; a mismatch means the file is not what its name says.
_SIGNATURES = {"pdf": (b"%PDF",), "docx": (b"PK\x03\x04",)}


class DocumentError(ValueError):
    """The document could not be read as the type it claims to be."""


def matches_signature(raw: bytes, extension: str) -> bool:
    """True when the bytes look like the claimed type. TXT must decode as UTF-8 and contain no NUL bytes."""
    extension = extension.lower().lstrip(".")
    if extension == "txt":
        if b"\x00" in raw:
            return False
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
        return True
    return any(raw.startswith(signature) for signature in _SIGNATURES.get(extension, ()))


def extract_document_text(raw: bytes, extension: str) -> str:
    """Return the embedded text of a PDF, DOCX or TXT document. Raises DocumentError when it cannot be read."""
    extension = extension.lower().lstrip(".")
    try:
        if extension == "pdf":
            from pypdf import PdfReader
            return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages)
        if extension == "docx":
            from docx import Document
            document = Document(io.BytesIO(raw))
            return ("\n".join(paragraph.text for paragraph in document.paragraphs) + "\n"
                    + "\n".join(" ".join(cell.text for row in table.rows for cell in row.cells) for table in document.tables))
        if extension == "txt":
            return raw.decode("utf-8-sig")
    except Exception as error:  # parser libraries raise many unrelated exception types
        raise DocumentError("The document could not be read.") from error
    raise DocumentError("Unsupported document type.")
