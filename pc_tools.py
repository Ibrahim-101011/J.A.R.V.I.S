import ctypes
import os
import sqlite3
import subprocess
import webbrowser
from ctypes import cast, POINTER
from pathlib import Path
import cv2
import mss
import psutil
import pyperclip
import screen_brightness_control as sbc
from comtypes import CLSCTX_ALL
from PIL import Image
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

# ---------------- Memory Database (SQLite) ----------------
DB_PATH = Path(__file__).parent / "jarvis_memory.db"

def _init_memory_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memory (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

_init_memory_db()

def remember_fact(key: str, value: str) -> str:
    """Saves or updates a personal fact, reminder, or note in persistent long-term memory."""
    clean_key = key.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO memory (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP
            """,
            (clean_key, value.strip()),
        )
    return f"Saved to memory: '{clean_key}' = '{value.strip()}'."

def recall_facts(query: str = "") -> str:
    """Recalls saved facts from long-term memory. Pass a keyword to filter, or leave empty to list all."""
    with sqlite3.connect(DB_PATH) as conn:
        if query.strip():
            like_q = f"%{query.strip().lower()}%"
            rows = conn.execute(
                "SELECT key, value FROM memory WHERE key LIKE ? OR LOWER(value) LIKE ? ORDER BY updated_at DESC",
                (like_q, like_q),
            ).fetchall()
        else:
            rows = conn.execute("SELECT key, value FROM memory ORDER BY updated_at DESC").fetchall()

    if not rows:
        return "No matching memories found."
    return "Stored memories: " + "; ".join(f"{k}: {v}" for k, v in rows)

def forget_fact(key: str) -> str:
    """Deletes a specific fact from long-term memory by its key."""
    clean_key = key.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("DELETE FROM memory WHERE key = ?", (clean_key,))
    if cur.rowcount > 0:
        return f"Forgot memory '{clean_key}'."
    return f"No memory found with key '{clean_key}'."

# ---------------- Developer Workflow Tools ----------------
PROJECTS_DIR = Path.home() / "OneDrive" / "Documents" / "Projects"

def open_project_workspace(project_name: str = "") -> str:
    """Opens VS Code to a project folder inside Documents/Projects (or current J.A.R.V.I.S folder if empty)."""
    target = PROJECTS_DIR / project_name.strip() if project_name.strip() else Path(__file__).parent
    if not target.exists():
        # Fall back to searching by case-insensitive folder name
        if PROJECTS_DIR.exists():
            for p in PROJECTS_DIR.iterdir():
                if p.is_dir() and project_name.strip().lower() in p.name.lower():
                    target = p
                    break
    if not target.exists():
        return f"Could not find project folder '{project_name}' inside {PROJECTS_DIR}."
    try:
        subprocess.Popen(["code", str(target)], shell=True)
        return f"Opened VS Code workspace at {target.name}."
    except Exception as e:
        return f"Failed to open workspace: {str(e)}"

def check_git_status(project_path: str = "") -> str:
    """Checks the Git branch and status of the current project folder (or a specified path)."""
    target = Path(project_path.strip()) if project_path.strip() else Path(__file__).parent
    if not target.exists():
        return f"Directory '{target}' does not exist."
    try:
        result = subprocess.run(
            ["git", "status", "-sb"],
            cwd=str(target),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return f"Git error: {result.stderr.strip() or 'Not a git repository.'}"
        output = result.stdout.strip()
        return f"Git status for {target.name}:\n{output[:1000]}"
    except Exception as e:
        return f"Could not check git status: {str(e)}"

# ---------------- PC Control Tools ----------------
APP_MAP = {
    "vscode": "code",
    "chrome": "chrome",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "terminal": "wt.exe",
    "explorer": "explorer.exe",
}

CLOSE_APP_MAP = {
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "chrome": "chrome.exe",
    "vscode": "Code.exe",
}

def _get_volume_interface():
    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))

def open_application(app_name: str) -> str:
    """Opens a Windows application by name. Supported: vscode, chrome, notepad, calculator, terminal, explorer."""
    target = APP_MAP.get(app_name.lower().strip())
    if not target:
        return f"Application '{app_name}' is not in the safe allowlist."
    try:
        subprocess.Popen(target, shell=True)
        return f"Successfully launched {app_name}."
    except Exception as e:
        return f"Failed to launch {app_name}: {str(e)}"

def close_application(app_name: str) -> str:
    """Closes a supported Windows application by name. Supported: notepad, calculator, chrome, vscode."""
    target = CLOSE_APP_MAP.get(app_name.lower().strip())
    if not target:
        return f"Closing '{app_name}' is not permitted in the safe allowlist."
    closed = 0
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] and proc.info["name"].lower() == target.lower():
                proc.terminate()
                closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if closed > 0:
        return f"Closed {app_name} ({closed} process(es) terminated)."
    return f"{app_name} does not appear to be running."

def set_system_volume(level: int) -> str:
    """Sets the Windows master speaker volume to a percentage between 0 and 100."""
    level = max(0, min(100, int(level)))
    try:
        volume = _get_volume_interface()
        volume.SetMasterVolumeLevelScalar(level / 100.0, None)
        return f"System volume set to {level}%."
    except Exception as e:
        return f"Could not adjust volume: {str(e)}"

def toggle_mute(mute: bool) -> str:
    """Mutes (True) or unmutes (False) the Windows master speakers."""
    try:
        volume = _get_volume_interface()
        volume.SetMute(1 if mute else 0, None)
        return "System audio muted." if mute else "System audio unmuted."
    except Exception as e:
        return f"Could not change mute state: {str(e)}"

def set_screen_brightness(level: int) -> str:
    """Sets the laptop screen brightness to a percentage between 0 and 100."""
    level = max(0, min(100, int(level)))
    try:
        sbc.set_brightness(level)
        return f"Screen brightness set to {level}%."
    except Exception as e:
        return f"Could not adjust brightness: {str(e)}"

def media_control(action: str) -> str:
    """Controls system media playback. Supported actions: play_pause, next, previous."""
    vk_map = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}
    vk_code = vk_map.get(action.lower().strip())
    if not vk_code:
        return "Unsupported media action. Use: play_pause, next, or previous."
    try:
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)
        return f"Executed media command: {action}."
    except Exception as e:
        return f"Media control failed: {str(e)}"

def read_clipboard() -> str:
    """Reads and returns the current text copied to the Windows clipboard."""
    try:
        text = pyperclip.paste()
        if not text:
            return "The clipboard is currently empty."
        return f"Clipboard content (up to 1000 chars): {text[:1000]}"
    except Exception as e:
        return f"Could not read clipboard: {str(e)}"

def lock_workstation() -> str:
    """Locks the Windows PC immediately."""
    try:
        ctypes.windll.user32.LockWorkStation()
        return "Workstation locked."
    except Exception as e:
        return f"Failed to lock workstation: {str(e)}"

def get_system_diagnostics() -> str:
    """Checks current CPU usage, RAM usage, and battery percentage of the PC."""
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory().percent
    battery = psutil.sensors_battery()
    if battery:
        status = "Plugged in" if battery.power_plugged else "On battery"
        bat_str = f"{battery.percent}% ({status})"
    else:
        bat_str = "Desktop / Unknown"
    return f"CPU Load: {cpu}%, RAM Usage: {ram}%, Battery: {bat_str}."

def search_web(query: str) -> str:
    """Opens the default browser and searches Google for the specified query."""
    url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
    webbrowser.open(url)
    return f"Opened browser search for: {query}"

# ---------------- Vision Helpers ----------------
def capture_screen() -> Image.Image:
    """Captures the primary monitor and returns it as a PIL Image."""
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        raw = sct.grab(monitor)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

def capture_webcam() -> Image.Image | None:
    """Captures a single frame from the default webcam and returns it as a PIL Image."""
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        return None
    for _ in range(5):
        cap.read()
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

# Export all tools for Gemini
ALL_TOOLS = [
    remember_fact,
    recall_facts,
    forget_fact,
    open_project_workspace,
    check_git_status,
    open_application,
    close_application,
    set_system_volume,
    toggle_mute,
    set_screen_brightness,
    media_control,
    read_clipboard,
    lock_workstation,
    get_system_diagnostics,
    search_web,
]