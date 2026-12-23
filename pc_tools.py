import ctypes
import subprocess
import tempfile
import webbrowser
from ctypes import cast, POINTER
import cv2
import mss
import psutil
import pyperclip
import screen_brightness_control as sbc
from comtypes import CLSCTX_ALL
from PIL import Image
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

# Safe allowlist of Windows applications to open
APP_MAP = {
    "vscode": "code",
    "chrome": "chrome",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "terminal": "wt.exe",
    "explorer": "explorer.exe",
}

# Safe allowlist of process names that Jarvis is allowed to close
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
    vk_map = {
        "play_pause": 0xB3,
        "next": 0xB0,
        "previous": 0xB1,
    }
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

# --- Vision helpers (called by jarvis.py when you ask about your screen or camera) ---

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
    # Warm up the sensor for a couple frames so exposure settles
    for _ in range(5):
        cap.read()
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb_frame)

# Export all function-calling tools for Gemini
ALL_TOOLS = [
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