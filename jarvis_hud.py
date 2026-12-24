import asyncio
import io
import math
import os
import queue
import tempfile
import threading
import wave
from datetime import datetime
import tkinter as tk
import customtkinter as ctk
import edge_tts
import numpy as np
import psutil
import pygame
import sounddevice as sd
import speech_recognition as sr
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pc_tools import ALL_TOOLS, capture_screen, capture_webcam

# Auto-load GEMINI_API_KEY from .env file
load_dotenv()

if not os.environ.get("GEMINI_API_KEY"):
    raise ValueError("GEMINI_API_KEY not found. Add GEMINI_API_KEY=your_key to a .env file.")

client = genai.Client()

SYSTEM_PROMPT = """
You are J.A.R.V.I.S., a sharp, composed, and efficient personal AI assistant running on Windows.
Keep spoken responses concise (1-3 sentences max) unless asked for a detailed explanation.
Use your PC control, developer workflow (open_project_workspace, check_git_status), and persistent memory tools (remember_fact, recall_facts, forget_fact) whenever appropriate.
When an image from the user's screen or webcam is attached, analyze it directly and answer their question concisely.
"""

chat = client.chats.create(
    model="gemini-3.5-flash-lite",
    config=types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=ALL_TOOLS,
        temperature=0.4,
    ),
)

pygame.mixer.init()

SCREEN_KEYWORDS = ["my screen", "this screen", "what's on screen", "look at this", "this error", "read screen", "screenshot"]
CAMERA_KEYWORDS = ["my camera", "webcam", "what am i holding", "look at me", "see me", "in my hand"]
WAKE_WORDS = ["jarvis", "hey jarvis", "ok jarvis", "okay jarvis"]

SAMPLE_RATE = 16000
BLOCK_DURATION = 0.1
SILENCE_THRESHOLD = 400
SILENCE_TIMEOUT = 1.2
MAX_RECORD_SECONDS = 12
WAIT_FOR_SPEECH_TIMEOUT = 6.0

# ---------------- Color Palette ----------------
BG_DARK = "#050911"
PANEL_BG = "#08101c"
BORDER_CYAN = "#1b7a94"
GLOW_CYAN = "#22d3ee"
DIM_CYAN = "#0e3f52"
AMBER = "#f5b041"
TEXT_MAIN = "#d8f3fc"
TEXT_DIM = "#5d8fa1"


def record_until_silence(
    sample_rate: int = SAMPLE_RATE,
    threshold: int = SILENCE_THRESHOLD,
    silence_timeout: float = SILENCE_TIMEOUT,
    max_duration: float = MAX_RECORD_SECONDS,
    wait_timeout: float = WAIT_FOR_SPEECH_TIMEOUT,
    stop_event: threading.Event | None = None,
) -> np.ndarray | None:
    block_size = int(sample_rate * BLOCK_DURATION)
    frames = []
    speech_started = False
    silent_blocks = 0
    total_blocks = 0
    max_silent_blocks = int(silence_timeout / BLOCK_DURATION)
    max_total_blocks = int(max_duration / BLOCK_DURATION)
    max_wait_blocks = int(wait_timeout / BLOCK_DURATION)

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size) as stream:
        while total_blocks < max_total_blocks:
            if stop_event and stop_event.is_set():
                return None
            chunk, _ = stream.read(block_size)
            total_blocks += 1
            peak = int(np.max(np.abs(chunk)))

            if not speech_started:
                if peak > threshold:
                    speech_started = True
                    frames.append(chunk.copy())
                    silent_blocks = 0
                elif total_blocks >= max_wait_blocks:
                    return None
            else:
                frames.append(chunk.copy())
                if peak < threshold:
                    silent_blocks += 1
                    if silent_blocks >= max_silent_blocks:
                        break
                else:
                    silent_blocks = 0

    if not frames:
        return None
    return np.concatenate(frames, axis=0)


