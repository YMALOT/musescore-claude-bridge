"""Run a separate MuseScore test instance on a virtual display (Linux).

Lets Claude run the live checks without touching the user's desktop session
(DECISIONS.md D23, D24). The instance gets:
  - its own throwaway home (~/.cache/claude-score-live/home): settings,
    plugins and session files there, never in the real ~/.config etc.;
  - its own X display (Xvfb :87), so no window shows on the desktop;
  - its own bridge port (8775), so it can run next to a normal MuseScore
    with the bridge on 8765. The repo's plugin is installed there with
    that port, and the real token file is copied so the server can talk
    to it.
Plugins can't be started from the command line and exec points don't
work (D23), so the harness binds the plugin to Ctrl+Shift+F12 and presses
it with xdotool after clicking the score; when the shortcut doesn't fire
(it didn't on 4.7.7), it clicks Plugins > MuseScore Bridge. Then it closes the bridge window,
which would otherwise block notation actions such as "tie" (D23).

Approach adapted from tskovlund/mcp-score scripts/musescore_harness.py
(MIT License, Copyright (c) 2026 Thomas Skovlund Hansen): throwaway home,
first-launch preferences, shortcut binding, Escape + click + shortcut.

Usage (repo root):
    server/.venv/bin/python tests/live/harness.py start [score]
    server/.venv/bin/python tests/live/harness.py stop
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m11.py [args]
`run` starts the instance on the default fixture, runs the check with
MUSESCORE_BRIDGE_PORT=8775, and stops the instance.
Options for start and run: --score FILE, and --parts to create and open
every part, then go back to the main score's tab.
To run beside another instance (two sessions at once), set
MUSESCORE_LIVE_BASE, MUSESCORE_LIVE_DISPLAY and MUSESCORE_LIVE_PORT.
Needs: xvfb, xdotool, the MuseScore AppImage in ~/Applications.
"""

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BASE = Path(os.environ.get("MUSESCORE_LIVE_BASE") or Path.home() / ".cache" / "claude-score-live")
HOME = BASE / "home"
STATE = BASE / "state.json"
DISPLAY = os.environ.get("MUSESCORE_LIVE_DISPLAY", ":87")
PORT = int(os.environ.get("MUSESCORE_LIVE_PORT", "8775"))
DEFAULT_SCORE = REPO / "tests" / "fixtures" / "m5_e2e.musicxml"
PLUGIN_PATH = "musescore-bridge/musescore-bridge.qml"
SHORTCUT = "Ctrl+Shift+F12"
# 4.5+ code forms of a plugin action (mcp-score harness); 4.6/4.7 use action://.
ACTION_CODES = (f"action://extensions/v1/{PLUGIN_PATH}?action=main",
                f"musescore://extensions/v1/{PLUGIN_PATH}?action=main")
PLUGIN_URI = f"musescore://extensions/v1/{PLUGIN_PATH}"
# Keeps the first-launch wizard and "What's new" dialog away (mcp-score).
INI = """[application]
hasCompletedFirstLaunchSetup=true
welcomeDialogShowOnStartup=false
welcomeDialogLastShownVersion=99.0.0
"""
SCORE_CLICK = (700, 400)
# Menu positions in the 1600x1000 Xvfb screen (MuseScore window at 0,0).
PLUGINS_MENU = (287, 13)
BRIDGE_ITEM = (322, 82)
PARTS_BUTTON = (537, 47)
PARTS_OPEN_ALL = (672, 660)
MAIN_TAB = (325, 121)  # left end of the first tab, away from its close button


def log(msg: str) -> None:
    print(f"[harness] {msg}", flush=True)


def appimage() -> Path:
    env = os.environ.get("MUSESCORE_APPIMAGE")
    if env:
        return Path(env)
    found = sorted((Path.home() / "Applications").glob("MuseScore-Studio-4.*.AppImage"))
    if not found:
        sys.exit("no MuseScore AppImage in ~/Applications (set MUSESCORE_APPIMAGE)")
    return found[-1]


