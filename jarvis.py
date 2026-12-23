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
from pc_tools import ALL_TOOLS

# Initialize Gemini Client
if not os.environ.get("GEMINI_API_KEY"):
    raise ValueError("GEMINI_API_KEY is not set. Run: $env:GEMINI_API_KEY='your_key'")

client = genai.Client()

SYSTEM_PROMPT = """
You are J.A.R.V.I.S., a sharp, composed, and efficient personal AI assistant running on Windows.
Keep spoken responses concise (1-3 sentences max) unless asked for a detailed explanation.
Use your PC control tools whenever the user asks to open apps, check system stats, change volume, or search the web.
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
        await asyncio.sleep(0.1)
    pygame.mixer.music.unload()
    os.remove(temp_path)

def listen(duration: int = 5, sample_rate: int = 16000) -> str:
    """Records from the microphone using sounddevice and transcribes speech."""
    recognizer = sr.Recognizer()
    print(f"\n[Listening for {duration} seconds... Speak now!]")
    try:
        audio_data = sd.rec(
            int(duration * sample_rate),
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
        )
        sd.wait()

        # Quick check to see if the mic actually captured any volume
        peak = int(np.max(np.abs(audio_data)))
        print(f"[Audio captured | Peak volume: {peak}]")
        if peak < 150:
            print("[Warning: Audio is very quiet or silent. Check your default Windows mic.]")

        print("[Processing...]")

        wav_buffer = io.BytesIO()
        with wave.open(wav_buffer, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(audio_data.tobytes())
        wav_buffer.seek(0)

        with sr.AudioFile(wav_buffer) as source:
            audio = recognizer.record(source)

        text = recognizer.recognize_google(audio)
        print(f"[You]: {text}")
        return text
    except sr.UnknownValueError:
        print("[Could not understand audio]")
        return ""
    except Exception as e:
        print(f"[Mic Error]: {e}")
        return ""

async def main():
    await speak("Systems online. Press Enter to speak, or type a command.")

    while True:
        # Press Enter with nothing typed to use voice, or type directly to test
        user_text = await asyncio.to_thread(
            input, "\nPress [Enter] to speak (or type a command & press Enter): "
        )
        user_input = user_text.strip()

        if not user_input:
            user_input = await asyncio.to_thread(listen, 5)
            if not user_input:
                continue

        if "shut down jarvis" in user_input.lower() or user_input.lower() == "exit":
            await speak("Powering down. Goodbye.")
            break

        try:
            response = chat.send_message(user_input)
            if response.text:
                await speak(response.text)
        except Exception as e:
            print(f"[AI Error]: {e}")
            await speak("Sorry, I hit an error processing that request.")

if __name__ == "__main__":
    asyncio.run(main())