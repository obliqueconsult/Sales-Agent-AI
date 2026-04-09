# test_deepgram.py - Diagnostic test for Deepgram STT
"""
Comprehensive Deepgram STT Test Script

Run this to diagnose why Deepgram isn't working:
    python test_deepgram.py

This will check:
1. Environment variables
2. SDK installation
3. API key validity
4. Audio transcription
"""

import os
import sys
import asyncio
import time
from dotenv import load_dotenv

# Load .env file
load_dotenv(override=True)

def print_header(title):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)

def print_status(name, status, details=""):
    icon = "✅" if status else "❌"
    print(f"  {icon} {name}: {details}")

def check_environment():
    """Check environment variables"""
    print_header("1. ENVIRONMENT VARIABLES")
    
    stt_provider = os.getenv("STT_PROVIDER", "azure_whisper")
    api_key_1 = os.getenv("DEEPGRAM_API_KEY")
    api_key_2 = os.getenv("DEEP_GRAM_API_KEY")
    api_key = api_key_1 or api_key_2
    
    print_status(
        "STT_PROVIDER",
        stt_provider.lower() == "deepgram",
        f"'{stt_provider}' (should be 'deepgram')"
    )
    
    if api_key:
        masked = api_key[:8] + "..." + api_key[-4:] if len(api_key) > 12 else "***"
        print_status("DEEPGRAM_API_KEY", True, f"Set ({masked})")
    else:
        print_status("DEEPGRAM_API_KEY", False, "NOT SET!")
        print("\n  ⚠️  To fix: Add to .env file:")
        print("     STT_PROVIDER=deepgram")
        print("     DEEPGRAM_API_KEY=your_api_key_here")
    
    return stt_provider.lower() == "deepgram" and bool(api_key)

def check_sdk():
    """Check Deepgram SDK installation"""
    print_header("2. DEEPGRAM SDK")
    
    try:
        import deepgram
        version = getattr(deepgram, '__version__', 'unknown')
        print_status("deepgram-sdk", True, f"Installed (version: {version})")
        
        # Check SDK structure
        try:
            from deepgram import DeepgramClient
            print_status("DeepgramClient", True, "Available (SDK v5.x)")
            return "v5"
        except ImportError:
            pass
        
        try:
            from deepgram import Deepgram
            print_status("Deepgram", True, "Available (SDK v3/v4)")
            return "v3"
        except ImportError:
            print_status("SDK Client", False, "No compatible client found")
            return None
            
    except ImportError:
        print_status("deepgram-sdk", False, "NOT INSTALLED!")
        print("\n  ⚠️  To fix: Run:")
        print("     pip install deepgram-sdk")
        return None

def check_service_import():
    """Check if deepgram_service.py imports correctly"""
    print_header("3. SERVICE IMPORT")
    
    try:
        from services.deepgram_service import DeepgramSTTService, STTService
        print_status("deepgram_service.py", True, "Imports OK")
        return True
    except ImportError as e:
        print_status("deepgram_service.py", False, f"Import error: {e}")
        return False
    except ValueError as e:
        print_status("deepgram_service.py", False, f"Config error: {e}")
        return False
    except Exception as e:
        print_status("deepgram_service.py", False, f"Error: {type(e).__name__}: {e}")
        return False

def check_call_processor():
    """Check CallProcessor STT initialization"""
    print_header("4. CALL PROCESSOR STT CHECK")
    
    try:
        # Import and check DEEPGRAM_AVAILABLE flag
        import services.call_processor as cp
        
        deepgram_available = getattr(cp, 'DEEPGRAM_AVAILABLE', False)
        print_status("DEEPGRAM_AVAILABLE", deepgram_available, str(deepgram_available))
        
        if not deepgram_available:
            print("\n  ⚠️  DEEPGRAM_AVAILABLE is False!")
            print("     This means the import failed in call_processor.py")
            print("     Check: from services.deepgram_service import STTService")
        
        return deepgram_available
    except Exception as e:
        print_status("call_processor import", False, f"{e}")
        return False