def seed() -> None:
    """Write the throwaway home: settings, plugin (port PORT), shortcut, token."""
    cfg = HOME / ".config" / "MuseScore"
    data = HOME / ".local" / "share" / "MuseScore" / "MuseScore4"
    plugins = HOME / "Documents" / "MuseScore4" / "Plugins" / "musescore-bridge"
    for d in (cfg, data / "extensions", plugins, HOME / ".musescore-bridge"):
        d.mkdir(parents=True, exist_ok=True)
    (cfg / "MuseScore4.ini").write_text(INI)

    qml = (REPO / "plugin" / "musescore-bridge.qml").read_text(encoding="utf-8")
    port_line = "readonly property int serverPort: 8765"
    if port_line not in qml:
        sys.exit("plugin: serverPort line not found; update harness.py")
    qml = qml.replace(port_line, f"readonly property int serverPort: {PORT}")
    # No category: the bridge then sits directly in the Plugins menu, since
    # submenus don't open on a bare Xvfb display (no window manager).
    qml = qml.replace('    categoryCode: "composing-arranging-tools"\n', "")
    (plugins / "musescore-bridge.qml").write_text(qml, encoding="utf-8")

    (data / "extensions" / "config.json").write_text(
        json.dumps([{"uri": PLUGIN_URI, "actions": [{"code": "main", "exec_point": "manually"}]}]))
    sc = "".join(f"  <SC>\n    <key>{c}</key>\n    <seq>{SHORTCUT}</seq>\n  </SC>\n" for c in ACTION_CODES)
    (data / "shortcuts.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<Shortcuts>\n{sc}</Shortcuts>\n')
    # A session left by a killed run puts MuseScore in recovery mode (D23).
    shutil.rmtree(data / "session", ignore_errors=True)

    # Same token as the real server, so check scripts work unchanged.
    sys.path.insert(0, str(REPO / "server" / "src"))
    from musescore_bridge.token import ensure_token
    (HOME / ".musescore-bridge" / "token").write_text(ensure_token())


def port_open() -> bool:
    return f":{PORT} " in subprocess.run(["ss", "-ltn"], capture_output=True, text=True).stdout


def xdo(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["xdotool", *args], env={**os.environ, "DISPLAY": DISPLAY},
                          capture_output=True, text=True, check=check)


def read_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def start(score: Path) -> None:
    if alive(read_state().get("musescore")):
        sys.exit("test instance already running; run 'stop' first")
    if port_open():
        sys.exit(f"port {PORT} is already in use")
    seed()
    BASE.mkdir(parents=True, exist_ok=True)
    out = open(BASE / "musescore.log", "wb")

    xvfb = subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", "1600x1000x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    sock = Path(f"/tmp/.X11-unix/X{DISPLAY.lstrip(':')}")
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.2)
    else:
        xvfb.kill()
        sys.exit(f"Xvfb did not come up on {DISPLAY}")

    env = {**os.environ, "HOME": str(HOME), "DISPLAY": DISPLAY, "QT_QPA_PLATFORM": "xcb"}
    for k in ("WAYLAND_DISPLAY", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        env.pop(k, None)
    ms = subprocess.Popen([str(appimage()), str(score.resolve())], env=env, stdout=out, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL, start_new_session=True)
    STATE.write_text(json.dumps({"xvfb": xvfb.pid, "musescore": ms.pid}))
    log(f"MuseScore starting on {DISPLAY} with {score.name} (home {HOME})")

    window = None
    for _ in range(60):
        time.sleep(1)
        if ms.poll() is not None:
            stop()
            sys.exit(f"MuseScore exited during startup; see {BASE / 'musescore.log'}")
        found = xdo("search", "--name", "MuseScore", check=False).stdout.split()
        if found:
            window = found[-1]
            break
    if not window:
        stop()
        sys.exit("no MuseScore window appeared")
    time.sleep(8)  # let the score load

    for attempt in range(1, 4):
        xdo("windowfocus", "--sync", window, check=False)
        xdo("key", "--clearmodifiers", "Escape", check=False)
        time.sleep(1.5)
        xdo("mousemove", str(SCORE_CLICK[0]), str(SCORE_CLICK[1]), "click", "1", check=False)
        xdo("key", "--clearmodifiers", "ctrl+shift+F12", check=False)
        time.sleep(2)
        if not port_open():
            # The shortcut is bound (the menu shows it) but doesn't fire on
            # Xvfb; click Plugins > MuseScore Bridge instead (window at 0,0).
            xdo("mousemove", *map(str, PLUGINS_MENU), "click", "1", check=False)
            time.sleep(1.5)
            xdo("mousemove", *map(str, BRIDGE_ITEM), "click", "1", check=False)
        for _ in range(15):
            time.sleep(1)
            if port_open():
                break
        if port_open():
            break
        log(f"bridge not up after shortcut (attempt {attempt})")
    if not port_open():
        if not os.environ.get("MUSESCORE_LIVE_KEEP"):
            stop()
        sys.exit(f"the bridge did not start; see {BASE / 'musescore.log'} and {HOME}/.local/share/MuseScore/MuseScore4/logs")

    time.sleep(1)
    os.environ["MUSESCORE_BRIDGE_PORT"] = str(PORT)
    sys.path.insert(0, str(REPO / "server" / "src"))
    from musescore_bridge.client import BridgeClient

    async def ready():
        c = BridgeClient(port=PORT)
        ping = await c.request("ping")
        await c.request("closeWindow")
        await asyncio.sleep(1)
        await c.request("ping")
        return ping

    ping = asyncio.run(ready())
    log(f"bridge ready on port {PORT}: MuseScore {ping['musescore_version']}, plugin {ping['plugin_version']}, "
        f"score {ping['score_name']!r}; bridge window closed")


def open_parts() -> None:
    for (x, y), wait in ((PARTS_BUTTON, 3), (PARTS_OPEN_ALL, 4), (MAIN_TAB, 2)):
        xdo("mousemove", str(x), str(y), "click", "1", check=False)
        time.sleep(wait)
    log("parts opened, main score in front")


def stop() -> None:
    st = read_state()
    for key in ("musescore", "xvfb"):
        pid = st.get(key)
        if alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
            for _ in range(30):
                if not alive(pid):
                    break
                time.sleep(0.5)
            if alive(pid):
                os.killpg(pid, signal.SIGKILL)
    STATE.unlink(missing_ok=True)
    log("test instance stopped")


def run_check(script: str, args: list[str], score: Path, parts: bool) -> int:
    start(score)
    try:
        if parts:
            open_parts()
        env = {**os.environ, "MUSESCORE_BRIDGE_PORT": str(PORT)}
        return subprocess.run([sys.executable, script, *args], env=env, cwd=REPO).returncode
    finally:
        stop()


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("start", "stop", "run"):
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    parts = "--parts" in args
    if parts:
        args.remove("--parts")
    score = DEFAULT_SCORE
    if "--score" in args:
        at = args.index("--score")
        score = Path(args[at + 1])
        del args[at:at + 2]
    if cmd == "start":
        start(Path(args[0]) if args else score)
        if parts:
            open_parts()
    elif cmd == "stop":
        stop()
    else:
        if not args:
            sys.exit("run needs a check script")
        sys.exit(run_check(args[0], args[1:], score, parts))


if __name__ == "__main__":
    main()
