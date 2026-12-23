import subprocess
import webbrowser
from ctypes import cast, POINTER
import psutil
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

# Safe allowlist of Windows applications
APP_MAP = {
    "vscode": "code",
    "chrome": "chrome",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "terminal": "wt.exe",
    "explorer": "explorer.exe",
}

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

def set_system_volume(level: int) -> str:
    """Sets the Windows master speaker volume to a percentage between 0 and 100."""
    level = max(0, min(100, int(level)))
    try:
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        volume.SetMasterVolumeLevelScalar(level / 100.0, None)
        return f"System volume set to {level}%."
    except Exception as e:
        return f"Could not adjust volume: {str(e)}"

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

# Export all tools for Gemini
ALL_TOOLS = [open_application, set_system_volume, get_system_diagnostics, search_web]