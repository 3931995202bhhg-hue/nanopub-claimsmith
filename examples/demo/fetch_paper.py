"""Fetch the demo paper and refuse to run if the bytes are not the ones we verified.

The skill's evidence offsets are only meaningful for one exact PDF. This script is how
the demo stays honest: it downloads the stated version from arXiv and checks the sha256
against the value recorded in the demo's claims, so a silently updated preprint fails
loudly instead of producing spans that no longer line up.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

ARXIV_ID = "1706.03762v7"
URL = f"https://arxiv.org/pdf/{ARXIV_ID}"
EXPECTED_SHA256 = "bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697"
EXPECTED_BYTES = 2215244


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(Path(__file__).with_name("paper.pdf")))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)

    if out.exists() and not a.force:
        got = sha256_of(out)
        if got == EXPECTED_SHA256:
            print(f"already present and verified: {out}")
            return 0
        print(f"existing file has wrong hash ({got[:16]}…); refetching", file=sys.stderr)

    req = urllib.request.Request(URL, headers={"User-Agent": "nanopub-claimsmith-demo/1.0"})
    print(f"fetching {URL} …")
    data = urllib.request.urlopen(req, timeout=120).read()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)

    got = hashlib.sha256(data).hexdigest()
    if got != EXPECTED_SHA256 or len(data) != EXPECTED_BYTES:
        print(
            f"HASH MISMATCH\n  expected {EXPECTED_SHA256} ({EXPECTED_BYTES} bytes)\n"
            f"  got      {got} ({len(data)} bytes)\n"
            "The preprint changed. Offsets in claims.json no longer apply; do not run the demo.",
            file=sys.stderr,
        )
        return 2
    print(f"verified sha256 {got} ({len(data)} bytes) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
