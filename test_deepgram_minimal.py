# test_deepgram_minimal.py - Minimal standalone Deepgram test
"""
Minimal test that doesn't depend on any of your other services.
Just tests Deepgram API directly.

Usage:
    export DEEPGRAM_API_KEY=your_key_here
    python test_deepgram_minimal.py
"""

import os
import asyncio
import time

async def test_deepgram_direct():
    """Test Deepgram API directly with httpx"""
    
    print("\n" + "=" * 50)
    print("  MINIMAL DEEPGRAM TEST")
    print("=" * 50)
    
    # 1. Check API key
    # api_key = os.getenv("DEEP_GRAM_API_KEY") or os.getenv("DEEPGRAM_API_KEY")
    api_key = ""
    
    if not api_key:
        print("\n❌ No API key found!")
        print("   Set DEEPGRAM_API_KEY environment variable:")
        print("   export DEEPGRAM_API_KEY=your_key_here")
        return False
    
    print(f"\n✅ API key found: {api_key[:8]}...{api_key[-4:]}")
    
    # 2. Install check
    try:
        import httpx
        print("✅ httpx installed")
    except ImportError:
        print("❌ httpx not installed. Run: pip install httpx")
        return False
    
    try:
        import numpy as np
        print("✅ numpy installed")
    except ImportError:
        print("❌ numpy not installed. Run: pip install numpy")
        return False
    
    # 3. Generate test audio (1 second of speech-like noise)
    print("\n📊 Generating test audio...")
    sample_rate = 8000
    duration = 1.0
    samples = int(sample_rate * duration)
    
    # Create some audio that looks like speech (mix of frequencies)
    t = np.linspace(0, duration, samples, dtype=np.float32)
    audio = np.zeros(samples, dtype=np.float32)
    
    # Add multiple frequencies to simulate speech
    for freq in [200, 400, 800, 1200]:
        audio += np.sin(2 * np.pi * freq * t) * 0.1
    
    # Add some noise
    audio += np.random.randn(samples).astype(np.float32) * 0.05
    
    # Convert to PCM16
    audio_pcm = (audio * 32767).astype(np.int16).tobytes()
    print(f"   Generated {len(audio_pcm)} bytes ({duration}s @ {sample_rate}Hz)")
    
    # 4. Send to Deepgram
    print("\n🔄 Sending to Deepgram API...")
    
    url = "https://api.deepgram.com/v1/listen"
    params = {
        "model": "nova-2",
        "language": "en",
        "encoding": "linear16",
        "sample_rate": str(sample_rate),
        "channels": "1",
        "smart_format": "false",
        "punctuate": "false"
    }
    headers = {
        "Authorization": f"Token {api_key}",
        "Content-Type": "application/octet-stream"
    }
    
    start_time = time.time()
    
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                url, 
                params=params, 
                headers=headers, 
                content=audio_pcm
            )
            
            elapsed_ms = (time.time() - start_time) * 1000
            
            print(f"\n📡 Response received in {elapsed_ms:.0f}ms")
            print(f"   Status: {response.status_code}")
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract transcript
                transcript = ""
                confidence = 0
                try:
                    results = data.get("results", {})
                    channels = results.get("channels", [])
                    if channels:
                        alts = channels[0].get("alternatives", [])
                        if alts:
                            transcript = alts[0].get("transcript", "")
                            confidence = alts[0].get("confidence", 0)
                except Exception as e:
                    print(f"   Parse error: {e}")
                
                print(f"\n✅ SUCCESS!")
                print(f"   Transcript: '{transcript}'")
                print(f"   Confidence: {confidence:.2f}")
                print(f"   Latency: {elapsed_ms:.0f}ms")
                
                if elapsed_ms < 300:
                    print(f"   ⚡ Excellent latency!")
                elif elapsed_ms < 1000:
                    print(f"   ✓ Good latency")
                else:
                    print(f"   ⚠️ High latency - check network")
                
                return True
                
            elif response.status_code == 401:
                print(f"\n❌ AUTHENTICATION FAILED!")
                print(f"   Your API key is invalid or expired.")
                print(f"   Get a new key from: https://console.deepgram.com/")
                return False
                
            elif response.status_code == 402:
                print(f"\n❌ PAYMENT REQUIRED!")
                print(f"   Your Deepgram account has no credits.")
                print(f"   Add credits at: https://console.deepgram.com/")
                return False
                
            else:
                print(f"\n❌ API ERROR: {response.status_code}")
                print(f"   Response: {response.text[:500]}")
                return False
                
    except httpx.TimeoutException:
        print(f"\n❌ TIMEOUT after {time.time() - start_time:.1f}s")
        print("   Check your network connection")
        return False
        
    except Exception as e:
        print(f"\n❌ ERROR: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_with_real_audio():
    """Test with real microphone recording"""
    
    print("\n" + "=" * 50)
    print("  MICROPHONE TEST")
    print("=" * 50)
    
    try:
        import pyaudio
    except ImportError:
        print("\n⏭️  Skipped (pyaudio not installed)")
        print("   To test with microphone: pip install pyaudio")
        return None
    
    api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
    if not api_key:
        return False
    
    print("\n🎤 Recording 3 seconds...")
    print("   SPEAK NOW!")
    
    CHUNK = 1024
    RATE = 8000
    SECONDS = 3
    
    audio = pyaudio.PyAudio()
    
    try:
        stream = audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )
    except Exception as e:
        print(f"\n❌ Could not open microphone: {e}")
        return False
    
    frames = []
    total_chunks = int(RATE / CHUNK * SECONDS)
    
    for i in range(total_chunks):
        try:
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
            progress = int((i / total_chunks) * 20)
            print(f"\r   [{'█' * progress}{'░' * (20-progress)}] {i * CHUNK / RATE:.1f}s", end="")
        except Exception as e:
            print(f"\n   Read error: {e}")
            break
    
    print(f"\r   [{'█' * 20}] Done!          ")
    
    stream.stop_stream()
    stream.close()
    audio.terminate()
    
    audio_bytes = b''.join(frames)
    print(f"   Recorded: {len(audio_bytes)} bytes")
    
    # Send to Deepgram
    print("\n🔄 Transcribing...")
    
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
            
            print(f"\n✅ Transcription complete in {elapsed_ms:.0f}ms")
            print(f"\n   📝 \"{transcript}\"")
            return True
        else:
            print(f"\n❌ Failed: {response.status_code}")
            return False

async def main():
    # First test with generated audio
    success = await test_deepgram_direct()
    
    if success:
        # Offer to test with microphone
        print("\n" + "-" * 50)
        try:
            response = input("Test with microphone? (y/n): ").strip().lower()
            if response == 'y':
                await test_with_real_audio()
        except (EOFError, KeyboardInterrupt):
            pass
    
    print("\n" + "=" * 50)
    print("  Test complete!")
    print("=" * 50 + "\n")

if __name__ == "__main__":
    asyncio.run(main())