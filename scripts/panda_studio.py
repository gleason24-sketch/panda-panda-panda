#!/usr/bin/env python3
"""Panda Studio: a simple Talk / Preview / Print page on top of the Panda Panda Panda skill.

Run it on the Mac that is on the same network as the printer:

    python3 ~/.panda-panda-panda/scripts/panda_studio.py --printer p1s

It opens a page in your browser. Hit Talk (or type), say what you want, and watch
the part appear in 3D. Ask for changes the same way, drag the sliders if the part
has any, then hit Print. Behind the page, Claude Code does the work with the
panda-panda-panda skill, exactly as if you had typed the request to it yourself.

Pure Python stdlib. Localhost only. Needs the `claude` command (Claude Code) installed
and signed in.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import bambu_cad_preview  # noqa: E402
import bambu_viewer  # noqa: E402

MAX_BODY_BYTES = 65536
MAX_LOG_LINES = 300
MODEL_NAMES = ("model.3mf", "model.stl")
PART_SCRIPT = "part.py"
PARAMS_FILE = "params.json"
SESSION_FILE = ".studio_session.json"

DEFAULT_ALLOWED_TOOLS = (
    "Bash(python3 *),Bash(open *),Bash(bambu *),Bash(bambu-pp-cli *),Bash(cua-driver *),"
    "Bash(ls *),Bash(mkdir *),Bash(cp *),Bash(mv *),Read,Write,Edit,Glob,Grep"
)

STUDIO_RULES = """You are running behind Panda Studio, a simple Talk / Preview / Print page.
The person using it is not a coder and is probably talking, not typing. Use the panda-panda-panda skill for all 3D printing work.

Target printer: {printer}. Current working folder: {workspace}.

