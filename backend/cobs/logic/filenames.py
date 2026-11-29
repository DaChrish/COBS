import re


def _safe_filename(name: str) -> str:
    """Replace special characters with underscores for filesystem safety."""
    return re.sub(r"[^\w\-.]", "_", name)
