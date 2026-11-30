import re
from typing import Optional


def preprocess(text: Optional[str]) -> str:
    """
    Light cleanup of the text layer. Line structure is kept (tables and
    label/value pairs depend on it) and nothing is truncated — Claude's context
    window holds any invoice we accept (PDFs are capped by page count upstream).
    """
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)          # collapse horizontal whitespace
    text = re.sub(r" *\n *", "\n", text)              # trim around line breaks
    text = re.sub(r"\n{3,}", "\n\n", text)            # at most one blank line
    return text.strip()