async def test_api_connection():
    """Test actual API connection"""
    print_header("5. API CONNECTION TEST")
    
    api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
    if not api_key:
        print_status("API Test", False, "No API key")
        return False
    
    try:
        import httpx
        
        # Test with a simple metadata request
        url = "https://api.deepgram.com/v1/projects"
        headers = {"Authorization": f"Token {api_key}"}
        
        print("  🔄 Testing API connection...")
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers=headers)
            
            if response.status_code == 200:
                print_status("API Connection", True, "Connected successfully")
                return True
            elif response.status_code == 401:
                print_status("API Connection", False, "Invalid API key (401 Unauthorized)")
                return False
            else:
                print_status("API Connection", False, f"HTTP {response.status_code}")
                return False
                
    except httpx.TimeoutException:
        print_status("API Connection", False, "Timeout (check network)")
        return False
    except Exception as e:
        print_status("API Connection", False, f"{type(e).__name__}: {e}")
        return False

async def test_transcription():
    """Test actual transcription"""
    print_header("6. TRANSCRIPTION TEST")
    
    try:
        import numpy as np
        
        # Generate test audio: 1 second of 440Hz sine wave (A4 note)
        sample_rate = 8000
        duration = 1.0
        t = np.linspace(0, duration, int(sample_rate * duration), dtype=np.float32)
        audio_float = np.sin(2 * np.pi * 440 * t) * 0.5
        audio_pcm = (audio_float * 32767).astype(np.int16).tobytes()
        
        print(f"  📊 Test audio: {len(audio_pcm)} bytes ({duration}s @ {sample_rate}Hz)")
        
        # Try direct Deepgram API
        api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
        
        import httpx
        
        url = "https://api.deepgram.com/v1/listen"
        params = {
            "model": "nova-2",
            "language": "en",
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": "1"
        }
        headers = {
            "Authorization": f"Token {api_key}",
            "Content-Type": "application/octet-stream"
        }
        
        print("  🔄 Sending to Deepgram...")
        start_time = time.time()
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, params=params, headers=headers, content=audio_pcm)
            
            elapsed_ms = (time.time() - start_time) * 1000
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract transcript
                transcript = ""
                try:
                    channels = data.get("results", {}).get("channels", [])
                    if channels:
                        alts = channels[0].get("alternatives", [])
                        if alts:
                            transcript = alts[0].get("transcript", "")
                except:
                    pass
                
                print_status("Transcription", True, f"{elapsed_ms:.0f}ms")
                print(f"  📝 Result: '{transcript}' (empty is OK for sine wave)")
                
                # Check latency
                if elapsed_ms < 500:
                    print(f"  ⚡ Excellent latency: {elapsed_ms:.0f}ms")
                elif elapsed_ms < 1000:
                    print(f"  ✓ Good latency: {elapsed_ms:.0f}ms")
                else:
                    print(f"  ⚠️ High latency: {elapsed_ms:.0f}ms")
                
                return True
            else:
                print_status("Transcription", False, f"HTTP {response.status_code}")
                print(f"  Response: {response.text[:200]}")
                return False
                
    except Exception as e:
        print_status("Transcription", False, f"{type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_stt_service():
    """Test the STTService wrapper"""
    print_header("7. STTService WRAPPER TEST")
    
    try:
        from services.deepgram_service import STTService
        
        service = STTService()
        provider = service.get_provider()
        
        print_status("STTService", True, f"Provider: {provider}")
        
        if provider != "deepgram":
            print(f"\n  ⚠️  Expected 'deepgram', got '{provider}'")
            print("     The service fell back to Whisper!")
            print("     Check STT_PROVIDER env var and API key")
            return False
        
        # Test transcription
        import numpy as np
        silence = np.zeros(8000, dtype=np.int16).tobytes()
        
        print("  🔄 Testing transcribe()...")
        start = time.time()
        result = await service.transcribe(silence, "en")
        elapsed = (time.time() - start) * 1000
        
        print_status("transcribe()", True, f"{elapsed:.0f}ms, result: '{result}'")
        return True
        
    except Exception as e:
        print_status("STTService", False, f"{type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_voice_recording():
    """Test with actual voice recording (optional)"""
    print_header("8. VOICE RECORDING TEST (Optional)")
    
    try:
        import pyaudio
        import numpy as np
        
        print("  🎤 Recording 3 seconds of audio...")
        print("     SPEAK NOW!")
        
        CHUNK = 1024
        RATE = 8000
        RECORD_SECONDS = 3
        
        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )
        
        frames = []
        for i in range(int(RATE / CHUNK * RECORD_SECONDS)):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
            # Show progress
            print(f"\r     Recording: {i * CHUNK / RATE:.1f}s / {RECORD_SECONDS}s", end="")
        
        print("\n     Recording complete!")
        
        stream.stop_stream()
        stream.close()
        audio.terminate()
        
        audio_bytes = b''.join(frames)
        print(f"  📊 Recorded: {len(audio_bytes)} bytes")
        
        # Transcribe with Deepgram
        api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
        
        import httpx
        
        url = "https://api.deepgram.com/v1/listen"
        params = {
            "model": "nova-2",
            "language": "en",
            "encoding": "linear16",
            "sample_rate": str(RATE),
            "channels": "1"
        }
        headers = {
            "Authorization": f"Token {api_key}",
            "Content-Type": "application/octet-stream"
        }
        
        print("  🔄 Transcribing...")
        start_time = time.time()
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, params=params, headers=headers, content=audio_bytes)
            elapsed_ms = (time.time() - start_time) * 1000
            
            if response.status_code == 200:
                data = response.json()
                transcript = ""
                try:
                    channels = data.get("results", {}).get("channels", [])
                    if channels:
                        alts = channels[0].get("alternatives", [])
                        if alts:
                            transcript = alts[0].get("transcript", "")
                except:
                    pass
                
                print_status("Voice Test", True, f"{elapsed_ms:.0f}ms")
                print(f"\n  📝 Transcription: \"{transcript}\"")
                return True
            else:
                print_status("Voice Test", False, f"HTTP {response.status_code}")
                return False
                
    except ImportError:
        print("  ⏭️  Skipped (pyaudio not available)")
        return None
    except Exception as e:
        print_status("Voice Test", False, f"{e}")
        return False

