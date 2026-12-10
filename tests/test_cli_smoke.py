import json
import os
import subprocess
import sys
from pathlib import Path


def test_cli_build_smoke(tmp_path: Path):
    # Use a tiny local config with a file://-like local source served via python's http? 
    # Simpler: build using a config that points to a local path is not supported, so run builder directly.
    SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
    env = os.environ.copy()
    env["PYTHONPATH"] = SRC + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

    # create a minimal sources config pointing to a data URL is not supported; instead invoke builder via -c
    # We'll use a local http server.
    list_dir = tmp_path / "lists"
    list_dir.mkdir()
    (list_dir / "a.txt").write_text("! Title: A\n||a.example.com^\n||b.example.com^\n", encoding="utf-8")
    (list_dir / "b.txt").write_text("! Title: B\n||b.example.com^\n||c.example.com^\n", encoding="utf-8")

    # start simple server
    import http.server, threading, functools
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(list_dir))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        cfg = tmp_path / "sources.yaml"
        cfg.write_text(
            f"""
version: 1
sources:
  - id: a
    name: A
    url: http://127.0.0.1:{port}/a.txt
    kind: abp
    category: ads
  - id: b
    name: B
    url: http://127.0.0.1:{port}/b.txt
    kind: abp
    category: ads
""",
            encoding="utf-8",
        )
        out = tmp_path / "out" / "filter.txt"
        report = tmp_path / "out" / "report.json"
        cmd = [sys.executable, "-m", "wildfire", "build", "-c", str(cfg), "-o", str(out), "-r", str(report), "--json"]
        # run as module by making 'wildfire' package available via PYTHONPATH shim
        # easier: run a small script
        code = r"""
import sys, os, types, asyncio, json
SRC = os.environ['PYTHONPATH'].split(os.pathsep)[0]
pkg = types.ModuleType('wildfire'); pkg.__path__=[SRC]; sys.modules['wildfire']=pkg
pipe = types.ModuleType('wildfire.pipeline'); pipe.__path__=[os.path.join(SRC,'pipeline')]; sys.modules['wildfire.pipeline']=pipe
from wildfire.builder import build
res = asyncio.run(build(config_path=sys.argv[1], out_path=sys.argv[2], report_path=sys.argv[3], cache_dir=sys.argv[4]))
print(json.dumps(res))
"""
        proc = subprocess.run(
            [sys.executable, "-c", code, str(cfg), str(out), str(report), str(tmp_path / "cache")],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        assert res["unique_rules"] == 3
        assert res["duplicates_removed"] == 1
        assert out.exists()
        rep = json.loads(report.read_text())
        assert rep["dedupe"]["unique_rules"] == 3
    finally:
        srv.shutdown()
