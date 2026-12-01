"""Shared utilities: canonical text normalisation, stable ids, json io.

The single invariant this module exists to protect: *one* normalisation function is
used both when building the source text and when checking evidence quotes.  If the
two ever diverge, evidence that a human can see in the PDF stops matching, so the
normaliser lives here and is imported by every other module.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

SCHEMA_VERSION = "1.0.0"

# Characters that carry no evidence value and break substring matching.
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\ufeff\u2060"), None)
_WS = re.compile(r"[ \t\u00a0\u2007\u2009\u202f]+")
_DASH_AT_EOL = re.compile(r"(\w)-$")


def nfkc(s: str) -> str:
    """NFKC + strip invisible characters. Folds ligatures (ﬁ -> fi) and full-width forms."""
    return unicodedata.normalize("NFKC", s).translate(_INVISIBLE)


def document_vocabulary(raw_pages: list[str]) -> set[str]:
    """Lowercased tokens seen anywhere in the document, used to decide de-hyphenation."""
    vocab: set[str] = set()
    for raw in raw_pages:
        for tok in re.findall(r"[A-Za-z]{4,}", nfkc(raw)):
            vocab.add(tok.lower())
    return vocab


def canonicalise_page(raw: str, vocab: set[str] | None = None) -> tuple[str, list[int]]:
    """Normalise one page of extracted PDF text.

    Returns (text, paragraph_starts) where ``paragraph_starts`` are offsets into
    ``text`` at which a paragraph begins.  Offsets are the unit of every evidence
    span in this skill, so they must be reproducible: the same PDF must always
    yield the same string.

    Line-break hyphenation is decided from the document's own vocabulary:
    "trans-\\nformer" joins to "transformer" only if "transformer" occurs somewhere
    in the paper; otherwise the hyphen is kept, so compounds like
    "English-to-\\nGerman" survive intact instead of becoming "Englishto-German".
    """
    s = raw.replace("\r\n", "\n").replace("\r", "\n")
    s = nfkc(s)
    vocab = vocab or set()

    lines = s.split("\n")
    joined: list[str] = []
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line.endswith("-") and nxt[:1].islower():
            head = re.search(r"([A-Za-z][A-Za-z\-]*)-$", line)
            tail = re.match(r"([a-z]+)", nxt)
            cand = ""
            if head and tail:
                cand = (head.group(1).replace("-", "") + tail.group(1)).lower()
            if cand and cand in vocab:
                joined.append(line[:-1])  # real hyphenation break: rejoin the word
            else:
                joined.append(line)       # genuine hyphenated compound: keep the hyphen
        else:
            joined.append(line + "\n")
    s = "".join(joined)

    # Paragraph boundaries are blank lines in the raw layout.  Record them before
    # collapsing so paragraph indices stay stable.
    paras = re.split(r"\n[ \t]*\n", s)
    parts: list[str] = []
    starts: list[int] = []
    cursor = 0
    for p in paras:
        p = _WS.sub(" ", p.replace("\n", " "))
        p = re.sub(r"\s+", " ", p).strip()
        if not p:
            continue
        starts.append(cursor)
        parts.append(p)
        cursor += len(p) + 1  # +1 for the single joining space
    return " ".join(parts), starts


def quote_for_match(q: str) -> str:
    """Normalise an evidence quote into the same space as canonical page text."""
    q = nfkc(q).replace("\n", " ")
    q = _WS.sub(" ", q)
    return re.sub(r"\s+", " ", q).strip()


def para_index(starts: list[int], offset: int) -> int:
    """0-based paragraph index containing ``offset``."""
    lo, hi, idx = 0, len(starts) - 1, 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if starts[mid] <= offset:
            idx, lo = mid, mid + 1
        else:
            hi = mid - 1
    return idx


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            blk = f.read(chunk)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def canonical_json(obj) -> str:
    """Deterministic serialisation used for hashing (and for id stability)."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_id(prefix: str, payload) -> str:
    """Content-addressed id: same assertion always gets the same id."""
    return f"{prefix}:sha256:{sha256_bytes(canonical_json(payload).encode('utf-8'))[:32]}"


def read_json(p: str | Path):
    """Read JSON tolerantly: BOM-prefixed and UTF-16 files are common on Windows and in
    generated inputs, and a BOM must not be able to kill an evaluation run."""
    raw = Path(p).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "utf-8"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    raise ValueError(f"could not decode JSON from {p} (tried utf-8-sig, utf-16, utf-8)")


def write_json(p: str | Path, obj) -> Path:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_THOUSANDS = re.compile(r"(?<=\d)[,\u2009\u202f\u00a0](?=\d)")


def normalise_numbers(s: str) -> str:
    """Drop digit-group separators so 100,000 and 100000 compare equal."""
    return _THOUSANDS.sub("", s)


def number_forms(value) -> set[str]:
    """The spellings a machine-readable value may take in prose."""
    out = {str(value)}
    if isinstance(value, bool):
        return out
    try:
        f = float(value)
    except (TypeError, ValueError):
        return out
    out.add(f"{f:g}")
    if f.is_integer():
        out.add(str(int(f)))
    else:
        for d in range(1, 7):
            if abs(round(f, d) - f) < 1e-12:
                out.add(f"{f:.{d}f}")
                break
    return out


def value_in_text(value, text: str) -> bool:
    return any(f in normalise_numbers(text) for f in number_forms(value))
