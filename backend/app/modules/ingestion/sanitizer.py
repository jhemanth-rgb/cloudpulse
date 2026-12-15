import os
import re
from pathlib import Path

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
FORMULA_TRIGGER_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal and unsafe characters from uploaded filenames."""
    base = Path(os.path.basename(filename)).name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        return "billing_export.csv"
    return cleaned[:180]


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection when exporting untrusted text to CSV."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(FORMULA_TRIGGER_PREFIXES):
        return f"'{text}"
    return text
