#!/usr/bin/env python3
# test_deepgram_tts.py - Comprehensive test suite for Deepgram Streaming TTS
"""
Test script for Deepgram Aura Streaming TTS

Run tests:
    python test_deepgram_tts.py              # Run all tests
    python test_deepgram_tts.py --play       # Play audio through speakers
    python test_deepgram_tts.py --save       # Save audio files
    python test_deepgram_tts.py --voice aura-orion-en  # Test specific voice
    python test_deepgram_tts.py --benchmark  # Run latency benchmark

Requirements:
    pip install websockets httpx python-dotenv
    
    # Optional for audio playback:
    pip install pyaudio numpy
"""

import os
import sys
import time
import asyncio
import argparse
import statistics
from datetime import datetime
from typing import List, Dict, Optional
from dotenv import load_dotenv

load_dotenv(override=True)

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import the TTS service
try:
    from services.deepgram_tts_streaming import (
        DeepgramStreamingTTS,
        DeepgramTTSService,
        AURA_VOICES,
        create_deepgram_tts
    )
    TTS_AVAILABLE = True
except ImportError as e:
    print(f"❌ Failed to import DeepgramStreamingTTS: {e}")
    print("   Make sure deepgram_tts_streaming.py is in services/")
    TTS_AVAILABLE = False

# Optional: Audio playback
try:
    import pyaudio
    import numpy as np
    AUDIO_AVAILABLE = True
except ImportError:
    AUDIO_AVAILABLE = False