def transcribe_audio(audio_data: np.ndarray, sample_rate: int = SAMPLE_RATE) -> str:
    recognizer = sr.Recognizer()
    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_data.tobytes())
    wav_buffer.seek(0)

    try:
        with sr.AudioFile(wav_buffer) as source:
            audio = recognizer.record(source)
        return recognizer.recognize_google(audio).strip()
    except sr.UnknownValueError:
        return ""
    except Exception:
        return ""


def extract_command_after_wake(transcript: str) -> tuple[bool, str]:
    lower = transcript.lower()
    for wake in sorted(WAKE_WORDS, key=len, reverse=True):
        if wake in lower:
            idx = lower.index(wake) + len(wake)
            remainder = transcript[idx:].strip(" ,.!?")
            return True, remainder
    return False, ""


async def _tts_speak(text: str):
    voice = "en-GB-RyanNeural"
    communicate = edge_tts.Communicate(text, voice, rate="+5%")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as fp:
        temp_path = fp.name
    await communicate.save(temp_path)
    pygame.mixer.music.load(temp_path)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        await asyncio.sleep(0.05)
    pygame.mixer.music.unload()
    os.remove(temp_path)


def speak_blocking(text: str):
    asyncio.run(_tts_speak(text))


# ---------------- Sci-Fi Arc Reactor Canvas ----------------
class ArcReactorCanvas(tk.Canvas):
    def __init__(self, master, **kwargs):
        super().__init__(master, bg=BG_DARK, highlightthickness=0, **kwargs)
        self.angle = 0.0
        self.pulse = 0.0
        self.status_text = "ONLINE"
        self.status_color = GLOW_CYAN
        self.speed_mult = 1.0
        self._animate()

    def set_state(self, text: str, color: str, speed: float = 1.0):
        self.status_text = text
        self.status_color = color
        self.speed_mult = speed

    def _animate(self):
        self.delete("all")
        w = max(self.winfo_width(), 320)
        h = max(self.winfo_height(), 320)
        cx, cy = w / 2, h / 2 - 14
        base_r = min(w, h) * 0.34

        self.angle = (self.angle + 1.2 * self.speed_mult) % 360
        self.pulse = (self.pulse + 0.08 * self.speed_mult) % (2 * math.pi)
        glow_shift = math.sin(self.pulse) * 4

        # 1. Outer dotted tick ring
        tick_r = base_r * 1.18
        for i in range(60):
            ang = math.radians(i * 6 + self.angle * 0.3)
            x1 = cx + math.cos(ang) * (tick_r - 3)
            y1 = cy + math.sin(ang) * (tick_r - 3)
            x2 = cx + math.cos(ang) * (tick_r + (6 if i % 5 == 0 else 2))
            y2 = cy + math.sin(ang) * (tick_r + (6 if i % 5 == 0 else 2))
            col = GLOW_CYAN if i % 5 == 0 else DIM_CYAN
            self.create_line(x1, y1, x2, y2, fill=col, width=2 if i % 5 == 0 else 1)

        # 2. Outer amber/cyan segmented arcs
        r1 = base_r * 1.04
        for start_offset in (0, 120, 240):
            self.create_arc(
                cx - r1, cy - r1, cx + r1, cy + r1,
                start=start_offset + self.angle * 0.6, extent=65,
                style="arc", outline=AMBER, width=3,
            )
            self.create_arc(
                cx - r1, cy - r1, cx + r1, cy + r1,
                start=start_offset + 72 + self.angle * 0.6, extent=38,
                style="arc", outline=GLOW_CYAN, width=2,
            )

        # 3. Counter-rotating thick cyan segments
        r2 = base_r * 0.86
        for i in range(8):
            self.create_arc(
                cx - r2, cy - r2, cx + r2, cy + r2,
                start=i * 45 - self.angle * 1.1, extent=28,
                style="arc", outline="#0ea5b7", width=10,
            )

        # 4. Inner thin wireframe ring
        r3 = base_r * 0.68
        self.create_oval(cx - r3, cy - r3, cx + r3, cy + r3, outline=DIM_CYAN, width=2)

        # 5. Rotating Hexagon Lattice
        hex_r = base_r * 0.62 + glow_shift * 0.5
        pts = []
        for i in range(6):
            ang = math.radians(i * 60 + self.angle * 0.8)
            pts.append((cx + math.cos(ang) * hex_r, cy + math.sin(ang) * hex_r))
        flat = [coord for p in pts for coord in p]
        self.create_polygon(flat, outline=GLOW_CYAN, fill="", width=2)

        # Opposite inner triangle
        tri_pts = []
        for i in range(3):
            ang = math.radians(i * 120 - self.angle * 1.4)
            tri_pts.append((cx + math.cos(ang) * (hex_r * 0.78), cy + math.sin(ang) * (hex_r * 0.78)))
        self.create_polygon([c for p in tri_pts for c in p], outline="#67e8f9", fill="", width=1)

        # 6. Pulsing Central Reactor Core
        core_r = base_r * 0.30 + glow_shift
        self.create_oval(cx - core_r, cy - core_r, cx + core_r, cy + core_r, fill="#0b4f6c", outline=GLOW_CYAN, width=2)
        inner_r = core_r * 0.65
        self.create_oval(cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r, fill="#22d3ee", outline="")
        hot_r = core_r * 0.34
        self.create_oval(cx - hot_r, cy - hot_r, cx + hot_r, cy + hot_r, fill="#e0faff", outline="")

        # 7. Status label below reactor
        self.create_text(
            cx, cy + base_r * 1.40,
            text=self.status_text,
            fill=self.status_color,
            font=("Consolas", 13, "bold"),
        )

        self.after(35, self._animate)


