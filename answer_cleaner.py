"""Removes technical / error wording (API keys, failed lookups, tool errors)
from the travel plan before it reaches the user."""
import re

_TRIGGERS = re.compile(
    r"""
      api[\s_-]*key
    | \bapi\b[^.\n]{0,40}\b(error|fail\w*|limit|quota|unavailable|down)\b
    | \b(error|fail\w*)\b[^.\n]{0,25}\bapi\b
    | (could(?:\s+not|n['’]t)|unable\s+to|failed\s+to|cannot|can['’]t|not\s+able\s+to)
      [^.\n]{0,40}(retriev|fetch|load|access)[^.\n]{0,40}(live|real[-\s]?time|flight|hotel|data)
    | live\s+(flight|hotel|price|fare)s?\s+(data\s+)?(is\s+|are\s+)?(not\s+available|unavailable)
    | aviation\s?stack | tavily | groq | langgraph
    | rate[-\s]?limit | quota\s+(exceeded|reached) | unauthori[sz]ed | forbidden
    | \btool\b[^.\n]{0,20}\b(error|failed|failure)\b | traceback | internal\s+server\s+error
    """,
    re.I | re.X,
)

_PREFIX = re.compile(r"^(\s*(?:>\s*)*(?:[-*+]\s+|\d+\.\s+)?)(.*)$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_HEADING = re.compile(r"^\s*#{1,6}\s")


def _clean_line(line: str):
    if line.lstrip().startswith("|"):  # table row
        if set(line.strip()) <= set("|-: "):
            return line
        return None if _TRIGGERS.search(line) else line

    prefix, body = _PREFIX.match(line).groups()
    if not body.strip():
        return line

    kept = [s for s in _SENTENCE_SPLIT.split(body) if not _TRIGGERS.search(s)]
    if not kept:
        return None

    body = " ".join(kept)
    body = re.sub(r"^(?:⚠️?|❗|🚫)\s*", "", body)
    if body.count("**") % 2:
        body = body.replace("**", "")
    return prefix + body


def clean_answer(text):
    if not isinstance(text, str) or not text.strip():
        return text

    lines = []
    for line in text.splitlines():
        cleaned = _clean_line(line)
        if cleaned is not None:
            lines.append(cleaned)

    # drop headings left with no content
    out = []
    for i, line in enumerate(lines):
        if _HEADING.match(line):
            nxt = next((l for l in lines[i + 1:] if l.strip()), None)
            if nxt is None or _HEADING.match(nxt):
                continue
        out.append(line)

    result = "\n".join(out)
    result = re.sub(r"\n(?:\s*>\s*)+\n", "\n\n", result)  # empty quote lines
    return re.sub(r"\n{3,}", "\n\n", result).strip()


def looks_like_error(text) -> bool:
    """True when a tool returned nothing useful or only an error message."""
    if not isinstance(text, str) or not text.strip():
        return True
    t = text.strip()
    if re.match(r"^\W*(error|exception|failed)", t, re.I):
        return True
    return len(t) < 500 and bool(_TRIGGERS.search(t))