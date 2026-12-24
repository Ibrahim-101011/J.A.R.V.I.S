import asyncio
import io
import os
import queue
import tempfile
import threading
import wave
from datetime import datetime
import customtkinter as ctk
import edge_tts
import numpy as np
import psutil
import pygame
import sounddevice as sd
import speech_recognition as sr
from google import genai
from google.genai import types
from pc_tools import ALL_TOOLS, capture_screen, capture_webcam

# ---------------- Gemini & Audio Config ----------------
if not os.environ.get("GEMINI_API_KEY"):
    raise ValueError("GEMINI_API_KEY is not set. Run: $env:GEMINI_API_KEY='your_key'")

client = genai.Client()

SYSTEM_PROMPT = """
You are J.A.R.V.I.S., a sharp, composed, and efficient personal AI assistant running on Windows.
Keep spoken responses concise (1-3 sentences max) unless asked for a detailed explanation.
Use your PC control tools whenever the user asks to open/close apps, check system stats, change volume/brightness, control media, read clipboard, lock the PC, or search the web.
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


# ---------------- CustomTkinter HUD ----------------
class JarvisHUD(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title("J.A.R.V.I.S. // Desktop HUD")
        self.geometry("760x580")
        self.minsize(640, 480)
        self.configure(fg_color="#0b0f17")

        # Thread-safe UI queue & state
        self.ui_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.busy_lock = threading.Lock()
        self.wake_enabled = ctk.BooleanVar(value=True)

        self._build_ui()
        self._poll_ui_queue()
        self._update_telemetry()

        # Start background wake-word loop & greeting
        threading.Thread(target=self._startup_greet, daemon=True).start()
        threading.Thread(target=self._wake_loop, daemon=True).start()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        # Header Bar
        header = ctk.CTkFrame(self, fg_color="#111827", corner_radius=12, height=64)
        header.pack(fill="x", padx=16, pady=(16, 10))
        header.pack_propagate(False)

        title_lbl = ctk.CTkLabel(
            header,
            text="J.A.R.V.I.S.",
            font=ctk.CTkFont(family="Consolas", size=22, weight="bold"),
            text_color="#38bdf8",
        )
        title_lbl.pack(side="left", padx=18)

        self.status_badge = ctk.CTkLabel(
            header,
            text="● STANDBY",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            text_color="#22c55e",
            fg_color="#0f291e",
            corner_radius=8,
            padx=12,
            pady=4,
        )
        self.status_badge.pack(side="left", padx=8)

        self.topmost_switch = ctk.CTkSwitch(
            header,
            text="Pin On Top",
            font=ctk.CTkFont(size=12),
            command=self._toggle_topmost,
            progress_color="#0284c7",
        )
        self.topmost_switch.pack(side="right", padx=16)

        self.wake_switch = ctk.CTkSwitch(
            header,
            text="Wake Word",
            variable=self.wake_enabled,
            font=ctk.CTkFont(size=12),
            progress_color="#22c55e",
        )
        self.wake_switch.pack(side="right", padx=8)

        # Telemetry Panel (CPU / RAM / Battery)
        telemetry = ctk.CTkFrame(self, fg_color="#111827", corner_radius=12)
        telemetry.pack(fill="x", padx=16, pady=(0, 10))

        self.cpu_label, self.cpu_bar = self._create_meter(telemetry, "CPU", 0)
        self.ram_label, self.ram_bar = self._create_meter(telemetry, "RAM", 1)
        self.bat_label, self.bat_bar = self._create_meter(telemetry, "BAT", 2)

        for i in range(3):
            telemetry.grid_columnconfigure(i, weight=1)

        # Transcript Log
        log_frame = ctk.CTkFrame(self, fg_color="#0f172a", corner_radius=12)
        log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        self.transcript = ctk.CTkTextbox(
            log_frame,
            fg_color="#0f172a",
            text_color="#e2e8f0",
            font=ctk.CTkFont(family="Consolas", size=13),
            wrap="word",
            corner_radius=10,
            border_width=0,
        )
        self.transcript.pack(fill="both", expand=True, padx=10, pady=10)
        self.transcript.configure(state="disabled")

        # Bottom Command Bar
        input_bar = ctk.CTkFrame(self, fg_color="#111827", corner_radius=12, height=58)
        input_bar.pack(fill="x", padx=16, pady=(0, 16))

        self.entry = ctk.CTkEntry(
            input_bar,
            placeholder_text="Type a command or say 'Jarvis'...",
            font=ctk.CTkFont(size=14),
            fg_color="#0b0f17",
            border_color="#1e293b",
            height=38,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(12, 8), pady=10)
        self.entry.bind("<Return>", lambda _e: self._on_send_text())

        send_btn = ctk.CTkButton(
            input_bar,
            text="Send",
            width=76,
            height=38,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self._on_send_text,
        )
        send_btn.pack(side="left", padx=(0, 8), pady=10)

        self.mic_btn = ctk.CTkButton(
            input_bar,
            text="🎤 Listen",
            width=96,
            height=38,
            fg_color="#16a34a",
            hover_color="#15803d",
            command=self._on_manual_listen,
        )
        self.mic_btn.pack(side="left", padx=(0, 12), pady=10)

    def _create_meter(self, parent, title: str, col: int):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid(row=0, column=col, sticky="ew", padx=14, pady=12)

        lbl = ctk.CTkLabel(
            box,
            text=f"{title}: --%",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color="#94a3b8",
        )
        lbl.pack(anchor="w")

        bar = ctk.CTkProgressBar(box, height=8, progress_color="#38bdf8", fg_color="#1e293b")
        bar.set(0)
        bar.pack(fill="x", pady=(4, 0))
        return lbl, bar

    def _toggle_topmost(self):
        self.attributes("-topmost", bool(self.topmost_switch.get()))

    def _set_status(self, text: str, color: str, bg: str):
        self.ui_queue.put(("status", (text, color, bg)))

    def _log(self, sender: str, text: str):
        self.ui_queue.put(("log", (sender, text)))

    def _poll_ui_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "status":
                    text, color, bg = payload
                    self.status_badge.configure(text=f"● {text}", text_color=color, fg_color=bg)
                elif kind == "log":
                    sender, text = payload
                    ts = datetime.now().strftime("%H:%M:%S")
                    self.transcript.configure(state="normal")
                    self.transcript.insert("end", f"[{ts}] {sender}: {text}\n\n")
                    self.transcript.see("end")
                    self.transcript.configure(state="disabled")
                elif kind == "close":
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(60, self._poll_ui_queue)

    def _update_telemetry(self):
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
        battery = psutil.sensors_battery()

        self.cpu_label.configure(text=f"CPU: {cpu:.1f}%")
        self.cpu_bar.set(cpu / 100.0)

        self.ram_label.configure(text=f"RAM: {ram:.1f}%")
        self.ram_bar.set(ram / 100.0)

        if battery:
            bolt = " ⚡" if battery.power_plugged else ""
            self.bat_label.configure(text=f"BAT: {battery.percent}%{bolt}")
            self.bat_bar.set(battery.percent / 100.0)
        else:
            self.bat_label.configure(text="BAT: AC/Desktop")
            self.bat_bar.set(1.0)

        self.after(1500, self._update_telemetry)

    def _startup_greet(self):
        msg = "HUD online. All systems nominal, sir."
        self._log("J.A.R.V.I.S.", msg)
        self._set_status("SPEAKING", "#38bdf8", "#0c2233")
        speak_blocking(msg)
        self._set_status("STANDBY", "#22c55e", "#0f291e")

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
            self._set_status("LISTENING", "#f59e0b", "#2d2008")
            audio = record_until_silence(stop_event=self.stop_event)
            if audio is None:
                self._set_status("STANDBY", "#22c55e", "#0f291e")
                return
            self._set_status("THINKING", "#a855f7", "#231233")
            text = transcribe_audio(audio)
            if text:
                self._execute_command_locked(text)
            else:
                self._set_status("STANDBY", "#22c55e", "#0f291e")
        finally:
            self.busy_lock.release()

    def _handle_command(self, user_input: str):
        with self.busy_lock:
            self._execute_command_locked(user_input)

    def _execute_command_locked(self, user_input: str):
        self._log("YOU", user_input)
        lower_input = user_input.lower()
        if "shut down jarvis" in lower_input or lower_input in ("exit", "quit", "power down"):
            self._set_status("SHUTTING DOWN", "#ef4444", "#2f1111")
            self._log("J.A.R.V.I.S.", "Powering down. Goodbye.")
            speak_blocking("Powering down. Goodbye.")
            self.stop_event.set()
            self.ui_queue.put(("close", None))
            return

        self._set_status("THINKING", "#a855f7", "#231233")
        message_content = [user_input]

        if any(kw in lower_input for kw in SCREEN_KEYWORDS):
            self._log("SYSTEM", "Capturing screen...")
            message_content.append(capture_screen())
        elif any(kw in lower_input for kw in CAMERA_KEYWORDS):
            self._log("SYSTEM", "Capturing webcam frame...")
            img = capture_webcam()
            if img is not None:
                message_content.append(img)
            else:
                reply = "I could not access the webcam."
                self._log("J.A.R.V.I.S.", reply)
                self._set_status("SPEAKING", "#38bdf8", "#0c2233")
                speak_blocking(reply)
                self._set_status("STANDBY", "#22c55e", "#0f291e")
                return

        try:
            response = chat.send_message(message_content)
            reply = response.text or "Done."
        except Exception as e:
            reply = f"Error processing request: {e}"

        self._log("J.A.R.V.I.S.", reply)
        self._set_status("SPEAKING", "#38bdf8", "#0c2233")
        speak_blocking(reply)
        self._set_status("STANDBY", "#22c55e", "#0f291e")

    def _wake_loop(self):
        while not self.stop_event.is_set():
            if not self.wake_enabled.get() or self.busy_lock.locked():
                self.stop_event.wait(0.2)
                continue

            audio = record_until_silence(stop_event=self.stop_event)
            if audio is None or self.stop_event.is_set() or not self.wake_enabled.get():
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
                if not command:
                    self._set_status("SPEAKING", "#38bdf8", "#0c2233")
                    self._log("J.A.R.V.I.S.", "Yes, sir?")
                    speak_blocking("Yes, sir?")
                    self._set_status("LISTENING", "#f59e0b", "#2d2008")
                    cmd_audio = record_until_silence(stop_event=self.stop_event)
                    if cmd_audio is None:
                        self._set_status("STANDBY", "#22c55e", "#0f291e")
                        continue
                    command = transcribe_audio(cmd_audio)
                    if not command:
                        self._set_status("STANDBY", "#22c55e", "#0f291e")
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