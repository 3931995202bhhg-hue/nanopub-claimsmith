"""Figures that make the result reviewable by a human without opening the JSON.

Three views:
  overview.png   how many assertions, how they were verified, where they sit in the paper
  coverage.png   per-assertion evidence strength (the quality signal a reviewer checks)
  anchor-p*.png  the *original page* with each evidence span highlighted in place

anchor-p*.png is the important one: it is the paper itself, not a redrawing of it,
so a reviewer can confirm the binding by eye.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (250, 250, 248)
INK = (28, 28, 30)
MUTED = (110, 112, 118)
OK = (22, 128, 78)
WARN = (186, 116, 12)
BAD = (176, 42, 42)
ACCENT = (36, 84, 168)
RULE = (214, 214, 210)


def _font(size: int, bold: bool = False):
    for name in (
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _rounded(draw, box, r, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def fig_overview(result: dict, out: Path) -> Path:
    nps = result["nanopublications"]
    cov = result["verification"]["coverage"]
    W, H = 1400, 900
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    f_title, f_h, f_b, f_s, f_m = _font(30, True), _font(19, True), _font(17), _font(15), _font(14)
    d.text((60, 44), "Nanopublication build — assertion / evidence / provenance", font=f_title, fill=INK)
    d.text((60, 86), f"case {result['case_id']}   ·   skill {result['skill']['name']} v{result['skill']['version']}"
                     f"   ·   status {result['status']}", font=f_m, fill=MUTED)
    d.line([(60, 116), (W - 60, 116)], fill=RULE, width=1)

    # --- column 1: paper
    x, y = 60, 156
    _rounded(d, (x, y, x + 300, y + 190), 10, fill=(255, 255, 255), outline=RULE)
    d.text((x + 16, y + 14), "SOURCE", font=f_h, fill=MUTED)
    src = result["sources"][0]
    d.text((x + 16, y + 46), f"sha256:{src['sha256'][:16]}…", font=f_s, fill=INK)
    d.text((x + 16, y + 72), f"{src['n_pages']} pages · {src.get('n_chars') or 0:,} chars · {src['extractor']}",
           font=f_s, fill=INK)
    d.text((x + 16, y + 98), "normalisation:", font=f_m, fill=MUTED)
    d.text((x + 16, y + 118), src["normalisation"], font=f_s, fill=INK)
    d.text((x + 16, y + 150), "byte-identical re-extraction", font=f_m, fill=MUTED)
    d.text((x + 16, y + 168), "is required for every span", font=f_m, fill=MUTED)

    # --- column 2: counts
    x2 = 400
    _rounded(d, (x2, y, x2 + 330, y + 190), 10, fill=(255, 255, 255), outline=RULE)
    d.text((x2 + 16, y + 14), "ASSERTIONS", font=f_h, fill=MUTED)
    rows = [
        ("assertions emitted", cov["n_assertions"], INK),
        ("with verified span", cov["n_with_verified_evidence"], OK),
        ("evidence spans", cov["n_evidence_spans"], INK),
        ("direct spans", cov["n_direct_spans"], OK),
    ]
    for i, (label, val, col) in enumerate(rows):
        yy = y + 48 + i * 34
        d.text((x2 + 16, yy), label, font=f_s, fill=MUTED)
        tw = d.textlength(str(val), font=f_h)
        d.text((x2 + 314 - tw, yy - 2), str(val), font=f_h, fill=col)

    # --- column 3: claim type mix
    x3 = 770
    _rounded(d, (x3, y, x3 + 340, y + 190), 10, fill=(255, 255, 255), outline=RULE)
    d.text((x3 + 16, y + 14), "CLAIM TYPES", font=f_h, fill=MUTED)
    mix = cov.get("claim_type_mix") or {}
    total = sum(mix.values()) or 1
    yy = y + 48
    for k, v in sorted(mix.items(), key=lambda kv: -kv[1]):
        bw = int(140 * v / total)
        d.rectangle([x3 + 16, yy + 3, x3 + 16 + max(bw, 3), yy + 15], fill=ACCENT)
        d.text((x3 + 16 + max(bw, 3) + 10, yy - 1), f"{k} ({v})", font=f_m, fill=INK)
        yy += 30

    # --- assertions list
    top = 386
    d.text((60, top - 26), "PER-ASSERTION VERIFICATION", font=f_h, fill=MUTED)
    d.line([(60, top - 6), (W - 60, top - 6)], fill=RULE, width=1)
    maxrows = 9
    for i, p in enumerate(nps[:maxrows]):
        a = p["assertion"]
        ev = p["provenance"]["evidence"]
        yy = top + i * 46
        ok = bool(ev) and all(b["verified"] for b in ev)
        col = OK if ok else BAD
        d.ellipse([60, yy + 8, 74, yy + 22], fill=col)
        page = ev[0]["page"] if ev else "—"
        d.text((86, yy + 2), f"p.{page}", font=f_s, fill=MUTED)
        txt = a["text"]
        line = textwrap.shorten(txt, 118, placeholder="…")
        d.text((140, yy + 2), line, font=f_s, fill=INK)
        kind = a.get("claim_type", "")
        badge = f"{kind} · {len(ev)} span(s)"
        tw = d.textlength(badge, font=f_m)
        d.text((W - 60 - tw, yy + 4), badge, font=f_m, fill=MUTED)
    if len(nps) > maxrows:
        d.text((140, top + maxrows * 46), f"+ {len(nps) - maxrows} more (see assertions.csv)", font=f_m, fill=MUTED)

    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def fig_coverage(result: dict, out: Path) -> Path:
    """Horizontal bars: one row per assertion, showing span count and verification state."""
    nps = result["nanopublications"]
    row_h, top, left = 34, 130, 470
    W = 1400
    H = top + max(len(nps), 1) * row_h + 90
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f_title, f_s, f_m = _font(28, True), _font(15), _font(14)
    d.text((60, 44), "Evidence strength per assertion", font=f_title, fill=INK)
    d.text((60, 84), "bar length = evidence spans bound · colour = verification state", font=f_m, fill=MUTED)
    d.line([(left - 20, top - 10), (left - 20, H - 70)], fill=RULE, width=1)

    maxspan = max((len(p["provenance"]["evidence"]) for p in nps), default=1)
    for i, p in enumerate(nps):
        a, ev = p["assertion"], p["provenance"]["evidence"]
        yy = top + i * row_h
        label = textwrap.shorten(a["text"], 52, placeholder="…")
        d.text((60, yy + 6), label, font=f_s, fill=INK)
        ok = bool(ev) and all(b["verified"] for b in ev)
        direct = sum(1 for b in ev if b.get("evidence_type") == "direct")
        col = OK if ok else BAD
        bw = int(560 * (len(ev) / maxspan)) if ev else 4
        d.rectangle([left, yy + 6, left + max(bw, 4), yy + 24], fill=col)
        ann = f"{len(ev)} span{'s' if len(ev) != 1 else ''} · {direct} direct · p.{ev[0]['page'] if ev else '—'}"
        d.text((left + max(bw, 4) + 10, yy + 7), ann, font=f_m, fill=MUTED)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def _words_text(words):
    return " ".join(w[4] for w in words)


def anchor_pages(pdf: str, result: dict, out_dir: Path, dpi: int = 130) -> list[Path]:
    """Render the original page and highlight each bound evidence span in place."""
    try:
        import pymupdf
    except Exception as e:
        return [Path(f"SKIPPED: {e}")]

    out_dir.mkdir(parents=True, exist_ok=True)
    by_page: dict[int, list[dict]] = {}
    for p in result["nanopublications"]:
        for b in p["provenance"]["evidence"]:
            by_page.setdefault(b["page"], []).append({**b, "aid": p["assertion"]["assertion_id"]})

    saved: list[Path] = []
    import difflib

    with pymupdf.open(pdf) as doc:
        for page_no, spans in sorted(by_page.items()):
            if not (1 <= page_no <= doc.page_count):
                continue
            page = doc[page_no - 1]
            zoom = dpi / 72.0
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(overlay)

            words = page.get_text("words")
            wtext = _words_text(words)
            offsets, cursor = [], 0
            for w in words:
                offsets.append((cursor, cursor + len(w[4])))
                cursor += len(w[4]) + 1
            char2word = []
            for i, (s, e) in enumerate(offsets):
                char2word.extend([i] * (e - s + 1))
            misses = 0
            for sp in spans:
                q = sp["quote"]
                head = q[:90]
                pos = wtext.find(head)
                if pos < 0:
                    m = difflib.SequenceMatcher(None, wtext, q).find_longest_match(0, len(wtext), 0, len(q))
                    if m.size >= 30:
                        pos, matched = m.a, m.size
                    else:
                        misses += 1
                        continue
                else:
                    matched = len(head)
                i0 = char2word[pos] if pos < len(char2word) else 0
                i1 = char2word[min(pos + matched - 1, len(char2word) - 1)]
                rects = [pymupdf.Rect(words[i][:4]) for i in range(i0, min(i1 + 1, len(words)))]
                if not rects:
                    misses += 1
                    continue
                for r in rects:
                    box = [r.x0 * zoom, r.y0 * zoom, r.x1 * zoom, r.y1 * zoom]
                    d.rectangle(box, fill=(255, 214, 0, 70), outline=(200, 60, 40, 200), width=2)
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
            draw = ImageDraw.Draw(img)
            draw.text((16, 12), f"page {page_no} · {len(spans)} span(s) highlighted"
                                + (f" · {misses} not renderable" if misses else ""),
                      font=_font(22, True), fill=(150, 30, 30))
            outp = out_dir / f"anchor-p{page_no}.png"
            img.save(outp)
            saved.append(outp)
    return saved
