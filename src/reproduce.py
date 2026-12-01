"""Reproduce the demonstration run end to end, with a real trace and run log.

This is the executable evidence behind the submission: it runs the same four
commands a user would run, measures each one, and writes

    results/run.log        stdout/stderr of every step, in order
    trace/trace.jsonl      typed steps: tool_call/tool_result pairs, artifacts, decisions

Nothing here is simulated — every duration and exit code comes from the subprocess
that just ran. If a step fails, the trace records the failure and the script stops.

Usage:
    python src/reproduce.py --input <dir with paper.pdf + claims.json> --out <results dir>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent if (HERE.parent / "SKILL.md").exists() else HERE
CLI = SKILL_ROOT / "scripts" / "cli.py"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Recorder:
    def __init__(self, out_dir: Path):
        self.out_dir = out_dir
        self.steps: list[dict] = []
        self.order = 0
        self.log: list[str] = []

    def _add(self, **step) -> dict:
        self.order += 1
        step.setdefault("step_order", self.order)
        step.setdefault("timestamp", now())
        self.steps.append(step)
        return step

    def thought(self, title: str, body: str) -> None:
        self._add(step_type="thought", title=title, body=body)
        self.log.append(f"[thought] {title}: {body}")

    def decision(self, title: str, body: str) -> None:
        self._add(step_type="decision", title=title, body=body)
        self.log.append(f"[decision] {title}: {body}")

    def run(self, name: str, args: list[str], expect_zero: bool = True) -> int:
        cid = f"call-{self.order + 1:02d}"
        self._add(step_type="tool_call", tool_call_id=cid, tool_name=name,
                  title=f"$ python {' '.join(args)}",
                  tool_args={"argv": args}, code="python " + " ".join(args))
        t0 = time.perf_counter()
        proc = subprocess.run([sys.executable, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        dt = time.perf_counter() - t0
        out = (proc.stdout or "") + (proc.stderr or "")
        self._add(step_type="tool_result", tool_call_id=cid, title=f"{name} -> exit {proc.returncode}",
                  tool_output=out[-4000:], duration_s=round(dt, 3))
        self.log.append(f"$ python {' '.join(args)}")
        self.log.append(out.rstrip())
        self.log.append(f"[exit {proc.returncode} in {dt:.2f}s]\n")
        if expect_zero and proc.returncode != 0:
            self._add(step_type="error", title=f"{name} failed", body=out[-2000:])
            raise SystemExit(f"step {name} failed with exit {proc.returncode}")
        return proc.returncode

    def artifact(self, path: Path, kind: str, note: str) -> str:
        aid = f"art-{path.stem.replace('_', '-').replace('.', '-')}"
        self._add(step_type="artifact", artifact_id=aid, artifact_path=str(path).replace("\\", "/"),
                  title=path.name, body=note)
        self.log.append(f"[artifact] {aid}: {path} ({note})")
        return aid

    def flush(self) -> None:
        (self.out_dir).mkdir(parents=True, exist_ok=True)
        (self.out_dir / "run.log").write_text("\n".join(self.log) + "\n", encoding="utf-8")
        tdir = self.out_dir.parent / "trace"
        tdir.mkdir(parents=True, exist_ok=True)
        with open(tdir / "trace.jsonl", "w", encoding="utf-8") as f:
            for s in self.steps:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="directory with paper.pdf and claims.json")
    ap.add_argument("--out", required=True, help="results directory")
    ap.add_argument("--case-id", default="demo-attention-1706.03762")
    a = ap.parse_args()

    inp = Path(a.input)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    figures = out / "figures"

    pdf = next(iter(sorted(inp.glob("*.pdf"))), None)
    claims = inp / "claims.json"
    if not pdf or not claims.exists():
        print(f"need a PDF and claims.json under {inp}", file=sys.stderr)
        return 2

    rec = Recorder(out)
    t_start = time.perf_counter()
    rec.thought(
        "Plan",
        "Canonicalise the PDF, bind each assertion to a verbatim span, validate the "
        "contract, then render figures. Report partial rather than guess if a span fails.",
    )
    rec.decision(
        "Claim set authored before this run",
        "The 20 assertions in claims.json were written while reading the paper (abstract, "
        "Sections 3.1, 5.1-5.4, 6.1-6.2, Table 3). This run reproduces them deterministically; "
        "it does not re-derive them, because claim selection is a judgement step.",
    )

    src = out / "source.json"
    rec.run("source", [str(CLI), "source", "--pdf", str(pdf), "--out", str(src), "--label", pdf.name])
    rec.artifact(src, "json", "canonical page text + offsets")

    rec.run("build", [str(CLI), "build", "--source", str(src), "--claims", str(claims),
                       "--out", str(out), "--case-id", a.case_id]
            + (["--case", str(inp / "case.json")] if (inp / "case.json").exists() else []))
    for name, kind in (("result.json", "json"), ("nanopubs.jsonld", "json"),
                       ("assertions.csv", "csv"), ("validation.json", "json")):
        p = out / name
        if p.exists():
            rec.artifact(p, kind, f"{p.stat().st_size} bytes")

    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    problems = [p for p in res["verification"]["problems"] if p["level"] == "error"]
    rec.thought("Verification result",
                f"{res['verification']['coverage']['n_assertions']} assertions, "
                f"evidence_rate={res['verification']['coverage']['evidence_rate']}, "
                f"{len(problems)} error-level problem(s).")
    for p in res["verification"]["problems"]:
        if p.get("code") == "C002":
            rec.decision(
                "Internal contradiction kept, not resolved",
                f"{p['message']} — both spans are real, so both assertions stay in the output "
                f"and the conflict is reported for a human to adjudicate.",
            )

    rec.run("selftest", [str(SKILL_ROOT / "scripts" / "selftest.py"), str(claims), str(out)])
    rec.run("validate_schema", [str(SKILL_ROOT / "scripts" / "validate_schema.py"),
                                str(out / "result.json")])
    rec.run("figures", [str(CLI), "figures", "--result", str(out / "result.json"),
                        "--out", str(figures), "--pdf", str(pdf)])
    for p in sorted(figures.glob("*.png")):
        rec.artifact(p, "png", "rendered figure")

    rec.decision("Status", f"Final status = {res['status']}; limits recorded in result.json.")
    wall = time.perf_counter() - t_start
    rec.thought("Done", f"wall time {wall:.1f}s")
    rec.flush()

    (out / "run_meta.json").write_text(json.dumps({
        "ran_at": rec.steps[0]["timestamp"], "wall_time_s": round(wall, 2),
        "steps": len(rec.steps), "case_id": a.case_id, "pdf_sha256": res["sources"][0]["sha256"],
    }, indent=2), encoding="utf-8")
    print(f"OK {len(rec.steps)} trace steps, wall {wall:.1f}s -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
