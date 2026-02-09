"""Extract raw text from .docx and .txt resume files."""

from pathlib import Path

import docx


def parse_resume(file_path: str) -> str:
    """Parse a resume file and return its text content.

    Supports .docx and .txt formats.
    """
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"Resume not found: {file_path}")

    if path.suffix.lower() == ".docx":
        return _parse_docx(path)
    elif path.suffix.lower() == ".txt":
        return path.read_text(encoding="utf-8")
    else:
        raise ValueError(f"Unsupported file format: {path.suffix}. Use .docx or .txt")


def _parse_docx(path: Path) -> str:
    """Extract text from a .docx file."""
    doc = docx.Document(str(path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n".join(paragraphs)
