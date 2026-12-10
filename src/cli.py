from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys


def _ensure_package() -> None:
    """Allow running from source (`python src/cli.py`) without installation."""
    if __package__ in {None, ""}:
        src_dir = os.path.dirname(os.path.abspath(__file__))
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        # alias 'src' modules as 'wildfire' package
        import types

        if "wildfire" not in sys.modules:
            pkg = types.ModuleType("wildfire")
            pkg.__path__ = [src_dir]  # type: ignore[attr-defined]
            sys.modules["wildfire"] = pkg
            pipe = types.ModuleType("wildfire.pipeline")
            pipe.__path__ = [os.path.join(src_dir, "pipeline")]  # type: ignore[attr-defined]
            sys.modules["wildfire.pipeline"] = pipe
        # rebind this module's globals so relative imports resolve when executed as script
        globals()["__package__"] = "wildfire"


_ensure_package()

from .builder import build  # noqa: E402
import subprocess
from pathlib import Path


def _cmd_build(args: argparse.Namespace) -> int:
    try:
        result = asyncio.run(
            build(
                config_path=args.config,
                out_path=args.out,
                report_path=args.report,
                cache_dir=args.cache_dir,
                refresh=args.refresh,
                concurrency=args.concurrency,
                timeout=args.timeout,
                title=args.title,
                homepage=args.homepage,
                provenance_out_path=args.provenance_out,
            )
        )
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    # Optional verification against real uBO engine (P1).
    verify = None
    if args.verify:
        verify = {"ok": True, "engine": args.ubo_module, "corpus": str(args.verify_requests)}
        out_dir = Path("dist/ubo-verify")
        out_dir.mkdir(parents=True, exist_ok=True)
        parse_out = out_dir / "parse.json"
        cmd = ["node", "tests/ubo/parse_check.mjs", "--list", str(args.out), "--out", str(parse_out), "--ubo-module", args.ubo_module]
        verify["parse_cmd"] = cmd
        proc = subprocess.run(cmd, capture_output=True, text=True)
        verify["parse_returncode"] = proc.returncode
        verify["parse_stdout"] = proc.stdout[-4000:]
        verify["parse_stderr"] = proc.stderr[-4000:]
        if proc.returncode != 0:
            verify["ok"] = False
        if args.verify_diff and proc.returncode == 0:
            diff_out = out_dir / "diff.json"
            baseline = ",".join(result.get("baseline_cache_files", []))
            dcmd = [
                "node", "tests/ubo/diff_check.mjs",
                "--baseline", baseline,
                "--candidate", str(args.out),
                "--requests", str(args.verify_requests),
                "--out", str(diff_out),
                "--ubo-module", args.ubo_module,
            ]
            verify["diff_cmd"] = dcmd
            dproc = subprocess.run(dcmd, capture_output=True, text=True)
            verify["diff_returncode"] = dproc.returncode
            verify["diff_stdout"] = dproc.stdout[-4000:]
            verify["diff_stderr"] = dproc.stderr[-4000:]
            if dproc.returncode != 0:
                verify["ok"] = False
        result["verification"] = verify
        # Persist verification summary into report for reproducibility.
        try:
            report_path = Path(args.report)
            if report_path.exists():
                report = json.loads(report_path.read_text(encoding="utf-8"))
                report["verification"] = verify
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Built {result['out']}")
        print(f"  sources:            {result['sources']}")
        print(f"  parsed:             {result['total_parsed']}")
        print(f"  unique rules:       {result['unique_rules']}")
        print(f"  duplicates removed: {result['duplicates_removed']}")
        if "directives_preserved" in result:
            print(f"  directives kept:    {result['directives_preserved']}")
        print(f"  report:             {result['report']}")
        if result.get("provenance"):
            print(f"  provenance:         {result['provenance']}")
        if verify:
            print(f"  verify (uBO):       {'PASS' if verify.get('ok') else 'FAIL'}")
        if result.get("index"):
            print("  sections:")
            for _key, info in result["index"].items():
                print(f"    - {info.get('title', _key)}: {info.get('count', 0)}")
    return 0 if not verify or verify.get("ok") else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wildfire",
        description="Build optimized uBlock Origin filter lists from 3p sources.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="Fetch sources and build the merged filter list")
    b.add_argument("--config", "-c", default="sources.yaml", help="Path to sources manifest")
    b.add_argument("--out", "-o", default="dist/filter.txt", help="Output filter list path")
    b.add_argument("--report", "-r", default="dist/report.json", help="Output JSON report path")
    b.add_argument("--cache-dir", default=".cache/wildfire", help="Fetch cache directory")
    b.add_argument("--refresh", action="store_true", help="Ignore cache and refetch")
    b.add_argument("--concurrency", type=int, default=6, help="Max concurrent fetches")
    b.add_argument("--timeout", type=float, default=30.0, help="Per-request timeout (seconds)")
    b.add_argument("--title", default="Wildfire Optimized Filter List", help="List title")
    b.add_argument("--homepage", default="", help="Homepage URL for list header")
    b.add_argument("--json", action="store_true", help="Print result as JSON")
    b.add_argument("--provenance-out", default=None, help="Optional JSONL path with per-kept-rule provenance (type,text,key,origin_sources,category)")
    b.add_argument("--verify", action="store_true", help="Run real uBO parse/load check via tests/ubo harness (requires npm install in tests/ubo)")
    b.add_argument("--verify-diff", action="store_true", help="Also run differential network decision check vs cached source baselines (requires --verify)")
    b.add_argument("--verify-requests", default="tests/ubo/corpus/requests.jsonl", help="Request corpus JSONL for diff verification")
    b.add_argument("--ubo-module", default="@gorhill/ubo-core", help="uBO engine module for verification (default: @gorhill/ubo-core)")
    b.set_defaults(func=_cmd_build)

    args = parser.parse_args(argv)
    return args.func(args)


def app() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    app()