# ---------------- Main HUD Window ----------------
class JarvisHUD(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")

        self.title("J.A.R.V.I.S.")
        self.geometry("1200x720")
        self.minsize(1020, 620)
        self.configure(fg_color=BG_DARK)

        self.ui_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.busy_lock = threading.Lock()
        self.wake_enabled = True

        self._build_ui()
        self._poll_ui_queue()
        self._update_telemetry()

        # Keybindings matching the HUD footer
        self.bind("<Tab>", lambda _e: self._on_manual_listen())
        self.bind("<Control-q>", lambda _e: self._on_close())

        threading.Thread(target=self._startup_greet, daemon=True).start()
        threading.Thread(target=self._wake_loop, daemon=True).start()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _make_panel(self, parent, title: str):
        frame = ctk.CTkFrame(parent, fg_color=PANEL_BG, border_color=BORDER_CYAN, border_width=1, corner_radius=4)
        header = ctk.CTkLabel(
            frame,
            text=title,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=GLOW_CYAN,
        )
        header.pack(anchor="w", padx=12, pady=(8, 4))
        sep = tk.Frame(frame, bg=DIM_CYAN, height=1)
        sep.pack(fill="x", padx=10, pady=(0, 8))
        return frame

    def _build_ui(self):
        # 1. Top Header
        header = ctk.CTkFrame(self, fg_color=BG_DARK, height=62)
        header.pack(fill="x", padx=18, pady=(10, 4))
        header.pack_propagate(False)

        ctk.CTkLabel(
            header,
            text="J . A . R . V . I . S .",
            font=ctk.CTkFont(family="Consolas", size=24, weight="bold"),
            text_color=GLOW_CYAN,
        ).pack(pady=(6, 0))
        ctk.CTkLabel(
            header,
            text="JUST A RATHER VERY INTELLIGENT SYSTEM",
            font=ctk.CTkFont(family="Consolas", size=9),
            text_color=TEXT_DIM,
        ).pack()

        # 2. Main 3-Column Grid
        body = ctk.CTkFrame(self, fg_color=BG_DARK)
        body.pack(fill="both", expand=True, padx=18, pady=6)
        body.grid_columnconfigure(0, weight=0, minsize=270)
        body.grid_columnconfigure(1, weight=1)
        body.grid_columnconfigure(2, weight=0, minsize=310)
        body.grid_rowconfigure(0, weight=1)

        # ---- LEFT COLUMN ----
        left_col = ctk.CTkFrame(body, fg_color=BG_DARK)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        # SYSTEM Panel
        sys_panel = self._make_panel(left_col, "SYSTEM")
        sys_panel.pack(fill="x", pady=(0, 10))

        self.cpu_val, self.cpu_bar = self._make_amber_bar(sys_panel, "CPU")
        self.mem_val, self.mem_bar = self._make_amber_bar(sys_panel, "MEM")
        self.pwr_val, self.pwr_bar = self._make_amber_bar(sys_panel, "PWR")

        self.clock_lbl = ctk.CTkLabel(
            sys_panel,
            text="00:00:00",
            font=ctk.CTkFont(family="Consolas", size=22, weight="bold"),
            text_color=GLOW_CYAN,
        )
        self.clock_lbl.pack(anchor="w", padx=12, pady=(8, 0))
        self.date_lbl = ctk.CTkLabel(
            sys_panel,
            text="---",
            font=ctk.CTkFont(family="Consolas", size=10),
            text_color=TEXT_DIM,
        )
        self.date_lbl.pack(anchor="w", padx=12, pady=(0, 10))

        # INBOX Panel
        inbox_panel = self._make_panel(left_col, "INBOX")
        inbox_panel.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            inbox_panel,
            text="NOT CONNECTED\nLink Gmail API credentials\nto enable live inbox alerts.",
            justify="left",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_DIM,
        ).pack(anchor="w", padx=12, pady=(2, 14))

        # GITHUB Panel
        gh_panel = self._make_panel(left_col, "GITHUB")
        gh_panel.pack(fill="both", expand=True)
        ctk.CTkLabel(
            gh_panel,
            text="@Ibrahim-101011\n\nActive Repos:\n • J.A.R.V.I.S.\n • FrameForge\n • vit-relative-grade-hub",
            justify="left",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_MAIN,
        ).pack(anchor="w", padx=12, pady=(2, 12))

        # ---- CENTER COLUMN (Arc Reactor) ----
        self.reactor = ArcReactorCanvas(body)
        self.reactor.grid(row=0, column=1, sticky="nsew", padx=6)

        # ---- RIGHT COLUMN ----
        right_col = ctk.CTkFrame(body, fg_color=BG_DARK)
        right_col.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        right_col.grid_rowconfigure(0, weight=3)
        right_col.grid_rowconfigure(1, weight=2)
        right_col.grid_columnconfigure(0, weight=1)

        # TRANSCRIPT Panel
        tr_panel = self._make_panel(right_col, "TRANSCRIPT")
        tr_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        self.transcript = ctk.CTkTextbox(
            tr_panel,
            fg_color=PANEL_BG,
            text_color=TEXT_MAIN,
            font=ctk.CTkFont(family="Consolas", size=12),
            wrap="word",
            border_width=0,
        )
        self.transcript.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.transcript.configure(state="disabled")

        # ACTIVITY CONSOLE Panel
        act_panel = self._make_panel(right_col, "● ● ●   jarvis://activity   [live]")
        act_panel.grid(row=1, column=0, sticky="nsew")
        self.activity_log = ctk.CTkTextbox(
            act_panel,
            fg_color="#04080f",
            text_color="#4ade80",
            font=ctk.CTkFont(family="Consolas", size=11),
            wrap="word",
            border_width=0,
        )
        self.activity_log.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self.activity_log.configure(state="disabled")

        self.wake_btn = ctk.CTkButton(
            act_panel,
            text="● HEY JARVIS",
            height=26,
            width=120,
            corner_radius=4,
            fg_color="#0c2633",
            hover_color="#133d52",
            border_color=BORDER_CYAN,
            border_width=1,
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=GLOW_CYAN,
            command=self._toggle_wake,
        )
        self.wake_btn.pack(anchor="e", padx=10, pady=(0, 8))

        # 3. Bottom Command Bar
        bottom = ctk.CTkFrame(self, fg_color=PANEL_BG, border_color=BORDER_CYAN, border_width=1, corner_radius=6, height=48)
        bottom.pack(fill="x", padx=18, pady=(6, 14))
        bottom.pack_propagate(False)

        ctk.CTkLabel(
            bottom,
            text=">",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color=GLOW_CYAN,
        ).pack(side="left", padx=(14, 6))

        self.entry = ctk.CTkEntry(
            bottom,
            placeholder_text="Type, or press Tab to talk...  (Enter to send · Ctrl+Q to quit)",
            font=ctk.CTkFont(family="Consolas", size=13),
            fg_color=PANEL_BG,
            border_width=0,
            text_color=TEXT_MAIN,
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=4, pady=6)
        self.entry.bind("<Return>", lambda _e: self._on_send_text())

    def _make_amber_bar(self, parent, label: str):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(
            row, text=label, width=34, anchor="w",
            font=ctk.CTkFont(family="Consolas", size=11), text_color=TEXT_DIM,
        ).pack(side="left")
        bar = ctk.CTkProgressBar(row, height=9, progress_color=AMBER, fg_color="#132233", corner_radius=2)
        bar.set(0)
        bar.pack(side="left", fill="x", expand=True, padx=8)
        val = ctk.CTkLabel(
            row, text="--%", width=38, anchor="e",
            font=ctk.CTkFont(family="Consolas", size=11), text_color=TEXT_MAIN,
        )
        val.pack(side="left")
        return val, bar

    def _toggle_wake(self):
        self.wake_enabled = not self.wake_enabled
        if self.wake_enabled:
            self.wake_btn.configure(text="● HEY JARVIS", text_color=GLOW_CYAN)
            self._log_activity("Wake word ENABLED")
        else:
            self.wake_btn.configure(text="○ MIC MUTED", text_color=TEXT_DIM)
            self._log_activity("Wake word PAUSED")

    def _log_transcript(self, prefix: str, text: str):
        self.ui_queue.put(("transcript", (prefix, text)))

    def _log_activity(self, text: str):
        self.ui_queue.put(("activity", text))

    def _set_reactor(self, text: str, color: str, speed: float = 1.0):
        self.ui_queue.put(("reactor", (text, color, speed)))

    def _poll_ui_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "transcript":
                    prefix, text = payload
                    self.transcript.configure(state="normal")
                    self.transcript.insert("end", f"{prefix} {text}\n\n")
                    self.transcript.see("end")
                    self.transcript.configure(state="disabled")
                elif kind == "activity":
                    ts = datetime.now().strftime("%H:%M:%S")
                    self.activity_log.configure(state="normal")
                    self.activity_log.insert("end", f"⚡ {ts}  {payload}\n")
                    self.activity_log.see("end")
                    self.activity_log.configure(state="disabled")
                elif kind == "reactor":
                    txt, col, spd = payload
                    self.reactor.set_state(txt, col, spd)
                elif kind == "close":
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(60, self._poll_ui_queue)

    def _update_telemetry(self):
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent
        bat = psutil.sensors_battery()

        self.cpu_val.configure(text=f"{cpu:.0f}%")
        self.cpu_bar.set(cpu / 100.0)
        self.mem_val.configure(text=f"{mem:.0f}%")
        self.mem_bar.set(mem / 100.0)

        if bat:
            self.pwr_val.configure(text=f"{bat.percent:.0f}%")
            self.pwr_bar.set(bat.percent / 100.0)
        else:
            self.pwr_val.configure(text="AC")
            self.pwr_bar.set(1.0)

        now = datetime.now()
        self.clock_lbl.configure(text=now.strftime("%H:%M:%S"))
        self.date_lbl.configure(text=now.strftime("%a %d %b %Y").upper())

        self.after(1000, self._update_telemetry)

    def _startup_greet(self):
        self._log_activity("JARVIS core online")
        msg = "Good day, sir. All systems are online. How may I help?"
        self._log_transcript("»", msg)
        self._set_reactor("SPEAKING", GLOW_CYAN, 2.2)
        speak_blocking(msg)
        self._set_reactor("ONLINE", GLOW_CYAN, 1.0)

    def _on_send_text(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        threading.Thread(target=self._handle_command, args=(text,), daemon=True).start()

    def _on_manual_listen(self):
        if self.busy_lock.locked():
            return
        threading.Thread(target=self._manual_listen_worker, daemon=True).start()

    def _manual_listen_worker(self):
        if not self.busy_lock.acquire(blocking=False):
            return
        try:
            self._set_reactor("LISTENING", AMBER, 1.8)
            self._log_activity("Listening for voice command...")
            audio = record_until_silence(stop_event=self.stop_event)
            if audio is None:
                self._set_reactor("ONLINE", GLOW_CYAN, 1.0)
                return
            self._set_reactor("THINKING", "#c084fc", 2.8)
            text = transcribe_audio(audio)
            if text:
                self._execute_command_locked(text)
            else:
                self._set_reactor("ONLINE", GLOW_CYAN, 1.0)
        finally:
            self.busy_lock.release()

    def _handle_command(self, user_input: str):
        with self.busy_lock:
            self._execute_command_locked(user_input)

    def _execute_command_locked(self, user_input: str):
        self._log_transcript(">", user_input)
        lower_input = user_input.lower()
        if "shut down jarvis" in lower_input or lower_input in ("exit", "quit", "power down"):
            self._set_reactor("OFFLINE", "#ef4444", 0.4)
            self._log_activity("Shutdown sequence initiated")
            self._log_transcript("»", "Powering down. Goodbye.")
            speak_blocking("Powering down. Goodbye.")
            self.stop_event.set()
            self.ui_queue.put(("close", None))
            return

        self._set_reactor("THINKING", "#c084fc", 2.8)
        self._log_activity(f"Processing: {user_input[:32]}")
        message_content = [user_input]

        if any(kw in lower_input for kw in SCREEN_KEYWORDS):
            self._log_activity("Capturing primary display")
            message_content.append(capture_screen())
        elif any(kw in lower_input for kw in CAMERA_KEYWORDS):
            self._log_activity("Capturing webcam frame")
            img = capture_webcam()
            if img is not None:
                message_content.append(img)
            else:
                reply = "I could not access the webcam."
                self._log_transcript("»", reply)
                self._set_reactor("SPEAKING", GLOW_CYAN, 2.2)
                speak_blocking(reply)
                self._set_reactor("ONLINE", GLOW_CYAN, 1.0)
                return

        try:
            response = chat.send_message(message_content)
            reply = response.text or "Done."
        except Exception as e:
            reply = f"Error processing request: {e}"
            self._log_activity("ERROR in Gemini request")

        self._log_transcript("»", reply)
        self._set_reactor("SPEAKING", GLOW_CYAN, 2.2)
        speak_blocking(reply)
        self._set_reactor("ONLINE", GLOW_CYAN, 1.0)

    def _wake_loop(self):
        while not self.stop_event.is_set():
            if not self.wake_enabled or self.busy_lock.locked():
                self.stop_event.wait(0.2)
                continue

            audio = record_until_silence(stop_event=self.stop_event)
            if audio is None or self.stop_event.is_set() or not self.wake_enabled:
                continue

            text = transcribe_audio(audio)
            if not text:
                continue

            woke_up, command = extract_command_after_wake(text)
            if not woke_up:
                continue

            if not self.busy_lock.acquire(blocking=False):
                continue
            try:
                self._log_activity("Wake word detected")
                if not command:
                    self._set_reactor("SPEAKING", GLOW_CYAN, 2.2)
                    self._log_transcript("»", "Yes, sir?")
                    speak_blocking("Yes, sir?")
                    self._set_reactor("LISTENING", AMBER, 1.8)
                    cmd_audio = record_until_silence(stop_event=self.stop_event)
                    if cmd_audio is None:
                        self._set_reactor("ONLINE", GLOW_CYAN, 1.0)
                        continue
                    command = transcribe_audio(cmd_audio)
                    if not command:
                        self._set_reactor("ONLINE", GLOW_CYAN, 1.0)
                        continue
                self._execute_command_locked(command)
            finally:
                self.busy_lock.release()

    def _on_close(self):
        self.stop_event.set()
        self.destroy()


if __name__ == "__main__":
    app = JarvisHUD()
    app.mainloop()