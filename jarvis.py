import asyncio
import io
import os
import tempfile
import wave
import edge_tts
import numpy as np
import pygame
import sounddevice as sd
import speech_recognition as sr
from google import genai
from google.genai import types
from pc_tools import ALL_TOOLS, capture_screen, capture_webcam

# Initialize Gemini Client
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

# Audio recording settings (adjust SILENCE_THRESHOLD if your room is noisy/quiet)
SAMPLE_RATE = 16000
BLOCK_DURATION = 0.1      # 100ms chunks
SILENCE_THRESHOLD = 400   # Peak amplitude to count as speech
SILENCE_TIMEOUT = 1.2     # Seconds of silence before stopping
MAX_RECORD_SECONDS = 12   # Safety cap for a single utterance
WAIT_FOR_SPEECH_TIMEOUT = 6.0  # Max wait time before giving up if no speech starts

async def speak(text: str):
    """Converts text to speech using Edge-TTS and plays it via pygame-ce."""
    print(f"\n[J.A.R.V.I.S.]: {text}")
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

def record_until_silence(
    sample_rate: int = SAMPLE_RATE,
    threshold: int = SILENCE_THRESHOLD,
    silence_timeout: float = SILENCE_TIMEOUT,
    max_duration: float = MAX_RECORD_SECONDS,
    wait_timeout: float = WAIT_FOR_SPEECH_TIMEOUT,
    verbose: bool = True,
) -> np.ndarray | None:
    """
    Records audio from the microphone, starting when speech exceeds `threshold`
    and stopping automatically after `silence_timeout` seconds of quiet.
    """
    block_size = int(sample_rate * BLOCK_DURATION)
    frames = []
    speech_started = False
    silent_blocks = 0
    total_blocks = 0
    max_silent_blocks = int(silence_timeout / BLOCK_DURATION)
    max_total_blocks = int(max_duration / BLOCK_DURATION)
    max_wait_blocks = int(wait_timeout / BLOCK_DURATION)

    if verbose:
        print("[Listening... Speak now]")

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size) as stream:
        while total_blocks < max_total_blocks:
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
    """Converts a NumPy int16 audio array to text using Google Speech Recognition."""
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
    except Exception as e:
        print(f"[Transcription Error]: {e}")
        return ""

async def process_command(user_input: str) -> bool:
    """Processes a command with Gemini + Vision + PC Tools. Returns False if shutting down."""
    lower_input = user_input.lower()
    if "shut down jarvis" in lower_input or lower_input in ("exit", "quit", "power down"):
        await speak("Powering down. Goodbye.")
        return False

    message_content = [user_input]
    if any(kw in lower_input for kw in SCREEN_KEYWORDS):
        print("[Capturing screen...]")
        img = await asyncio.to_thread(capture_screen)
        message_content.append(img)
    elif any(kw in lower_input for kw in CAMERA_KEYWORDS):
        print("[Capturing webcam frame...]")
        img = await asyncio.to_thread(capture_webcam)
        if img is not None:
            message_content.append(img)
        else:
            await speak("I could not access the webcam.")
            return True

    try:
        response = chat.send_message(message_content)
        if response.text:
            await speak(response.text)
    except Exception as e:
        print(f"[AI Error]: {e}")
        await speak("Sorry, I hit an error processing that request.")

    return True

def extract_command_after_wake(transcript: str) -> tuple[bool, str]:
    """Checks if transcript contains a wake word and returns (woke_up, remaining_command)."""
    lower = transcript.lower()
    for wake in sorted(WAKE_WORDS, key=len, reverse=True):
        if wake in lower:
            idx = lower.index(wake) + len(wake)
            remainder = transcript[idx:].strip(" ,.!?")
            return True, remainder
    return False, ""

async def main():
    await speak("Systems online. Hands-free mode active. Just say Jarvis when you need me.")
    print("\n[Standby] Listening for wake word 'Jarvis'... (Press Ctrl+C to quit)")

    try:
        while True:
            audio = await asyncio.to_thread(record_until_silence, verbose=False)
            if audio is None:
                continue

            text = await asyncio.to_thread(transcribe_audio, audio)
            if not text:
                continue

            woke_up, command = extract_command_after_wake(text)
            if not woke_up:
                continue

            print(f"\n[Wake Word Detected]: {text}")

            # If you only said "Jarvis", reply and listen for the actual command
            if not command:
                await speak("Yes, sir?")
                cmd_audio = await asyncio.to_thread(record_until_silence, verbose=True)
                if cmd_audio is None:
                    continue
                command = await asyncio.to_thread(transcribe_audio, cmd_audio)
                if not command:
                    continue

            print(f"[You]: {command}")
            keep_running = await process_command(command)
            if not keep_running:
                break

            print("\n[Standby] Listening for wake word 'Jarvis'...")

    except KeyboardInterrupt:
        print("\n[Interrupted by user. Exiting.]")

if __name__ == "__main__":
    asyncio.run(main())