How the page works, and what you must do:
1. When asked to design or change something, build it and save the newest version to ./current/model.stl (single color) or ./current/model.3mf (packed, multi color). Overwrite the same file each time; the page shows whatever is there.
2. For functional parts, write the design as ./current/part.py with a function `build(out_path, <name>=<number default>, ...)` that writes an STL to out_path. Give it 3 to 6 friendly keyword parameters with plain names (for example height_mm=180.0, duck_size_mm=45.0, thread_fit_mm=0.3). The page turns those into sliders. Run it to write ./current/model.stl.
3. Always run the skill's printability checks on the newest model before you finish, and fix real problems yourself.
4. NEVER slice-send, open Bambu Studio, or start a print unless the message starts with "PRINT REQUEST". Designing never prints.
5. On a PRINT REQUEST: if ./current/params.json exists, rebuild ./current/part.py with those values first. Then follow the skill's full print workflow for the target printer (pack, inspect, zero-warning slice gate, AMS runway, verify the bed is clear on the camera, send, confirm RUNNING). If anything blocks the print (wrong filament loaded, bed not clear, a warning), stop and say what the person needs to do.
6. Reply in one or two short, friendly, plain-English sentences. No jargon, no file paths, no code. Say what you made and anything the person should know (size, colors, filament to load).
"""


# ---------------------------------------------------------------------------
# Agent job runner
# ---------------------------------------------------------------------------

def _friendly_step(tool: str, tool_input: Dict[str, Any]) -> str:
    """Turn a Claude Code tool call into a short plain-English progress line."""
    if tool == "Bash":
        cmd = str(tool_input.get("command") or "")
        table = (
            ("bambu_preflight", "Checking your printer and loaded filament"),
            ("bambu_spools", "Checking your filament colors"),
            ("bambu_cad_preview", "Checking that it will print cleanly"),
            ("bambu_3mf_pack", "Packing the print file"),
            ("bambu_slice_gate", "Slicing"),
            ("bambu_measurements", "Looking up exact sizes"),
            ("bambu_fit_test", "Making a fit test"),
            ("bambu_guide", "Making an assembly guide"),
            ("bambu_hms", "Reading printer alerts"),
            ("part.py", "Building the shape"),
            ("BambuStudio", "Sending to the printer"),
            ("cua-driver", "Working in Bambu Studio"),
        )
        for needle, label in table:
            if needle in cmd:
                return label
        desc = str(tool_input.get("description") or "").strip()
        return desc[:80] if desc else "Working"
    if tool in ("Write", "Edit"):
        name = Path(str(tool_input.get("file_path") or "")).name
        return "Writing the design" if name.endswith(".py") else "Saving"
    if tool == "Read":
        return "Reading"
    if tool == "Skill":
        return "Loading the 3D printing skill"
    return "Working"


class AgentRunner:
    """Runs one Claude Code request at a time and keeps a plain-English log for the page."""

    def __init__(self, workspace: Path, printer: str, allowed_tools: str, extra_dirs: List[Path]) -> None:
        self.workspace = workspace
        self.printer = printer
        self.allowed_tools = allowed_tools
        self.extra_dirs = [d for d in extra_dirs if d.exists()]
        self.lock = threading.Lock()
        self.proc: Optional[subprocess.Popen] = None
        self.busy = False
        self.kind = ""
        self.log: List[Dict[str, Any]] = []
        self.last_reply = ""
        self.last_error = ""
        self.session_id = self._load_session()

    # -- session persistence -------------------------------------------------
    def _session_path(self) -> Path:
        return self.workspace / SESSION_FILE

    def _load_session(self) -> Optional[str]:
        try:
            return json.loads(self._session_path().read_text(encoding="utf-8")).get("session_id")
        except Exception:
            return None

    def _save_session(self, sid: Optional[str]) -> None:
        self.session_id = sid
        try:
            self._session_path().write_text(json.dumps({"session_id": sid}), encoding="utf-8")
        except OSError:
            pass

    # -- log -----------------------------------------------------------------
    def _add(self, role: str, text: str) -> None:
        text = text.strip()
        if not text:
            return
        with self.lock:
            if role == "step" and self.log and self.log[-1]["role"] == "step" and self.log[-1]["text"] == text:
                return
            self.log.append({"role": role, "text": text, "t": time.time()})
            del self.log[:-MAX_LOG_LINES]

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "busy": self.busy,
                "kind": self.kind,
                "log": list(self.log),
                "reply": self.last_reply,
                "error": self.last_error,
            }

    # -- commands ------------------------------------------------------------
    def build_command(self, prompt: str) -> List[str]:
        override = os.environ.get("PANDA_STUDIO_AGENT_CMD")
        base = shlex.split(override) if override else [shutil.which("claude") or "claude"]
        rules = STUDIO_RULES.format(printer=self.printer, workspace=self.workspace)
        cmd = base + [
            "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
            "--append-system-prompt", rules,
            "--permission-mode", "acceptEdits",
            "--allowedTools", self.allowed_tools,
        ]
        for d in self.extra_dirs:
            cmd += ["--add-dir", str(d)]
        if self.session_id:
            cmd += ["--resume", self.session_id]
        return cmd

    def start(self, prompt: str, kind: str, user_text: str) -> Optional[str]:
        """Start a job in the background. Returns an error string if one is already running."""
        with self.lock:
            if self.busy:
                return "Still working on the last request. Wait for it to finish or hit Stop."
            self.busy = True
            self.kind = kind
            self.last_error = ""
        self._add("you", user_text)
        threading.Thread(target=self._run, args=(prompt,), daemon=True).start()
        return None

    def stop(self) -> None:
        proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()
            self._add("step", "Stopped")

    def _run(self, prompt: str) -> None:
        reply = ""
        try:
            try:
                self.proc = subprocess.Popen(
                    self.build_command(prompt),
                    cwd=str(self.workspace),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
            except FileNotFoundError:
                self.last_error = (
                    "Claude Code is not installed on this computer (the `claude` command was not found)."
                )
                self._add("error", self.last_error)
                return
            assert self.proc.stdout is not None
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                sid = msg.get("session_id")
                if sid and sid != self.session_id:
                    self._save_session(sid)
                mtype = msg.get("type")
                if mtype == "assistant":
                    for block in (msg.get("message") or {}).get("content") or []:
                        if block.get("type") == "tool_use":
                            self._add("step", _friendly_step(str(block.get("name")), block.get("input") or {}))
                elif mtype == "result":
                    reply = str(msg.get("result") or "").strip()
                    if msg.get("is_error"):
                        self.last_error = reply or "Something went wrong."
            self.proc.wait()
            if self.proc.returncode not in (0, None) and not reply:
                err = (self.proc.stderr.read() if self.proc.stderr else "").strip()
                if self.proc.returncode < 0:
                    self.last_error = ""
                else:
                    self.last_error = err[-600:] or f"Claude Code stopped with exit code {self.proc.returncode}."
                    self._add("error", self.last_error)
            if reply:
                self.last_reply = reply
                self._add("claude", reply)
        finally:
            self.proc = None
            with self.lock:
                self.busy = False
                self.kind = ""

    def new_design(self) -> None:
        """Archive the current design and start a fresh conversation."""
        current = self.workspace / "current"
        if current.exists() and any(current.iterdir()):
            archive = self.workspace / "history" / time.strftime("%Y-%m-%d_%H%M%S")
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(archive))
        current.mkdir(parents=True, exist_ok=True)
        self._save_session(None)
        with self.lock:
            self.log = []
            self.last_reply = ""
            self.last_error = ""


# ---------------------------------------------------------------------------
# Model / scene handling
# ---------------------------------------------------------------------------

class SceneCache:
    def __init__(self, workspace: Path, printer: str) -> None:
        self.current = workspace / "current"
        self.current.mkdir(parents=True, exist_ok=True)
        self.printer = printer
        self.lock = threading.Lock()
        self._key: Optional[tuple] = None
        self._payload: Optional[Dict[str, Any]] = None

    def model_path(self) -> Optional[Path]:
        found = [self.current / n for n in MODEL_NAMES if (self.current / n).is_file()]
        return max(found, key=lambda p: p.stat().st_mtime) if found else None

    def script_path(self) -> Optional[Path]:
        p = self.current / PART_SCRIPT
        return p if p.is_file() else None

    def version(self) -> str:
        m = self.model_path()
        return f"{m.name}:{m.stat().st_mtime_ns}" if m else ""

    def params(self) -> List[Dict[str, Any]]:
        sp = self.script_path()
        if not sp:
            return []
        try:
            schema = bambu_viewer.extract_parametric_schema(sp)
        except Exception:
            return []
        saved: Dict[str, Any] = {}
        try:
            saved = json.loads((self.current / PARAMS_FILE).read_text(encoding="utf-8"))
        except Exception:
            pass
        for p in schema:
            if p["name"] in saved:
                p["value"] = saved[p["name"]]
        return schema

    def _inspect(self, model: Path) -> List[Dict[str, Any]]:
        try:
            with tempfile.TemporaryDirectory(prefix="ppp_studio_") as td:
                rcpt = bambu_cad_preview.inspect_cad(
                    model, render_png=False, receipt_path=Path(td) / "r.json", printer=self.printer
                )
            return rcpt.get("findings") or []
        except Exception:
            return []

    def scene(self) -> Dict[str, Any]:
        with self.lock:
            model = self.model_path()
            if model is None:
                return {"empty": True}
            key = (str(model), model.stat().st_mtime_ns)
            if key != self._key:
                mesh = bambu_viewer._pack_scene_buffers(bambu_cad_preview._load_scene(model))
                self._payload = {"empty": False, "mesh": mesh, "findings": self._inspect(model)}
                self._key = key
            payload = dict(self._payload or {})
            payload["params"] = self.params()
            payload["version"] = self.version()
            return payload

    def rebuild(self, values: Dict[str, Any]) -> Optional[str]:
        sp = self.script_path()
        if not sp:
            return "This design has no sliders."
        allowed = {p["name"] for p in self.params()}
        clean = {k: v for k, v in values.items() if k in allowed}
        out = self.current / "model.stl"
        with self.lock:
            ok, err = bambu_viewer.rebuild_parametric_script(sp, clean, out)
            if not ok:
                return err or "Rebuild failed."
            (self.current / PARAMS_FILE).write_text(json.dumps(clean, indent=2), encoding="utf-8")
            stale_3mf = self.current / "model.3mf"
            if stale_3mf.exists():
                stale_3mf.unlink()
        return None


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

def make_server(runner: AgentRunner, scenes: SceneCache, host: str, port: int):
    token = secrets.token_urlsafe(16)
    page = (
        STUDIO_HTML.replace("__PPP_TOKEN__", json.dumps(token))
        .replace("__PPP_PRINTER__", json.dumps(scenes.printer.upper()))
        .encode("utf-8")
    )

    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _local(self) -> bool:
            hostname = (self.headers.get("Host") or "").strip().lower().split(":", 1)[0]
            return hostname in ("127.0.0.1", "localhost", "")

        def _json(self, code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if not self._local():
                return self._json(403, {"error": "forbidden"})
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path == "/api/state":
                snap = runner.snapshot()
                snap["version"] = scenes.version()
                return self._json(200, snap)
            if self.path == "/api/scene":
                try:
                    return self._json(200, scenes.scene())
                except Exception as exc:  # broken mesh mid-write, etc.
                    return self._json(500, {"error": f"Could not load the model: {exc}"})
            return self._json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._local():
                return self._json(403, {"error": "forbidden"})
            if (self.headers.get("X-PPP-Token") or "") != token:
                return self._json(403, {"error": "bad token"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._json(400, {"error": "bad length"})
            if length < 0 or length > MAX_BODY_BYTES:
                return self._json(413, {"error": "too big"})
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8") if length else "{}")
            except json.JSONDecodeError:
                return self._json(400, {"error": "bad json"})
            if not isinstance(body, dict):
                return self._json(400, {"error": "bad json"})

            if self.path == "/api/ask":
                text = str(body.get("text") or "").strip()
                if not text:
                    return self._json(400, {"error": "Say or type what you want first."})
                if text.upper().startswith("PRINT REQUEST"):
                    text = text[len("PRINT REQUEST"):].lstrip(" :")
                prompt = text
                if (scenes.current / PARAMS_FILE).is_file():
                    prompt += (
                        "\n\n(Note from Panda Studio: the person moved the sliders. Their current values are in "
                        "./current/params.json. Keep them unless this request changes them.)"
                    )
                err = runner.start(prompt, "design", text)
                return self._json(409 if err else 200, {"error": err} if err else {"ok": True})

            if self.path == "/api/print":
                if body.get("confirm") is not True:
                    return self._json(400, {"error": "Print needs a confirmation."})
                if scenes.model_path() is None:
                    return self._json(400, {"error": "There is nothing to print yet."})
                prompt = (
                    "PRINT REQUEST: Print the current design on the "
                    f"{scenes.printer.upper()} now, following the panda-panda-panda print workflow."
                )
                err = runner.start(prompt, "print", "Print it")
                return self._json(409 if err else 200, {"error": err} if err else {"ok": True})

            if self.path == "/api/rebuild":
                values = body.get("values")
                if not isinstance(values, dict):
                    return self._json(400, {"error": "bad values"})
                if runner.snapshot()["busy"]:
                    return self._json(409, {"error": "Claude is still working on this design."})
                err = scenes.rebuild(values)
                return self._json(400 if err else 200, {"error": err} if err else {"ok": True})

            if self.path == "/api/stop":
                runner.stop()
                return self._json(200, {"ok": True})

            if self.path == "/api/new":
                if runner.snapshot()["busy"]:
                    return self._json(409, {"error": "Stop the current request first."})
                runner.new_design()
                return self._json(200, {"ok": True})

            return self._json(404, {"error": "not found"})

    import socketserver

    class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    return Server((host, port), Handler)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

STUDIO_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Panda Studio</title>
<style>
  :root { --bg:#0f1115; --panel:#171a21; --line:#262b35; --text:#eef1f6; --muted:#8a93a3;
          --accent:#ffb020; --go:#2fd27a; --warn:#ffcc66; --fail:#ff6b6b; }
  * { box-sizing:border-box; }
  html, body { margin:0; height:100%; background:var(--bg); color:var(--text);
               font:15px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  .app { display:grid; grid-template-columns: 1fr 380px; height:100vh; }
  .stage { position:relative; background:radial-gradient(circle at 50% 40%, #1d222c, #0f1115 70%); }
  canvas { width:100%; height:100%; display:block; cursor:grab; }
  .empty { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center;
           color:var(--muted); text-align:center; pointer-events:none; padding:24px; }
  .empty b { color:var(--text); font-size:22px; display:block; margin-bottom:8px; }
  .size { position:absolute; left:16px; bottom:16px; background:rgba(0,0,0,.45); padding:6px 10px;
          border-radius:8px; font-size:13px; color:var(--muted); }
  .working { position:absolute; left:16px; top:16px; background:rgba(0,0,0,.55); padding:8px 12px;
             border-radius:8px; font-size:14px; display:none; }
  .working .dot { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--accent);
                  margin-right:8px; animation:pulse 1s infinite; }
  @keyframes pulse { 50% { opacity:.25; } }
  .side { background:var(--panel); border-left:1px solid var(--line); display:flex; flex-direction:column; min-height:0; }
  .head { padding:14px 16px; border-bottom:1px solid var(--line); display:flex; align-items:center; justify-content:space-between; }
  .head h1 { font-size:17px; margin:0; }
  .head small { color:var(--muted); }
  .chat { flex:1; min-height:150px; overflow:auto; padding:12px 16px; display:flex; flex-direction:column; gap:8px; }
  .msg { padding:9px 12px; border-radius:12px; max-width:92%; white-space:pre-wrap; }
  .you { align-self:flex-end; background:#2a3140; }
  .claude { align-self:flex-start; background:#1f2a22; border:1px solid #2d4a36; }
  .step { align-self:flex-start; color:var(--muted); font-size:13px; padding:0 4px; }
  .error { align-self:flex-start; background:#3a1f22; border:1px solid #6b2b31; }
  .tip { color:var(--muted); font-size:13px; }
  .card { border-top:1px solid var(--line); padding:12px 16px; max-height:30vh; overflow:auto; flex:none; }
  .card h2 { font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); margin:0 0 8px; }
  .param { margin:8px 0; }
  .param .row { display:flex; justify-content:space-between; font-size:13px; }
  .param input[type=range] { width:100%; }
  .heads { font-size:13px; }
  .heads div { margin:4px 0; }
  .heads .fail { color:var(--fail); }
  .heads .warn { color:var(--warn); }
  .ask { border-top:1px solid var(--line); padding:12px 16px; display:flex; flex-direction:column; gap:10px; }
  .row2 { display:flex; gap:8px; }
  textarea { flex:1; resize:none; height:60px; background:#0f1218; color:var(--text); border:1px solid var(--line);
             border-radius:10px; padding:8px 10px; font:inherit; }
  button { font:inherit; border:0; border-radius:12px; cursor:pointer; color:#111; font-weight:600; }
  button:disabled { opacity:.4; cursor:not-allowed; }
  .talk { background:var(--accent); width:64px; flex:none; font-size:24px; }
  .talk.live { background:var(--fail); color:#fff; animation:pulse 1s infinite; }
  .send { background:#3a4457; color:var(--text); padding:0 14px; }
  .print { background:var(--go); padding:14px; font-size:18px; }
  .ghost { background:transparent; color:var(--muted); border:1px solid var(--line); padding:6px 10px; font-weight:500; font-size:13px; }
  @media (max-width: 900px) { .app { grid-template-columns:1fr; grid-template-rows: 50vh 1fr; } .side { border-left:0; } }
</style>
</head>
<body>
<div class="app">
  <div class="stage">
    <canvas id="gl"></canvas>
    <div class="empty" id="empty"><b>What do you want to make?</b>Hit the mic and describe it.<br>For example: "a paper towel holder with a removable duck on top that screws on with threads."</div>
    <div class="working" id="working"><span class="dot"></span><span id="workingText">Working</span></div>
    <div class="size" id="size" style="display:none"></div>
  </div>
  <div class="side">
    <div class="head">
      <div><h1>Panda Studio</h1><small id="printerName"></small></div>
      <button class="ghost" id="newBtn" onclick="newDesign()">New design</button>
    </div>
    <div class="chat" id="chat"><div class="tip">Talk or type below. Ask for changes the same way ("make the duck bigger"). Drag the part to spin it.</div></div>
    <div class="card" id="paramsCard" style="display:none"><h2>Adjust</h2><div id="params"></div><div class="tip" id="paramStatus"></div></div>
    <div class="card" id="headsCard" style="display:none"><h2>Heads up</h2><div class="heads" id="heads"></div></div>
    <div class="ask">
      <div class="row2">
        <button class="talk" id="talk" title="Talk">&#127908;</button>
        <textarea id="text" placeholder="Describe what you want, or a change..."></textarea>
        <button class="send" id="send" onclick="ask()">Send</button>
      </div>
      <div class="row2">
        <button class="print" id="print" style="flex:1" onclick="printIt()" disabled>Print it</button>
        <button class="ghost" id="stop" onclick="stopIt()" style="display:none">Stop</button>
      </div>
    </div>
  </div>
</div>
<script>
const TOKEN = __PPP_TOKEN__;
const PRINTER = __PPP_PRINTER__;
document.getElementById('printerName').textContent = 'Printer: ' + PRINTER;

async function post(path, body) {
  const res = await fetch(path, { method:'POST', headers:{'Content-Type':'application/json','X-PPP-Token':TOKEN}, body:JSON.stringify(body||{}) });
  let data = {}; try { data = await res.json(); } catch (e) {}
  if (!res.ok) throw new Error(data.error || 'Something went wrong.');
  return data;
}

// ---------- voice ----------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const talkBtn = document.getElementById('talk');
const textBox = document.getElementById('text');
let rec = null, live = false, finalText = '';
if (!SR) { talkBtn.style.display = 'none'; }
else {
  rec = new SR(); rec.continuous = true; rec.interimResults = true; rec.lang = 'en-US';
  rec.onresult = (e) => {
    let interim = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      if (e.results[i].isFinal) finalText += e.results[i][0].transcript + ' ';
      else interim += e.results[i][0].transcript;
    }
    textBox.value = (finalText + interim).trim();
  };
  rec.onend = () => { const was = live; setLive(false); if (was && textBox.value.trim()) ask(); };
  rec.onerror = () => setLive(false);
  talkBtn.onclick = () => {
    if (live) { rec.stop(); return; }
    finalText = ''; textBox.value = ''; setLive(true);
    try { rec.start(); } catch (e) { setLive(false); }
  };
}
function setLive(v) { live = v; talkBtn.classList.toggle('live', v); talkBtn.title = v ? 'Tap to stop and send' : 'Talk'; }
textBox.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); } });

// ---------- actions ----------
async function ask() {
  const text = textBox.value.trim(); if (!text) return;
  try { await post('/api/ask', {text}); textBox.value = ''; finalText = ''; poll(true); }
  catch (e) { addLocal('error', e.message); }
}
async function printIt() {
  let msg = 'Print this on your ' + PRINTER + ' now?\n\nMake sure the build plate is empty and the filament it asked for is loaded.';
  if (hasFail) msg += '\n\nThere are problems flagged under Heads up. Claude will fix them or stop before printing.';
  const ok = confirm(msg);
  if (!ok) return;
  try { await post('/api/print', {confirm:true}); poll(true); } catch (e) { addLocal('error', e.message); }
}
async function stopIt() { try { await post('/api/stop'); } catch (e) {} }
async function newDesign() {
  if (!confirm('Start a new design? The current one is saved in your history folder.')) return;
  try { await post('/api/new'); lastVersion = null; clearMesh(); poll(true); } catch (e) { addLocal('error', e.message); }
}
let localMsgs = [];
function addLocal(role, text) { localMsgs.push({role, text}); renderChat(lastLog); }

// ---------- chat + polling ----------
let lastLog = [], lastVersion = null, busy = false;
function renderChat(log) {
  const el = document.getElementById('chat');
  const grew = String(log.length + localMsgs.length) !== el.dataset.n;
  el.dataset.n = String(log.length + localMsgs.length);
  el.textContent = '';
  if (!log.length && !localMsgs.length) {
    const tip = document.createElement('div'); tip.className = 'tip';
    tip.textContent = 'Talk or type below. Ask for changes the same way ("make the duck bigger"). Drag the part to spin it.';
    el.appendChild(tip);
  }
  log.concat(localMsgs).forEach(m => {
    const d = document.createElement('div'); d.className = 'msg ' + m.role; d.textContent = m.text; el.appendChild(d);
  });
  if (grew) el.scrollTop = el.scrollHeight;
}
let pollTimer = null;
async function poll(soon) {
  clearTimeout(pollTimer);
  try {
    const s = await (await fetch('/api/state')).json();
    if (JSON.stringify(s.log) !== JSON.stringify(lastLog)) { lastLog = s.log; localMsgs = []; renderChat(lastLog); }
    busy = s.busy;
    document.getElementById('working').style.display = busy ? 'block' : 'none';
    const steps = s.log.filter(m => m.role === 'step');
    document.getElementById('workingText').textContent =
      (s.kind === 'print' ? 'Printing: ' : '') + (steps.length ? steps[steps.length-1].text : 'Thinking');
    document.getElementById('send').disabled = busy;
    document.getElementById('newBtn').disabled = busy;
    document.getElementById('stop').style.display = busy ? 'block' : 'none';
    document.getElementById('print').disabled = busy || !s.version;
    if (s.version !== lastVersion) { lastVersion = s.version; if (s.version) loadScene(); else clearMesh(); }
  } catch (e) {}
  pollTimer = setTimeout(poll, busy || soon ? 1000 : 3000);
}

// ---------- 3D ----------
const canvas = document.getElementById('gl');
const gl = canvas.getContext('webgl2', { antialias:true });
const VS = `#version 300 es
in vec3 aPos; in vec3 aNrm; in vec3 aCol; uniform mat4 uMVP;
out vec3 vNrm; out vec3 vCol;
void main(){ vNrm=aNrm; vCol=aCol; gl_Position=uMVP*vec4(aPos,1.0); }`;
const FS = `#version 300 es
precision highp float; in vec3 vNrm; in vec3 vCol; out vec4 frag;
void main(){ vec3 n=normalize(vNrm); if(!gl_FrontFacing) n=-n;
  vec3 L1=normalize(vec3(0.45,-0.6,0.72)), L2=normalize(vec3(-0.55,0.45,0.35));
  float d=0.34+0.56*max(dot(n,L1),0.0)+0.18*max(dot(n,L2),0.0); frag=vec4(vCol*d,1.0); }`;
let prog = null;
if (gl) {
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
  prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog);
}
let vao = null, bufs = [], count = 0, center = [0,0,0], radius = 20;
let yaw = -0.66, pitch = 0.42, dist = 60, spin = true;
const b64 = s => { const b = atob(s), o = new Uint8Array(b.length); for (let i=0;i<b.length;i++) o[i]=b.charCodeAt(i); return o; };
function clearMesh() { count = 0; document.getElementById('empty').style.display = 'flex'; document.getElementById('size').style.display = 'none';
  document.getElementById('paramsCard').style.display = 'none'; document.getElementById('headsCard').style.display = 'none'; draw(); }
async function loadScene() {
  let data; try { data = await (await fetch('/api/scene')).json(); } catch (e) { return; }
  if (!data || data.empty || !data.mesh) { clearMesh(); return; }
  const m = data.mesh, first = !vao;
  center = [0,1,2].map(i => (m.bounds_min[i] + m.bounds_max[i]) / 2);
  const dx = m.bounds_max[0]-m.bounds_min[0], dy = m.bounds_max[1]-m.bounds_min[1], dz = m.bounds_max[2]-m.bounds_min[2];
  radius = Math.max(Math.hypot(dx,dy,dz)/2, 1); if (first) dist = radius * 2.8;
  if (gl) {
    if (vao) gl.deleteVertexArray(vao); bufs.forEach(b => gl.deleteBuffer(b)); bufs = [];
    vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    const bind = (name, arr, size, type, norm) => { const loc = gl.getAttribLocation(prog, name); const b = gl.createBuffer(); bufs.push(b);
      gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, size, type, norm, 0, 0); };
    bind('aPos', new Float32Array(b64(m.positions_f32_b64).buffer), 3, gl.FLOAT, false);
    bind('aNrm', new Float32Array(b64(m.normals_f32_b64).buffer), 3, gl.FLOAT, false);
    bind('aCol', b64(m.colors_u8_b64), 3, gl.UNSIGNED_BYTE, true);
    gl.bindVertexArray(null); count = m.vertex_count;
  }
  document.getElementById('empty').style.display = 'none';
  const sz = document.getElementById('size'); sz.style.display = 'block';
  sz.textContent = `${dx.toFixed(0)} x ${dy.toFixed(0)} x ${dz.toFixed(0)} mm`;
  renderParams(data.params || []); renderHeads(data.findings || []);
}
function renderHeads(findings) {
  const real = findings.filter(f => f.severity === 'fail' || f.severity === 'warn');
  hasFail = real.some(f => f.severity === 'fail');
  const card = document.getElementById('headsCard'), box = document.getElementById('heads');
  box.textContent = ''; card.style.display = real.length ? 'block' : 'none';
  real.slice(0, 6).forEach(f => { const d = document.createElement('div'); d.className = f.severity;
    d.textContent = (f.severity === 'fail' ? 'Fix: ' : 'Note: ') + (f.plain || f.label); box.appendChild(d); });
}
let values = {}, rebuildTimer = null, hasFail = false;
function renderParams(schema) {
  const card = document.getElementById('paramsCard'), box = document.getElementById('params');
  box.textContent = ''; values = {};
  const sliders = schema.filter(p => p.kind === 'int' || p.kind === 'float' || p.kind === 'bool');
  card.style.display = sliders.length ? 'block' : 'none';
  sliders.forEach(p => {
    const v = (p.value !== undefined) ? p.value : p.default; values[p.name] = v;
    const wrap = document.createElement('div'); wrap.className = 'param';
    const row = document.createElement('div'); row.className = 'row';
    const name = document.createElement('span'); name.textContent = p.name.replace(/_mm$/, '').replace(/_/g, ' ');
    const val = document.createElement('span'); val.textContent = p.kind === 'bool' ? (v ? 'on' : 'off') : (v + (p.name.endsWith('_mm') ? ' mm' : ''));
    row.appendChild(name); row.appendChild(val); wrap.appendChild(row);
    const inp = document.createElement('input');
    if (p.kind === 'bool') { inp.type = 'checkbox'; inp.checked = !!v;
      inp.onchange = () => { values[p.name] = inp.checked; val.textContent = inp.checked ? 'on' : 'off'; queueRebuild(); }; }
    else { inp.type = 'range'; inp.min = p.min; inp.max = p.max; inp.step = p.step; inp.value = v;
      inp.oninput = () => { val.textContent = inp.value + (p.name.endsWith('_mm') ? ' mm' : ''); };
      inp.onchange = () => { values[p.name] = p.kind === 'int' ? parseInt(inp.value, 10) : parseFloat(inp.value); queueRebuild(); }; }
    wrap.appendChild(inp); box.appendChild(wrap);
  });
}
function queueRebuild() {
  clearTimeout(rebuildTimer);
  rebuildTimer = setTimeout(async () => {
    const st = document.getElementById('paramStatus'); st.textContent = 'Updating...';
    try { await post('/api/rebuild', {values}); st.textContent = ''; poll(true); } catch (e) { st.textContent = e.message; }
  }, 250);
}
function mul(a,b){const o=new Float32Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++)o[c*4+r]=a[r]*b[c*4]+a[4+r]*b[c*4+1]+a[8+r]*b[c*4+2]+a[12+r]*b[c*4+3];return o;}
function persp(f,a,n,fa){const t=1/Math.tan(f/2),nf=1/(n-fa);return new Float32Array([t/a,0,0,0,0,t,0,0,0,0,(fa+n)*nf,-1,0,0,2*fa*n*nf,0]);}
function look(e,t,u){const s=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]],N=v=>{const l=Math.hypot(...v)||1;return v.map(x=>x/l)},
  X=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],D=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const z=N(s(e,t)),x=N(X(u,z)),y=X(z,x);return new Float32Array([x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-D(x,e),-D(y,e),-D(z,e),1]);}
function draw() {
  if (!gl) return;
  const dpr = window.devicePixelRatio || 1, w = Math.floor(canvas.clientWidth*dpr), h = Math.floor(canvas.clientHeight*dpr);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  gl.viewport(0,0,w,h); gl.enable(gl.DEPTH_TEST); gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  if (!vao || !count) return;
  const eye = [center[0]+dist*Math.cos(pitch)*Math.sin(yaw), center[1]-dist*Math.cos(pitch)*Math.cos(yaw), center[2]+dist*Math.sin(pitch)];
  const mvp = mul(persp(0.75, w/Math.max(h,1), Math.max(0.1, dist*0.01), dist*20), look(eye, center, [0,0,1]));
  gl.useProgram(prog); gl.uniformMatrix4fv(gl.getUniformLocation(prog,'uMVP'), false, mvp);
  gl.bindVertexArray(vao); gl.drawArrays(gl.TRIANGLES, 0, count);
}
let drag = false, lx = 0, ly = 0;
canvas.addEventListener('pointerdown', e => { drag = true; spin = false; lx = e.clientX; ly = e.clientY; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener('pointerup', () => drag = false);
canvas.addEventListener('pointermove', e => { if (!drag) return; yaw += (e.clientX-lx)*0.01; pitch = Math.max(-1.5, Math.min(1.5, pitch+(e.clientY-ly)*0.01)); lx=e.clientX; ly=e.clientY; });
canvas.addEventListener('wheel', e => { e.preventDefault(); dist = Math.max(radius*0.6, Math.min(radius*12, dist*(1+e.deltaY*0.0012))); }, {passive:false});
canvas.addEventListener('dblclick', () => { spin = true; });
(function loop(){ if (spin) yaw += 0.004; draw(); requestAnimationFrame(loop); })();

poll(true);
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Panda Studio: Talk / Preview / Print page for Panda Panda Panda.")
    parser.add_argument("--printer", default=os.environ.get("PANDA_PRINTER", "p1s"),
                        help="Printer model key (p1s, p2s, x1c, a1, ...). Default p1s or $PANDA_PRINTER.")
    parser.add_argument("--workspace", default=os.environ.get("PANDA_STUDIO_HOME", str(Path.home() / "PandaStudio")),
                        help="Folder where designs are kept. Default ~/PandaStudio.")
    parser.add_argument("--port", type=int, default=8765, help="Local port (default 8765).")
    parser.add_argument("--no-open", action="store_true", help="Do not open the browser automatically.")
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).expanduser().resolve()
    (workspace / "current").mkdir(parents=True, exist_ok=True)
    ppp_home = Path(os.environ.get("PPP_HOME", str(Path.home() / ".panda-panda-panda")))
    skill_dir = Path.home() / ".claude" / "skills" / "panda-panda-panda"

    if not os.environ.get("PANDA_STUDIO_AGENT_CMD") and not shutil.which("claude"):
        print("Heads up: the `claude` command (Claude Code) was not found. Install and sign in to Claude Code first:")
        print("  https://docs.claude.com/en/docs/claude-code/setup")

    runner = AgentRunner(
        workspace,
        args.printer.lower(),
        os.environ.get("PANDA_STUDIO_ALLOWED_TOOLS", DEFAULT_ALLOWED_TOOLS),
        [ppp_home, skill_dir],
    )
    scenes = SceneCache(workspace, args.printer.lower())
    server = make_server(runner, scenes, "127.0.0.1", args.port)
    url = f"http://localhost:{server.server_address[1]}/"
    print(f"Panda Studio is running at {url}  (designs saved in {workspace})")
    print("Press Ctrl+C to quit.")
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runner.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
