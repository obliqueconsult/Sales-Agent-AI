# test_tts.py - Quick test to verify TTS provider switching
import os
from dotenv import load_dotenv

# Load .env first
load_dotenv()

print("=" * 60)
print("TTS PROVIDER TEST")
print("=" * 60)

# Check environment variable
tts_provider = os.getenv("TTS_PROVIDER", "NOT SET")
print(f"\n1. Environment Variable:")
print(f"   TTS_PROVIDER = {tts_provider}")

# Test TTS Service initialization
print(f"\n2. Testing TTS Service initialization...")
try:
    from services.tts_service import TTSService

    tts = TTSService()

    print(f"\n3. TTS Service Status:")
    print(f"   Provider: {tts.get_provider()}")
    print(f"   Format: {tts.get_format()}")
    print(f"   Streaming: {tts.supports_streaming()}")

    # Quick synthesis test
    print(f"\n4. Testing synthesis...")
    test_text = "Hello, this is a test."
    audio = tts.synthesize(test_text)
    print(f"   Generated: {len(audio)} bytes")

    print(f"\n✅ TTS is using: {tts.get_provider().upper()}")

except Exception as e:
    print(f"\n❌ Error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
