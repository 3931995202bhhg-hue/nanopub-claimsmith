"""PDF -> canonical, offset-addressable page text.

Extraction is deliberately layered so the skill still runs when one backend is
missing: pymupdf -> pypdf -> pdftotext -> "no text layer" error.  A scanned PDF
must fail loudly (status ``unable``) rather than silently yield empty pages, which
is the failure mode the review criteria call out.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from .common import SCHEMA_VERSION, canonicalise_page, document_vocabulary, now_iso, sha256_file

MIN_CHARS_PER_PAGE = 40


class NoTextLayer(RuntimeError):
    """Raised when a PDF yields no usable text (scan without OCR)."""


def _backend_version(name: str) -> str:
    try:
        if name == "pymupdf":
            import pymupdf

            return f"pymupdf {pymupdf.__doc__.split()[1] if pymupdf.__doc__ else ''}".strip()
        if name == "pypdf":
            import pypdf

            return f"pypdf {pypdf.__version__}"
    except Exception:
        pass
    return name


def _extract_pymupdf(pdf: str) -> list[str]:
    import pymupdf

    with pymupdf.open(pdf) as doc:
        return [pg.get_text("text") for pg in doc]


def _extract_pypdf(pdf: str) -> list[str]:
    import pypdf

    rd = pypdf.PdfReader(pdf)
    return [(pg.extract_text() or "") for pg in rd.pages]


def _extract_pdftotext(pdf: str) -> list[str]:
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("pdftotext not installed")
    out = subprocess.run(
        [exe, "-layout", pdf, "-"], capture_output=True, text=True, timeout=180
    )
    if out.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {out.stderr[:200]}")
    return out.stdout.split("\f")


def extract_pages(pdf: str | Path) -> tuple[list[str], str, list[str]]:
    """Return (page_texts, backend_name, warnings)."""
    warnings: list[str] = []
    for name, fn in (
        ("pymupdf", _extract_pymupdf),
        ("pypdf", _extract_pypdf),
        ("pdftotext", _extract_pdftotext),
    ):
        try:
            pages = fn(str(pdf))
        except Exception as e:  # backend missing or PDF malformed
            warnings.append(f"backend {name} unavailable/failed: {type(e).__name__}: {e}")
            continue
        usable = [p for p in pages if len((p or "").strip()) >= MIN_CHARS_PER_PAGE]
        if usable:
            if len(usable) < len(pages):
                warnings.append(
                    f"{len(pages) - len(usable)} page(s) below {MIN_CHARS_PER_PAGE} chars "
                    f"(likely figures or scans) 鈥?kept but flagged as low-text"
                )
            return pages, name, warnings
        warnings.append(f"backend {name} returned no usable text")
    raise NoTextLayer(
        "no text layer obtainable from this PDF (all backends empty). "
        "Treat the case as status=unable unless OCR is available; do not invent content."
    )


def build_source_text(path: str | Path, label: str | None = None) -> dict:
    """Canonical source from a plain-text/markdown material file (no PDF).

    Some cases ship extracted text rather than a PDF. Treating the whole file as one
    page keeps the same offset contract, so evidence binding works unchanged.
    """
    path = Path(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    text, starts = canonicalise_page(raw, document_vocabulary([raw]))
    return {
        "schema_version": SCHEMA_VERSION,
        "source_id": f"sha256:{sha256_file(path)}",
        "file": str(path),
        "label": label or path.name,
        "sha256": sha256_file(path),
        "n_pages": 1,
        "n_chars": len(text),
        "extractor": f"text/{path.suffix.lstrip('.') or 'txt'}",
        "extractor_version": "plain",
        "normalisation": "nfkc+vocab-dehyphen+ws-collapse@2",
        "extracted_at": now_iso(),
        "warnings": ["material is plain text, not PDF: page numbers are synthetic (page 1)"],
        "pages": [{"page": 1, "text": text, "paragraph_starts": starts,
                   "n_chars": len(text), "low_text": len(text) < MIN_CHARS_PER_PAGE,
                   "global_start": 0}],
        "text": text,
    }


def build_source(pdf: str | Path, source_label: str | None = None) -> dict:
    """Build the canonical source document consumed by the rest of the pipeline."""
    pdf = Path(pdf)
    raw_pages, backend, warnings = extract_pages(pdf)
    vocab = document_vocabulary(raw_pages)
    pages: list[dict] = []
    global_cursor = 0
    for i, raw in enumerate(raw_pages, start=1):
        text, starts = canonicalise_page(raw or "", vocab)
        low = len(text) < MIN_CHARS_PER_PAGE
        pages.append(
            {
                "page": i,
                "text": text,
                "paragraph_starts": starts,
                "n_chars": len(text),
                "low_text": low,
                "global_start": global_cursor,
            }
        )
        global_cursor += len(text) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "source_id": f"sha256:{sha256_file(pdf)}",
        "file": str(pdf),
        "label": source_label or pdf.name,
        "sha256": sha256_file(pdf),
        "n_pages": len(pages),
        "n_chars": sum(p["n_chars"] for p in pages),
        "extractor": backend,
        "extractor_version": _backend_version(backend),
        "normalisation": "nfkc+vocab-dehyphen+ws-collapse@2",
        "extracted_at": now_iso(),
        "warnings": warnings,
        "pages": pages,
        "text": " ".join(p["text"] for p in pages),
    }


def page_of(source: dict, page_no: int) -> dict:
    for p in source["pages"]:
        if p["page"] == page_no:
            return p
    raise KeyError(f"page {page_no} not in source (1..{source['n_pages']})")


def global_offset(source: dict, page_no: int, local: int) -> int:
    return page_of(source, page_no)["global_start"] + local


if __name__ == "__main__":  # tiny manual smoke test
    src = build_source(sys.argv[1])
    print(f"{src['n_pages']} pages, {src['n_chars']} chars, backend={src['extractor']}")

