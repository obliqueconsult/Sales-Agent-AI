# test_openai_key.py
import os
from openai import OpenAI

# Test the key
api_key = ""

client = OpenAI(api_key=api_key)

print("Testing OpenAI API key...")
print(f"Key: {api_key[:20]}...")

try:
    # Test with chat completion
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[{"role": "user", "content": "Hi"}],
        max_tokens=5
    )
    print("[OK] Key valid for Chat API")
except Exception as e:
    print(f"[ERROR] Chat API failed: {e}")

try:
    # Test with Whisper (create a tiny audio file)
    import wave
    import numpy as np
    
    # Create 1 second of silence
    sample_rate = 16000
    duration = 1
    audio = np.zeros(sample_rate * duration, dtype=np.int16)
    
    with wave.open("test.wav", "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(audio.tobytes())
    
    with open("test.wav", "rb") as f:
        response = client.audio.translations.create(
            model="whisper-1",
            file=f
        )
    print("[OK] Key valid for Whisper API")
    os.unlink("test.wav")
    
except Exception as e:
    print(f"[ERROR] Whisper API failed: {e}")
    try:
        os.unlink("test.wav")
    except:
        pass