async def main():
    print("\n" + "=" * 60)
    print("  DEEPGRAM STT DIAGNOSTIC TEST")
    print("=" * 60)
    
    results = {}
    
    # Run all checks
    results['env'] = check_environment()
    results['sdk'] = check_sdk()
    results['import'] = check_service_import()
    results['processor'] = check_call_processor()
    results['api'] = await test_api_connection()
    
    if results['api']:
        results['transcribe'] = await test_transcription()
        results['service'] = await test_stt_service()
    
    # Summary
    print_header("SUMMARY")
    
    all_passed = all(v for v in results.values() if v is not None)
    
    if all_passed:
        print("  ✅ All tests passed! Deepgram should be working.")
        print("\n  Next steps:")
        print("  1. Run: python voice_simulator.py --script your_script")
        print("  2. Check logs for 'STT active: deepgram'")
    else:
        print("  ❌ Some tests failed. Issues to fix:")
        
        if not results.get('env'):
            print("\n  📌 Environment:")
            print("     Add to .env file:")
            print("       STT_PROVIDER=deepgram")
            print("       DEEPGRAM_API_KEY=your_key_here")
        
        if not results.get('sdk'):
            print("\n  📌 SDK:")
            print("     pip install deepgram-sdk httpx")
        
        if not results.get('api'):
            print("\n  📌 API Key:")
            print("     Get key from: https://console.deepgram.com/")
    
    # Optional voice test
    print("\n" + "-" * 60)
    response = input("  Run voice recording test? (y/n): ").strip().lower()
    if response == 'y':
        await test_voice_recording()
    
    print("\n" + "=" * 60)
    print("  Test complete!")
    print("=" * 60 + "\n")

if __name__ == "__main__":
    asyncio.run(main())