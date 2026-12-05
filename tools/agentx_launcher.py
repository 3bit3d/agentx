"""Open AgentX like a desktop app.

Run with pythonw (no console window): starts the AgentX server in the background if it is not running yet, waits
until it answers, then opens AgentX in its own app window (Chrome, no tabs or address bar).

    pythonw tools/agentx_launcher.py            start if needed, open the window
    pythonw tools/agentx_launcher.py --no-open  start if needed only (for starting with Windows)
    pythonw tools/agentx_launcher.py --stop     stop the background server

The server keeps running after the window is closed, so schedules, reminders and page watches go on working.
Its output goes to data/logs/server.log.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST, PORT = "127.0.0.1", int(os.environ.get("AGENTX_PORT", "8787"))
URL = f"http://{HOST}:{PORT}/"
PID_FILE = ROOT / "data" / "agentx.pid"
LOG_FILE = ROOT / "data" / "logs" / "server.log"


def message(text: str, error: bool = True) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "AgentX", 0x10 if error else 0x40)
    else:
        print(text, file=sys.stderr)


def running() -> bool:
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def python_exe() -> Path:
    """The project's Python; on Windows the window-less pythonw, so no console window stays open."""
    if sys.platform == "win32":
        names, scripts = ("pythonw.exe", "python.exe"), ROOT / ".venv" / "Scripts"
    else:
        names, scripts = ("python",), ROOT / ".venv" / "bin"
    return next((scripts / n for n in names if (scripts / n).is_file()), Path(sys.executable))


def start_server() -> None:
    if not (ROOT / "frontend" / "dist" / "index.html").is_file() or not (ROOT / ".venv").is_dir():
        message("AgentX chưa được cài xong. Chạy start.bat một lần để cài đặt, sau đó dùng biểu tượng AgentX.")
        sys.exit(1)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > 5 * 1024 * 1024:  # keep one old log, not a growing one
        LOG_FILE.replace(LOG_FILE.with_suffix(".old.log"))
    log = open(LOG_FILE, "a", encoding="utf-8")
    log.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} start ====\n")
    log.flush()
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.Popen([str(python_exe()), "-m", "agentx"], cwd=ROOT / "backend", stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT, creationflags=flags, env=env, close_fds=True,
                            start_new_session=sys.platform != "win32")
    PID_FILE.write_text(str(proc.pid), encoding="ascii")
    for _ in range(120):  # up to 60 s: the first start after an update runs database migrations
        if running():
            return
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    message(f"AgentX không khởi động được. Xem nhật ký tại:\n{LOG_FILE}")
    sys.exit(1)


def stop_server() -> None:
    if not PID_FILE.exists():
        return
    pid = PID_FILE.read_text(encoding="ascii").strip()
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        subprocess.run(["kill", pid], capture_output=True)
    PID_FILE.unlink(missing_ok=True)


def browser() -> str | None:
    """Google Chrome, or another Chromium browser that is not Edge (the owner does not want Microsoft's browser).
    Without one, AgentX opens in the default browser as a normal tab."""
    if sys.platform == "win32":
        for rel in (r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe",
                    r"Chromium\Application\chrome.exe"):
            for root in filter(None, (os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))):
                if (Path(root) / rel).is_file():
                    return str(Path(root) / rel)
    for name in ("google-chrome", "google-chrome-stable", "brave-browser", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def open_window() -> None:
    exe = browser()
    if not exe:
        import webbrowser
        webbrowser.open(URL)
        return
    flags = subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
    subprocess.Popen([exe, f"--app={URL}", "--window-size=1440,900"], creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv: list[str]) -> None:
    if "--stop" in argv:
        stop_server()
        return
    if not running():
        start_server()
    if "--no-open" not in argv:
        open_window()


if __name__ == "__main__":
    main(sys.argv[1:])
