# test_services.py - Test each service individually
import os
from dotenv import load_dotenv

load_dotenv()

print("=" * 50)
print("TESTING SERVICES")
print("=" * 50)

# Test 1: Import modules
print("\n1️⃣ Testing imports...")
try:
    from services.whisper_service import WhisperService
    print("[OK] WhisperService imported")
except Exception as e:
    print(f"[ERROR] WhisperService import failed: {e}")
    import traceback
    traceback.print_exc()

try:
    from services.tts_service import TTSService
    print("[OK] TTSService imported")
except Exception as e:
    print(f"[ERROR] TTSService import failed: {e}")
    import traceback
    traceback.print_exc()

try:
    from services.conversation_agent import ConversationAgentFactory, CallType
    print("[OK] ConversationAgent imported")
except Exception as e:
    print(f"[ERROR] ConversationAgent import failed: {e}")
    import traceback
    traceback.print_exc()

try:
    from services.call_processor import CallProcessor
    print("[OK] CallProcessor imported")
except Exception as e:
    print(f"[ERROR] CallProcessor import failed: {e}")
    import traceback
    traceback.print_exc()

# Test 2: Load script
print("\n2️⃣ Testing script loading...")
try:
    from services.script_manager import ScriptManager
    sm = ScriptManager()
    script = sm.get_script("banking_agent")
    if script:
        print(f"[OK] Script loaded: {script.get('agent_name')}")
    else:
        print("[ERROR] Script not found")
except Exception as e:
    print(f"[ERROR] Script loading failed: {e}")
    import traceback
    traceback.print_exc()

# Test 3: Initialize Whisper
print("\n3️⃣ Testing Whisper initialization...")
try:
    whisper = WhisperService(
        model_size=os.getenv("WHISPER_MODEL_SIZE", "small"),
        device=os.getenv("WHISPER_DEVICE", "cpu")
    )
    print("[OK] Whisper initialized")
except Exception as e:
    print(f"[ERROR] Whisper initialization failed: {e}")
    import traceback
    traceback.print_exc()

# Test 4: Initialize TTS
print("\n4️⃣ Testing TTS initialization...")
try:
    tts_provider = os.getenv("TTS_PROVIDER", "elevenlabs")
    print(f"   Provider: {tts_provider}")
    
    tts = TTSService(
        provider=tts_provider,
        voice_id=os.getenv("ELEVENLABS_VOICE_ID") if tts_provider == "elevenlabs" else None,
        expressive=True
    )
    print("[OK] TTS initialized")
except Exception as e:
    print(f"[ERROR] TTS initialization failed: {e}")
    import traceback
    traceback.print_exc()

# Test 5: Initialize CallProcessor
print("\n5️⃣ Testing CallProcessor initialization...")
try:
    processor = CallProcessor(CallType.OUTBOUND, script)
    print("[OK] CallProcessor initialized")
except Exception as e:
    print(f"[ERROR] CallProcessor initialization failed: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 50)
print("TESTING COMPLETE")
print("=" * 50)