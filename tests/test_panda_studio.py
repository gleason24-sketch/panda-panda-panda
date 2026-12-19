"""Tests for Panda Studio (scripts/panda_studio.py) using a stand-in agent instead of Claude Code."""

import json
import sys
import textwrap
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import panda_studio  # noqa: E402

FAKE_AGENT = textwrap.dedent(
    '''
    import json, struct, sys
    from pathlib import Path
    args = sys.argv[1:]
    prompt = args[args.index("-p") + 1]
    print(json.dumps({"type": "system", "subtype": "init", "session_id": "s-1"}), flush=True)
    cur = Path("current"); cur.mkdir(exist_ok=True)
    if not prompt.startswith("PRINT REQUEST"):
        (cur / "part.py").write_text(
            "import struct\\n"
            "def build(out_path, size_mm=20.0):\\n"
            "    s = float(size_mm)\\n"
            "    v = [(0,0,0),(s,0,0),(s,s,0),(0,s,0),(0,0,s),(s,0,s),(s,s,s),(0,s,s)]\\n"
            "    f = [(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]\\n"
            "    with open(out_path, 'wb') as h:\\n"
            "        h.write(b'\\\\0' * 80); h.write(struct.pack('<I', len(f)))\\n"
            "        for a, b, c in f:\\n"
            "            h.write(struct.pack('<3f', 0, 0, 0))\\n"
            "            for i in (a, b, c): h.write(struct.pack('<3f', *v[i]))\\n"
            "            h.write(b'\\\\0\\\\0')\\n"
        )
        sys.path.insert(0, str(cur)); import part; part.build(str(cur / "model.stl"))
        print(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "python3 bambu_cad_preview.py inspect x"}}]}}), flush=True)
    print(json.dumps({"type": "result", "result": "Done: " + prompt[:20], "is_error": False}), flush=True)
    '''
)


def _request(url, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-PPP-Token"] = token
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.status, json.loads(res.read() or b"{}") if res.headers.get_content_type() == "application/json" else res.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _wait_idle(base):
    for _ in range(200):
        _, st = _request(base + "api/state")
        if not st["busy"]:
            return st
        time.sleep(0.05)
    raise AssertionError("agent never finished")


def test_friendly_steps():
    assert panda_studio._friendly_step("Bash", {"command": "python3 x/bambu_slice_gate.py slice"}) == "Slicing"
    assert panda_studio._friendly_step("Write", {"file_path": "/a/current/part.py"}) == "Writing the design"
    assert panda_studio._friendly_step("Bash", {"command": "echo hi", "description": "Say hi"}) == "Say hi"


def test_command_includes_rules_and_resume(tmp_path, monkeypatch):
    monkeypatch.delenv("PANDA_STUDIO_AGENT_CMD", raising=False)
    runner = panda_studio.AgentRunner(tmp_path, "p1s", "Read", [tmp_path])
    runner.session_id = "abc"
    cmd = runner.build_command("make a hook")
    assert cmd[cmd.index("-p") + 1] == "make a hook"
    assert "stream-json" in cmd and "--append-system-prompt" in cmd
    assert "p1s" in cmd[cmd.index("--append-system-prompt") + 1]
    assert cmd[cmd.index("--resume") + 1] == "abc"


def test_design_slider_and_print_flow(tmp_path, monkeypatch):
    agent = tmp_path / "fake_agent.py"
    agent.write_text(FAKE_AGENT)
    monkeypatch.setenv("PANDA_STUDIO_AGENT_CMD", f"{sys.executable} {agent}")
    ws = tmp_path / "ws"
    (ws / "current").mkdir(parents=True)
    runner = panda_studio.AgentRunner(ws, "p1s", "Read", [])
    scenes = panda_studio.SceneCache(ws, "p1s")
    server = panda_studio.make_server(runner, scenes, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        _, page = _request(base)
        token = page.split("const TOKEN = ")[1].split(";")[0].strip('"')

        # POSTs need the page token
        assert _request(base + "api/ask", {"text": "hi"})[0] == 403
        # Printing before anything exists is refused
        assert _request(base + "api/print", {"confirm": True}, token)[0] == 400

        assert _request(base + "api/ask", {"text": "a 20 mm cube"}, token)[0] == 200
        st = _wait_idle(base)
        assert st["reply"].startswith("Done: a 20 mm cube")
        assert any(m["role"] == "step" for m in st["log"])
        assert st["version"].startswith("model.stl")
        assert json.loads((ws / panda_studio.SESSION_FILE).read_text())["session_id"] == "s-1"

        _, scene = _request(base + "api/scene")
        assert scene["mesh"]["triangle_count"] == 12
        assert scene["params"][0]["name"] == "size_mm"

        # Slider rebuild writes a bigger cube and remembers the value
        assert _request(base + "api/rebuild", {"values": {"size_mm": 40.0, "evil": 1}}, token)[0] == 200
        _, scene = _request(base + "api/scene")
        assert abs(scene["mesh"]["bounds_max"][0] - 40.0) < 1e-3
        assert json.loads((ws / "current" / panda_studio.PARAMS_FILE).read_text()) == {"size_mm": 40.0}

        # Print needs an explicit confirmation, then runs as a PRINT REQUEST
        assert _request(base + "api/print", {}, token)[0] == 400
        assert _request(base + "api/print", {"confirm": True}, token)[0] == 200
        st = _wait_idle(base)
        assert st["reply"].startswith("Done: PRINT REQUEST")

        # New design archives the old one
        assert _request(base + "api/new", {}, token)[0] == 200
        assert not any((ws / "current").iterdir())
        assert any((ws / "history").iterdir())
    finally:
        server.shutdown()
        server.server_close()
