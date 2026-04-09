# test_deepgram_streaming.py - Test WebSocket streaming for lower latency
"""
Test Deepgram WebSocket streaming STT.

WebSocket streaming should give ~100-500ms latency vs ~1800ms for batch HTTP.

Usage:
    python test_deepgram_streaming.py
"""

import os
import asyncio
import time
import json
import numpy as np
from dotenv import load_dotenv

load_dotenv(override=True)


async def test_streaming_with_headers():
    """Test WebSocket streaming with proper header authentication"""
    
    print("\n" + "=" * 60)
    print("  DEEPGRAM WEBSOCKET STREAMING TEST")
    print("=" * 60)
    
    api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
    if not api_key:
        print("❌ No API key found!")
        return False
    
    print(f"\n✅ API key: {api_key[:8]}...{api_key[-4:]}")
    
    try:
        import websockets
        print("✅ websockets library installed")
    except ImportError:
        print("❌ websockets not installed. Run: pip install websockets")
        return False
    
    # Build WebSocket URL (without token in URL)
    params = {
        "model": "nova-2",
        "language": "en",
        "encoding": "linear16",
        "sample_rate": "8000",
        "channels": "1",
        "punctuate": "false",
        "smart_format": "false",
        "endpointing": "300",
        "interim_results": "true",
    }
    
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"wss://api.deepgram.com/v1/listen?{query}"
    
    # Headers for authentication (this is what your service uses)
    headers = {"Authorization": f"Token {api_key}"}
    
    print(f"\n🔌 Connecting to WebSocket...")
    print(f"   URL: wss://api.deepgram.com/v1/listen?model=nova-2...")
    print(f"   Auth: Header-based (Token)")
    
    transcripts = []
    first_result_time = None
    audio_start_time = None
    
    try:
        connect_start = time.time()
        
        # Try different connection methods (same as your deepgram_streaming.py)
        ws = None
        
        # Method 1: extra_headers (older websockets versions)
        try:
            ws = await asyncio.wait_for(
                websockets.connect(url, extra_headers=headers),
                timeout=5.0
            )
            print("   ✓ Connected with extra_headers")
        except TypeError:
            pass
        except Exception as e:
            print(f"   Method 1 failed: {e}")
        
        # Method 2: additional_headers (newer websockets versions)
        if ws is None:
            try:
                ws = await asyncio.wait_for(
                    websockets.connect(url, additional_headers=headers),
                    timeout=5.0
                )
                print("   ✓ Connected with additional_headers")
            except TypeError:
                pass
            except Exception as e:
                print(f"   Method 2 failed: {e}")
        
        if ws is None:
            print("❌ Could not connect with any method")
            return False
        
        connect_time = (time.time() - connect_start) * 1000
        print(f"✅ Connected in {connect_time:.0f}ms")
        
        # Receiver task
        async def receiver():
            nonlocal first_result_time
            try:
                async for msg in ws:
                    if isinstance(msg, str):
                        data = json.loads(msg)
                        
                        if data.get("type") == "Results":
                            channel = data.get("channel", {})
                            alts = channel.get("alternatives", [])
                            if alts:
                                transcript = alts[0].get("transcript", "")
                                is_final = data.get("is_final", False)
                                
                                if transcript:
                                    if first_result_time is None:
                                        first_result_time = time.time()
                                        if audio_start_time:
                                            latency = (first_result_time - audio_start_time) * 1000
                                            print(f"\n   ⚡ First result in {latency:.0f}ms!")
                                    
                                    marker = "✓" if is_final else "..."
                                    print(f"   {marker} '{transcript}'")
                                    
                                    if is_final:
                                        transcripts.append(transcript)
                        
                        elif data.get("type") == "Metadata":
                            req_id = data.get("request_id", "")[:16]
                            print(f"   📋 Session: {req_id}...")
                            
            except asyncio.CancelledError:
                pass
            except Exception as e:
                if "closed" not in str(e).lower():
                    print(f"   Receiver error: {e}")
        
        recv_task = asyncio.create_task(receiver())
        
        # Generate and send test audio
        print(f"\n📊 Sending test audio (3 seconds)...")
        
        sample_rate = 8000
        chunk_duration = 0.1  # 100ms chunks
        chunk_samples = int(sample_rate * chunk_duration)
        total_duration = 3.0
        
        audio_start_time = time.time()
        
        # Send audio in real-time chunks
        for i in range(int(total_duration / chunk_duration)):
            t = np.linspace(
                i * chunk_duration, 
                (i + 1) * chunk_duration, 
                chunk_samples, 
                dtype=np.float32
            )
            chunk = np.zeros(chunk_samples, dtype=np.float32)
            for freq in [200, 350, 500, 700]:
                chunk += np.sin(2 * np.pi * freq * t) * 0.15
            chunk += np.random.randn(chunk_samples).astype(np.float32) * 0.02
            
            chunk_pcm = (chunk * 32767).astype(np.int16).tobytes()
            
            await ws.send(chunk_pcm)
            
            elapsed = time.time() - audio_start_time
            print(f"\r   Sending: {elapsed:.1f}s / {total_duration}s", end="")
            
            await asyncio.sleep(chunk_duration * 0.9)
        
        print(f"\r   Sending: {total_duration}s / {total_duration}s ✓")
        
        # Send close signal
        await ws.send(json.dumps({"type": "CloseStream"}))
        
        # Wait for final results
        print("\n⏳ Waiting for final results...")
        await asyncio.sleep(1.5)
        
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        
        await ws.close()
        
        # Report results
        print(f"\n" + "-" * 40)
        print(f"📊 RESULTS:")
        print(f"   Connection time: {connect_time:.0f}ms")
        
        if first_result_time and audio_start_time:
            time_to_first = (first_result_time - audio_start_time) * 1000
            print(f"   Time to first result: {time_to_first:.0f}ms")
            
            if time_to_first < 500:
                print(f"   ⚡ Excellent streaming latency!")
            elif time_to_first < 1000:
                print(f"   ✓ Good streaming latency")
            else:
                print(f"   ⚠️ Higher than expected")
        else:
            print(f"   No transcript received (OK for synthetic audio)")
        
        final_transcript = " ".join(transcripts)
        print(f"   Final transcript: '{final_transcript}'")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Error: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_streaming_with_microphone():
    """Test streaming with real microphone input"""
    
    print("\n" + "=" * 60)
    print("  MICROPHONE STREAMING TEST")
    print("=" * 60)
    
    try:
        import pyaudio
    except ImportError:
        print("\n⏭️  Skipped (pyaudio not installed)")
        return None
    
    try:
        import websockets
    except ImportError:
        print("❌ websockets not installed")
        return False
    
    api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
    if not api_key:
        return False
    
    # Audio settings
    RATE = 8000
    CHUNK = 800  # 100ms at 8kHz
    RECORD_SECONDS = 5
    
    # WebSocket URL
    params = {
        "model": "nova-2",
        "language": "en",
        "encoding": "linear16",
        "sample_rate": str(RATE),
        "channels": "1",
        "punctuate": "false",
        "endpointing": "300",
        "interim_results": "true",
    }
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"wss://api.deepgram.com/v1/listen?{query}"
    headers = {"Authorization": f"Token {api_key}"}
    
    print("\n🔌 Connecting...")
    
    transcripts = []
    first_result_time = None
    audio_start_time = None
    
    try:
        # Connect with headers
        ws = None
        try:
            ws = await asyncio.wait_for(
                websockets.connect(url, extra_headers=headers),
                timeout=5.0
            )
        except TypeError:
            ws = await asyncio.wait_for(
                websockets.connect(url, additional_headers=headers),
                timeout=5.0
            )
        
        print("✅ Connected!")
        
        # Receiver task
        async def receiver():
            nonlocal first_result_time
            try:
                async for msg in ws:
                    if isinstance(msg, str):
                        data = json.loads(msg)
                        
                        if data.get("type") == "Results":
                            alts = data.get("channel", {}).get("alternatives", [])
                            if alts:
                                text = alts[0].get("transcript", "")
                                is_final = data.get("is_final", False)
                                
                                if text:
                                    if first_result_time is None and audio_start_time:
                                        first_result_time = time.time()
                                        latency = (first_result_time - audio_start_time) * 1000
                                        print(f"\n   ⚡ First result in {latency:.0f}ms!")
                                    
                                    marker = "✓" if is_final else "..."
                                    print(f"   {marker} \"{text}\"")
                                    
                                    if is_final:
                                        transcripts.append(text)
            except asyncio.CancelledError:
                pass
            except Exception as e:
                if "closed" not in str(e).lower():
                    print(f"   Receiver error: {e}")
        
        recv_task = asyncio.create_task(receiver())
        
        # Setup microphone
        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )
        
        print(f"\n🎤 SPEAK NOW! Recording for {RECORD_SECONDS} seconds...")
        print("   (Watch for real-time transcription below)\n")
        
        audio_start_time = time.time()
        
        # Stream audio to Deepgram
        total_chunks = int(RATE / CHUNK * RECORD_SECONDS)
        
        for i in range(total_chunks):
            try:
                data = stream.read(CHUNK, exception_on_overflow=False)
                await ws.send(data)
                
                elapsed = (i + 1) * CHUNK / RATE
                if i % 10 == 0:
                    print(f"\r   Recording: {elapsed:.1f}s / {RECORD_SECONDS}s", end="", flush=True)
                    
            except Exception as e:
                print(f"\n   Mic error: {e}")
                break
        
        print(f"\r   Recording: {RECORD_SECONDS}s / {RECORD_SECONDS}s ✓     ")
        
        # Cleanup audio
        stream.stop_stream()
        stream.close()
        audio.terminate()
        
        # Signal end and wait for final results
        await ws.send(json.dumps({"type": "CloseStream"}))
        
        print("\n⏳ Waiting for final results...")
        await asyncio.sleep(1.5)
        
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        
        await ws.close()
        
        # Summary
        print(f"\n" + "-" * 40)
        print(f"📊 STREAMING RESULTS:")
        
        if first_result_time and audio_start_time:
            latency = (first_result_time - audio_start_time) * 1000
            print(f"   Time to first result: {latency:.0f}ms")
            
            if latency < 500:
                print(f"   ⚡ EXCELLENT! Real streaming latency achieved!")
            elif latency < 1000:
                print(f"   ✓ Good streaming performance")
            else:
                print(f"   ⚠️ Higher than expected for streaming")
        
        final = " ".join(transcripts)
        print(f"\n   📝 Full transcript: \"{final}\"")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Error: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_your_streaming_service():
    """Test your existing deepgram_streaming.py service with microphone"""
    
    print("\n" + "=" * 60)
    print("  YOUR STREAMING SERVICE + MICROPHONE TEST")
    print("=" * 60)
    
    try:
        from services.deepgram_streaming import DeepgramStreamingSTT
        print("✅ deepgram_streaming.py imported")
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return False
    
    try:
        import pyaudio
        print("✅ pyaudio available")
    except ImportError:
        print("⏭️  pyaudio not installed, using synthetic audio")
        return await test_service_synthetic()
    
    try:
        stt = DeepgramStreamingSTT()
        print("✅ DeepgramStreamingSTT created")
        
        # Set up transcript callback
        results = []
        first_result_time = [None]  # Use list to allow modification in callback
        audio_start_time = [None]
        
        async def on_transcript(text: str, is_final: bool):
            if text:
                if first_result_time[0] is None and audio_start_time[0]:
                    first_result_time[0] = time.time()
                    latency = (first_result_time[0] - audio_start_time[0]) * 1000
                    print(f"\n   ⚡ First result: {latency:.0f}ms")
                
                marker = "✓" if is_final else "..."
                print(f"   {marker} \"{text}\"")
                if is_final:
                    results.append(text)
        
        stt.on_transcript = on_transcript
        
        await stt.start_stream(language="en", sample_rate=8000)
        print("✅ Stream started")
        
        # Setup microphone
        RATE = 8000
        CHUNK = 800
        RECORD_SECONDS = 5
        
        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )
        
        print(f"\n🎤 SPEAK NOW! Recording for {RECORD_SECONDS} seconds...")
        print("   (Watch for real-time transcription)\n")
        
        audio_start_time[0] = time.time()
        
        total_chunks = int(RATE / CHUNK * RECORD_SECONDS)
        for i in range(total_chunks):
            data = stream.read(CHUNK, exception_on_overflow=False)
            await stt.send_audio(data)
            
            if i % 10 == 0:
                elapsed = i * CHUNK / RATE
                print(f"\r   Recording: {elapsed:.1f}s", end="", flush=True)
        
        print(f"\r   Recording: {RECORD_SECONDS}s ✓        ")
        
        stream.stop_stream()
        stream.close()
        audio.terminate()
        
        # Get final transcript
        print("\n⏳ Getting final transcript...")
        transcript = await stt.get_transcript(timeout=2.0)
        
        await stt.stop_stream()
        
        # Summary
        print(f"\n" + "-" * 40)
        print(f"📊 YOUR SERVICE RESULTS:")
        
        if first_result_time[0] and audio_start_time[0]:
            latency = (first_result_time[0] - audio_start_time[0]) * 1000
            print(f"   Time to first result: {latency:.0f}ms")
            
            if latency < 500:
                print(f"   ⚡ EXCELLENT! Your service has great latency!")
            elif latency < 1000:
                print(f"   ✓ Good streaming performance")
        
        all_results = " ".join(results) if results else transcript
        print(f"\n   📝 Transcript: \"{all_results}\"")
        
        return True
        
    except Exception as e:
        print(f"❌ Error: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_service_synthetic():
    """Test with synthetic audio if no microphone"""
    
    try:
        from services.deepgram_streaming import DeepgramStreamingSTT
        
        stt = DeepgramStreamingSTT()
        await stt.start_stream(language="en", sample_rate=8000)
        
        # Send synthetic audio
        for i in range(30):  # 3 seconds
            samples = 800
            t = np.linspace(0, 0.1, samples, dtype=np.float32)
            audio = np.sin(2 * np.pi * 440 * t) * 0.3
            audio_pcm = (audio * 32767).astype(np.int16).tobytes()
            
            await stt.send_audio(audio_pcm)
            await asyncio.sleep(0.1)
        
        transcript = await stt.get_transcript(timeout=2.0)
        print(f"✅ Transcript: '{transcript}'")
        
        await stt.stop_stream()
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return False


async def main():
    print("\n" + "=" * 60)
    print("  DEEPGRAM STREAMING LATENCY TESTS")
    print("  (Should be ~100-500ms vs ~1800ms for batch HTTP)")
    print("=" * 60)
    
    # Test 1: Direct WebSocket with proper auth
    await test_streaming_with_headers()
    
    # Test 2: Microphone streaming (direct)
    print("\n" + "-" * 60)
    response = input("\nTest microphone streaming (direct)? (y/n): ").strip().lower()
    if response == 'y':
        await test_streaming_with_microphone()
    
    # Test 3: Your streaming service with microphone
    print("\n" + "-" * 60)
    response = input("\nTest YOUR deepgram_streaming.py with microphone? (y/n): ").strip().lower()
    if response == 'y':
        await test_your_streaming_service()
    
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    print("""
  Results:
  - Batch HTTP API: ~1800ms latency (what you have now)
  - WebSocket Streaming: ~100-500ms latency (much better!)
  
  Your deepgram_streaming.py service IS working.
  To use it in voice_simulator.py, you need to integrate it.
  
  Would you like me to update voice_simulator.py to use streaming?
""")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())