class TTSTestRunner:
    """Test runner for Deepgram TTS"""
    
    def __init__(self, voice: str = None, play_audio: bool = False, save_audio: bool = False):
        self.voice = voice
        self.play_audio = play_audio and AUDIO_AVAILABLE
        self.save_audio = save_audio
        self.results: List[Dict] = []
        
        if play_audio and not AUDIO_AVAILABLE:
            print("⚠️ Audio playback requested but pyaudio not available")
            print("   Install with: pip install pyaudio numpy")
    
    def _play_audio_bytes(self, audio_bytes: bytes, encoding: str = "mulaw", sample_rate: int = 8000):
        """Play audio through speakers"""
        if not AUDIO_AVAILABLE:
            return
        
        try:
            import audioop
            
            # Convert mulaw to linear16 if needed
            if encoding in ["mulaw", "ulaw"]:
                pcm = audioop.ulaw2lin(audio_bytes, 2)
            elif encoding == "alaw":
                pcm = audioop.alaw2lin(audio_bytes, 2)
            else:
                pcm = audio_bytes
            
            # Play audio
            p = pyaudio.PyAudio()
            stream = p.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=sample_rate,
                output=True
            )
            
            # Play in chunks
            chunk_size = 1024
            for i in range(0, len(pcm), chunk_size):
                stream.write(pcm[i:i+chunk_size])
            
            stream.stop_stream()
            stream.close()
            p.terminate()
            
        except Exception as e:
            print(f"   ⚠️ Playback error: {e}")
    
    def _save_audio_file(self, audio_bytes: bytes, filename: str, encoding: str = "mulaw"):
        """Save audio to file"""
        try:
            import wave
            import audioop
            
            # Convert to linear16 for WAV
            if encoding in ["mulaw", "ulaw"]:
                pcm = audioop.ulaw2lin(audio_bytes, 2)
            elif encoding == "alaw":
                pcm = audioop.alaw2lin(audio_bytes, 2)
            else:
                pcm = audio_bytes
            
            # Save as WAV
            wav_filename = filename if filename.endswith('.wav') else f"{filename}.wav"
            with wave.open(wav_filename, 'wb') as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)  # 16-bit
                wav_file.setframerate(8000)
                wav_file.writeframes(pcm)
            
            print(f"   💾 Saved: {wav_filename}")
            
        except Exception as e:
            print(f"   ⚠️ Save error: {e}")
    
    async def test_basic_synthesis(self, tts: DeepgramStreamingTTS) -> bool:
        """Test basic text-to-speech synthesis"""
        print("\n" + "─" * 50)
        print("📝 TEST 1: Basic Synthesis")
        print("─" * 50)
        
        test_text = "Hello! This is a basic test of Deepgram text to speech."
        print(f"   Text: '{test_text}'")
        
        try:
            start = time.time()
            audio = await tts.synthesize(test_text)
            elapsed = (time.time() - start) * 1000
            
            if not audio or len(audio) < 100:
                print(f"   ❌ FAILED: No audio data returned")
                return False
            
            print(f"   ✅ PASSED: {len(audio)} bytes in {elapsed:.0f}ms")
            
            self.results.append({
                "test": "basic_synthesis",
                "passed": True,
                "latency_ms": elapsed,
                "audio_bytes": len(audio)
            })
            
            if self.play_audio:
                print(f"   🔊 Playing audio...")
                self._play_audio_bytes(audio, tts.encoding, tts.sample_rate)
            
            if self.save_audio:
                self._save_audio_file(audio, "test_basic.wav", tts.encoding)
            
            return True
            
        except Exception as e:
            print(f"   ❌ FAILED: {type(e).__name__}: {e}")
            self.results.append({"test": "basic_synthesis", "passed": False, "error": str(e)})
            return False
    
    async def test_streaming_synthesis(self, tts: DeepgramStreamingTTS) -> bool:
        """Test streaming synthesis with TTFB measurement"""
        print("\n" + "─" * 50)
        print("📝 TEST 2: Streaming Synthesis (TTFB)")
        print("─" * 50)
        
        test_text = "This tests streaming synthesis. Audio chunks arrive as they are generated."
        print(f"   Text: '{test_text}'")
        
        try:
            start = time.time()
            chunks = []
            first_chunk_time = None
            
            async for chunk in tts.synthesize_stream(test_text):
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                chunks.append(chunk)
            
            total_time = (time.time() - start) * 1000
            ttfb = (first_chunk_time - start) * 1000 if first_chunk_time else total_time
            total_bytes = sum(len(c) for c in chunks)
            
            print(f"   ⚡ TTFB (Time to First Byte): {ttfb:.0f}ms")
            print(f"   📊 Total: {len(chunks)} chunks, {total_bytes} bytes in {total_time:.0f}ms")
            
            # TTFB should be under 300ms for streaming to be effective
            if ttfb > 300:
                print(f"   ⚠️ WARNING: TTFB > 300ms - network latency may be high")
            
            if len(chunks) < 1 or total_bytes < 100:
                print(f"   ❌ FAILED: Insufficient audio data")
                return False
            
            print(f"   ✅ PASSED")
            
            self.results.append({
                "test": "streaming_synthesis",
                "passed": True,
                "ttfb_ms": ttfb,
                "total_ms": total_time,
                "chunks": len(chunks),
                "audio_bytes": total_bytes
            })
            
            if self.play_audio:
                print(f"   🔊 Playing audio...")
                audio = b"".join(chunks)
                self._play_audio_bytes(audio, tts.encoding, tts.sample_rate)
            
            if self.save_audio:
                audio = b"".join(chunks)
                self._save_audio_file(audio, "test_streaming.wav", tts.encoding)
            
            return True
            
        except Exception as e:
            print(f"   ❌ FAILED: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            self.results.append({"test": "streaming_synthesis", "passed": False, "error": str(e)})
            return False
    
    async def test_batch_synthesis(self, tts: DeepgramStreamingTTS) -> bool:
        """Test batch (non-streaming) synthesis"""
        print("\n" + "─" * 50)
        print("📝 TEST 3: Batch Synthesis")
        print("─" * 50)
        
        test_text = "Testing the batch synthesis method."
        print(f"   Text: '{test_text}'")
        
        try:
            start = time.time()
            audio = await tts.synthesize_batch(test_text)
            elapsed = (time.time() - start) * 1000
            
            if not audio or len(audio) < 100:
                print(f"   ❌ FAILED: No audio data returned")
                return False
            
            print(f"   ✅ PASSED: {len(audio)} bytes in {elapsed:.0f}ms")
            
            self.results.append({
                "test": "batch_synthesis",
                "passed": True,
                "latency_ms": elapsed,
                "audio_bytes": len(audio)
            })
            
            return True
            
        except Exception as e:
            print(f"   ❌ FAILED: {type(e).__name__}: {e}")
            self.results.append({"test": "batch_synthesis", "passed": False, "error": str(e)})
            return False
    
    async def test_different_voices(self, tts: DeepgramStreamingTTS) -> bool:
        """Test different Aura voices"""
        print("\n" + "─" * 50)
        print("📝 TEST 4: Different Voices")
        print("─" * 50)
        
        test_voices = [
            ("aura-asteria-en", "Female, American"),
            ("aura-orion-en", "Male, American"),
            ("aura-athena-en", "Female, British"),
        ]
        
        test_text = "Hello, testing this voice."
        all_passed = True
        
        for voice_id, description in test_voices:
            print(f"\n   🎤 Testing: {voice_id} ({description})")
            
            try:
                start = time.time()
                chunks = []
                first_chunk_time = None
                
                async for chunk in tts.synthesize_stream(test_text, voice=voice_id):
                    if first_chunk_time is None:
                        first_chunk_time = time.time()
                    chunks.append(chunk)
                
                ttfb = (first_chunk_time - start) * 1000 if first_chunk_time else 0
                total_bytes = sum(len(c) for c in chunks)
                
                print(f"      ⚡ TTFB: {ttfb:.0f}ms, {total_bytes} bytes")
                
                if total_bytes < 100:
                    print(f"      ❌ FAILED")
                    all_passed = False
                else:
                    print(f"      ✅ PASSED")
                    
                    if self.play_audio:
                        print(f"      🔊 Playing...")
                        audio = b"".join(chunks)
                        self._play_audio_bytes(audio, tts.encoding, tts.sample_rate)
                
            except Exception as e:
                print(f"      ❌ FAILED: {e}")
                all_passed = False
        
        self.results.append({"test": "different_voices", "passed": all_passed})
        return all_passed
    
    async def test_empty_and_edge_cases(self, tts: DeepgramStreamingTTS) -> bool:
        """Test edge cases"""
        print("\n" + "─" * 50)
        print("📝 TEST 5: Edge Cases")
        print("─" * 50)
        
        test_cases = [
            ("Empty string", ""),
            ("Whitespace only", "   "),
            ("Single word", "Hello"),
            ("Numbers", "1 2 3 4 5"),
            ("Punctuation", "Hello! How are you? I'm fine, thanks."),
            ("Long text", "This is a longer piece of text that tests how the system handles multiple sentences. " * 3),
        ]
        
        all_passed = True
        
        for name, text in test_cases:
            print(f"\n   📋 Testing: {name}")
            
            try:
                start = time.time()
                audio = await tts.synthesize(text)
                elapsed = (time.time() - start) * 1000
                
                if name in ["Empty string", "Whitespace only"]:
                    # Should return empty for empty input
                    if len(audio) == 0:
                        print(f"      ✅ PASSED: Correctly returned empty")
                    else:
                        print(f"      ⚠️ Returned {len(audio)} bytes for empty input")
                else:
                    if len(audio) > 0:
                        print(f"      ✅ PASSED: {len(audio)} bytes in {elapsed:.0f}ms")
                    else:
                        print(f"      ❌ FAILED: No audio returned")
                        all_passed = False
                        
            except Exception as e:
                if name in ["Empty string", "Whitespace only"]:
                    print(f"      ✅ PASSED: Correctly handled empty input")
                else:
                    print(f"      ❌ FAILED: {e}")
                    all_passed = False
        
        self.results.append({"test": "edge_cases", "passed": all_passed})
        return all_passed
    
    async def run_benchmark(self, tts: DeepgramStreamingTTS, iterations: int = 10) -> None:
        """Run latency benchmark"""
        print("\n" + "=" * 60)
        print("📊 LATENCY BENCHMARK")
        print("=" * 60)
        
        test_texts = [
            ("Short", "Hello there!"),
            ("Medium", "This is a medium length sentence to test the text to speech system."),
            ("Long", "This is a longer piece of text that contains multiple sentences. It should take a bit longer to synthesize. The purpose is to measure how latency scales with input length."),
        ]
        
        for text_type, text in test_texts:
            print(f"\n📝 {text_type} text ({len(text)} chars)")
            print(f"   '{text[:50]}{'...' if len(text) > 50 else ''}'")
            
            ttfb_times = []
            total_times = []
            
            for i in range(iterations):
                start = time.time()
                first_chunk_time = None
                
                async for chunk in tts.synthesize_stream(text):
                    if first_chunk_time is None:
                        first_chunk_time = time.time()
                
                total_time = (time.time() - start) * 1000
                ttfb = (first_chunk_time - start) * 1000 if first_chunk_time else total_time
                
                ttfb_times.append(ttfb)
                total_times.append(total_time)
                
                print(f"   [{i+1}/{iterations}] TTFB: {ttfb:.0f}ms, Total: {total_time:.0f}ms")
            
            # Calculate statistics
            print(f"\n   📊 Statistics ({iterations} iterations):")
            print(f"      TTFB  - Min: {min(ttfb_times):.0f}ms, Max: {max(ttfb_times):.0f}ms, Avg: {statistics.mean(ttfb_times):.0f}ms, Median: {statistics.median(ttfb_times):.0f}ms")
            print(f"      Total - Min: {min(total_times):.0f}ms, Max: {max(total_times):.0f}ms, Avg: {statistics.mean(total_times):.0f}ms, Median: {statistics.median(total_times):.0f}ms")
            
            if len(ttfb_times) > 1:
                print(f"      StdDev TTFB: {statistics.stdev(ttfb_times):.0f}ms")
    
    async def run_all_tests(self) -> bool:
        """Run all tests"""
        print("\n" + "=" * 60)
        print("🧪 DEEPGRAM STREAMING TTS TEST SUITE")
        print("=" * 60)
        print(f"   Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"   Voice: {self.voice or 'default (aura-asteria-en)'}")
        print(f"   Play audio: {self.play_audio}")
        print(f"   Save audio: {self.save_audio}")
        
        # Check API key
        api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
        if not api_key:
            print("\n❌ DEEPGRAM_API_KEY not set!")
            print("   Set it in .env file or environment variable")
            return False
        
        print(f"   API Key: {'*' * 10}...{api_key[-4:]}")
        
        try:
            # Initialize TTS
            tts = DeepgramStreamingTTS(voice=self.voice)
            
            # Run tests
            results = []
            results.append(await self.test_basic_synthesis(tts))
            results.append(await self.test_streaming_synthesis(tts))
            results.append(await self.test_batch_synthesis(tts))
            results.append(await self.test_different_voices(tts))
            results.append(await self.test_empty_and_edge_cases(tts))
            
            # Summary
            passed = sum(results)
            total = len(results)
            
            print("\n" + "=" * 60)
            print("📊 TEST SUMMARY")
            print("=" * 60)
            print(f"   Passed: {passed}/{total}")
            print(f"   Stats: {tts.get_stats()}")
            
            if passed == total:
                print("\n✅ ALL TESTS PASSED!")
            else:
                print(f"\n❌ {total - passed} TEST(S) FAILED")
            
            return passed == total
            
        except Exception as e:
            print(f"\n❌ Test suite failed: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return False


def main():
    parser = argparse.ArgumentParser(
        description="Test Deepgram Streaming TTS",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python test_deepgram_tts.py              # Run all tests
  python test_deepgram_tts.py --play       # Play audio through speakers
  python test_deepgram_tts.py --save       # Save audio files
  python test_deepgram_tts.py --voice aura-orion-en  # Test specific voice
  python test_deepgram_tts.py --benchmark  # Run latency benchmark
  python test_deepgram_tts.py --list-voices  # List available voices
        """
    )
    
    parser.add_argument("--play", "-p", action="store_true", help="Play audio through speakers")
    parser.add_argument("--save", "-s", action="store_true", help="Save audio to files")
    parser.add_argument("--voice", "-v", type=str, help="Voice to test (e.g., aura-orion-en)")
    parser.add_argument("--benchmark", "-b", action="store_true", help="Run latency benchmark")
    parser.add_argument("--iterations", "-i", type=int, default=10, help="Benchmark iterations")
    parser.add_argument("--list-voices", action="store_true", help="List available voices")
    
    args = parser.parse_args()
    
    if not TTS_AVAILABLE:
        print("❌ TTS service not available")
        sys.exit(1)
    
    if args.list_voices:
        print("\n🎤 Available Deepgram Aura Voices:")
        print("─" * 40)
        for voice in AURA_VOICES:
            print(f"   • {voice}")
        print()
        return
    
    runner = TTSTestRunner(
        voice=args.voice,
        play_audio=args.play,
        save_audio=args.save
    )
    
    async def run():
        if args.benchmark:
            tts = DeepgramStreamingTTS(voice=args.voice)
            await runner.run_benchmark(tts, iterations=args.iterations)
        else:
            success = await runner.run_all_tests()
            sys.exit(0 if success else 1)
    
    asyncio.run(run())


if __name__ == "__main__":
    main()