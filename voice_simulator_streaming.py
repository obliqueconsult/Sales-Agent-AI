# voice_simulator_streaming.py - Voice Agent with STREAMING STT
"""
Voice Agent Simulator with Deepgram WebSocket Streaming STT.

Key improvement: Real-time transcription (~300-500ms) vs batch (~1800ms)

Usage:
    python voice_simulator_streaming.py --script banking_agent
    python voice_simulator_streaming.py --script sales --ptt
"""

import asyncio
import pyaudio
import numpy as np
import json
import os
import time
import threading
import audioop
import argparse
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(override=True)

from services.call_processor import CallProcessor
from services.conversation_agent import CallType

# Import streaming STT
try:
    from services.deepgram_streaming_v2 import DeepgramStreamingSTT
    STREAMING_AVAILABLE = True
    print("✅ Streaming STT available (deepgram_streaming_v2)")
except ImportError:
    try:
        from services.deepgram_streaming import DeepgramStreamingSTT
        STREAMING_AVAILABLE = True
        print("✅ Streaming STT available (deepgram_streaming)")
    except ImportError:
        STREAMING_AVAILABLE = False
        print("⚠️ Streaming STT not available")

# VAD for voice activity detection
try:
    import webrtcvad
    VAD_AVAILABLE = True
except ImportError:
    VAD_AVAILABLE = False
    print("⚠️ WebRTC VAD not available (pip install webrtcvad)")

# Keyboard for push-to-talk
try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    KEYBOARD_AVAILABLE = False


class StreamingVoiceSimulator:
    """Voice simulator with real-time streaming STT"""
    
    def __init__(
        self,
        script_path: str = None,
        script_id: str = None,
        customer_name: str = "Customer",
        customer_phone: str = "+1234567890",
        debug: bool = False,
        push_to_talk: bool = False,
        ptt_key: str = "space",
        vad_mode: int = 3,
        device_index: int = None
    ):
        # Audio settings - 8kHz for Deepgram streaming
        self.CHUNK = 800          # 100ms at 8kHz (good for streaming)
        self.RATE = 8000          # 8kHz for telephony/Deepgram
        self.FORMAT = pyaudio.paInt16
        self.CHANNELS = 1
        
        self.audio = pyaudio.PyAudio()
        self.debug = debug
        self.device_index = device_index
        
        # Push-to-talk settings
        self.push_to_talk = push_to_talk and KEYBOARD_AVAILABLE
        self.ptt_key = ptt_key
        self.ptt_active = False
        
        # VAD settings
        self.use_vad = VAD_AVAILABLE
        self.vad = None
        self.vad_mode = vad_mode
        if self.use_vad:
            # VAD needs specific frame sizes: 10, 20, or 30ms
            # At 8kHz: 80, 160, or 240 samples
            self.vad = webrtcvad.Vad(vad_mode)
            self.VAD_FRAME_MS = 30
            self.VAD_FRAME_SAMPLES = int(self.RATE * self.VAD_FRAME_MS / 1000)
        
        # Streaming STT
        self.use_streaming = STREAMING_AVAILABLE
        self.stt: DeepgramStreamingSTT = None
        self.stt_connected = False
        
        # Speech detection state
        self.is_speaking = False
        self.speech_frames = 0
        self.silence_frames = 0
        self.min_speech_frames = 5      # Need 5 speech frames to start
        self.silence_needed = 8         # ~800ms silence to end
        
        # Audio buffer for streaming
        self.audio_buffer = bytearray()
        self.max_speech_seconds = 15
        self.min_speech_bytes = self.RATE * 2 * 0.3  # Min 300ms
        
        # State flags
        self.is_listening = True
        self.is_processing = False
        self.bot_speaking = False
        
        # Echo prevention
        self.last_bot_response = ""
        self.playback_lock = threading.Lock()
        self.post_playback_delay = 0.3
        
        # Noise gate
        self.noise_floor = 500
        self.volume_threshold = 1500
        
        # Latency tracking
        self.latency_stats = {"stt": [], "llm": [], "tts": [], "total": [], "turns": 0}
        
        # Customer info
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        
        # Load script and create processor
        self.script = self._load_script(script_path, script_id)
        self.call_sid = f"SIM_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        self.processor = CallProcessor(
            call_type=CallType.OUTBOUND,
            call_sid=self.call_sid,
            script=self.script,
            customer_name=customer_name,
            customer_phone=customer_phone
        )
        
        self.audio_format = self.processor.audio_format
        self._print_init_info()

    def _load_script(self, script_path: str, script_id: str) -> dict:
        if script_path and os.path.exists(script_path):
            path = script_path
        elif script_id:
            path = f"scripts/{script_id}.json"
        else:
            path = os.getenv("DEFAULT_SCRIPT", "scripts/banking_agent.json")
        
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                script = json.load(f)
            self.script_path = path
            return script
        else:
            print(f"⚠️ Script not found: {path}")
            self.script_path = "default"
            return None

    def _print_init_info(self):
        print("\n" + "=" * 70)
        print("🎙️  STREAMING VOICE AGENT SIMULATOR")
        print("=" * 70)
        
        if self.script:
            agent = self.script.get("agent", {})
            lang = self.script.get("language", {})
            lang_str = lang.get("primary", lang) if isinstance(lang, dict) else lang
            print(f"   Script:    {self.script_path}")
            print(f"   Agent:     {agent.get('name', 'Agent')}")
            print(f"   Language:  {lang_str}")
        
        print(f"   Customer:  {self.customer_name}")
        print(f"   Call SID:  {self.call_sid}")
        print("─" * 70)
        print("   🔊 AUDIO CONFIG:")
        print(f"      Sample Rate:   {self.RATE}Hz")
        print(f"      Chunk Size:    {self.CHUNK} samples ({self.CHUNK * 1000 // self.RATE}ms)")
        print("   📊 STT CONFIG:")
        print(f"      Streaming:     {'✅ ENABLED (WebSocket)' if self.use_streaming else '❌ Disabled (Batch)'}")
        print(f"      VAD:           {'✅ Enabled (mode ' + str(self.vad_mode) + ')' if self.use_vad else '❌ Disabled'}")
        print(f"      Push-to-Talk:  {'✅ ' + self.ptt_key.upper() if self.push_to_talk else '❌ Disabled'}")
        print("=" * 70)
        
        if self.use_streaming:
            print("   ⚡ STREAMING MODE: Expect ~300-500ms STT latency")
        else:
            print("   ⚠️ BATCH MODE: Expect ~1800ms STT latency")
        
        print("=" * 70 + "\n")

    async def _init_streaming_stt(self) -> bool:
        """Initialize streaming STT connection"""
        if not self.use_streaming:
            return False
        
        try:
            self.stt = DeepgramStreamingSTT()
            
            # Get language from processor
            lang = "en"
            if hasattr(self.processor, 'language_code'):
                lang = self.processor.language_code
            
            self.stt_connected = await self.stt.start_stream(
                language=lang,
                sample_rate=self.RATE
            )
            
            if self.stt_connected:
                print("✅ Streaming STT connected")
            else:
                print("❌ Streaming STT connection failed")
            
            return self.stt_connected
            
        except Exception as e:
            print(f"❌ Streaming STT init error: {e}")
            self.use_streaming = False
            return False

    async def _ensure_stt_connected(self) -> bool:
        """Ensure STT is connected, reconnect if needed"""
        if self.stt and self.stt.is_connected:
            return True
        return await self._init_streaming_stt()

    def get_rms(self, data: bytes) -> float:
        """Calculate RMS volume of audio"""
        arr = np.frombuffer(data, dtype=np.int16)
        return np.sqrt(np.mean(arr.astype(float) ** 2))

    def is_speech_vad(self, data: bytes) -> bool:
        """Use WebRTC VAD to detect speech in 30ms frames"""
        if not self.vad:
            return True
        
        try:
            # VAD needs exactly 30ms at 8kHz = 240 samples = 480 bytes
            frame_bytes = self.VAD_FRAME_SAMPLES * 2
            
            # Check each 30ms frame in the chunk
            speech_detected = False
            for i in range(0, len(data) - frame_bytes + 1, frame_bytes):
                frame = data[i:i + frame_bytes]
                if len(frame) == frame_bytes:
                    if self.vad.is_speech(frame, self.RATE):
                        speech_detected = True
                        break
            
            return speech_detected
        except Exception:
            return True

    def is_speech(self, data: bytes) -> bool:
        """Combined speech detection"""
        # Push-to-talk override
        if self.push_to_talk and not self.ptt_active:
            return False
        
        # Volume check first (fast)
        rms = self.get_rms(data)
        if rms < self.volume_threshold:
            return False
        
        # VAD check (more accurate)
        if self.use_vad:
            return self.is_speech_vad(data)
        
        return True

    def is_echo(self, text: str) -> bool:
        """Check if text is echo of bot response"""
        if not self.last_bot_response:
            return False
        
        t = text.lower().strip()
        b = self.last_bot_response.lower().strip()
        
        # Common answers that shouldn't be filtered
        common = ["yes", "no", "yeah", "nope", "sure", "okay", "thanks", "bye", "hello"]
        if t in common:
            return False
        
        # Check for substantial substring
        if len(t.split()) <= 3 and t in b:
            if len(t) >= len(b) * 0.4:
                return True
        
        return False

    def is_hallucination(self, text: str) -> bool:
        """Filter STT hallucinations"""
        if not text or len(text.strip()) < 2:
            return True
        
        t = text.lower().strip()
        hallucinations = [
            "music", "thank you for watching", "subscribe", 
            "you", "the", "a", "um", "uh", "hmm", "."
        ]
        return t in hallucinations

    def play_audio_blocking(self, audio_bytes: bytes):
        """Play TTS audio, blocking until done"""
        with self.playback_lock:
            self.bot_speaking = True
            
            try:
                # Convert ulaw to PCM if needed
                if self.audio_format == "ulaw":
                    pcm = audioop.ulaw2lin(audio_bytes, 2)
                else:
                    pcm = audio_bytes
                
                # Play at 8kHz
                out_stream = self.audio.open(
                    format=self.FORMAT,
                    channels=1,
                    rate=8000,
                    output=True
                )
                
                # Play in chunks
                for i in range(0, len(pcm), 1024):
                    out_stream.write(pcm[i:i + 1024])
                
                out_stream.close()
                time.sleep(self.post_playback_delay)
                
            except Exception as e:
                print(f"   ❌ Playback error: {e}")
            
            finally:
                self.bot_speaking = False

    async def process_speech_streaming(self) -> str:
        """Get transcript from streaming STT"""
        if not self.stt or not self.stt.is_connected:
            return ""
        
        try:
            # Finalize and get transcript
            transcript = await self.stt.finalize()
            
            # Get latency if available
            latency = self.stt.get_latency_ms()
            if latency:
                print(f"   ⚡ STT Latency: {latency:.0f}ms")
            
            # Reset for next utterance
            await self.stt.reset()
            
            return transcript.strip()
            
        except Exception as e:
            print(f"   ❌ STT error: {e}")
            return ""

    async def process_speech_batch(self, audio_data: bytes) -> str:
        """Fallback: batch STT processing"""
        if len(audio_data) < self.min_speech_bytes:
            return ""
        
        try:
            lang = "en"
            if hasattr(self.processor, 'language_code'):
                lang = self.processor.language_code
            
            text = await asyncio.wait_for(
                self.processor.translate_audio_to_english(audio_data, source_language=lang),
                timeout=10.0
            )
            return text.strip() if text else ""
            
        except Exception as e:
            print(f"   ❌ Batch STT error: {e}")
            return ""

    async def handle_user_turn(self, transcript: str):
        """Process user speech and generate response"""
        if self.is_processing:
            return
        
        self.is_processing = True
        turn_start = time.time()
        
        try:
            print(f"\n{'─' * 60}")
            print(f"👤 You: \"{transcript}\"")
            
            # Save to history
            await self.processor.save_message("customer", transcript)
            await self.processor.add_to_history("user", transcript)
            
            # Get LLM response
            print(f"   🤖 Thinking...")
            llm_start = time.time()
            
            response = await asyncio.wait_for(
                self.processor.get_agent_response(transcript),
                timeout=15.0
            )
            
            llm_ms = (time.time() - llm_start) * 1000
            print(f"   ⏱️ LLM: {llm_ms:.0f}ms")
            print(f"   🤖 Agent: \"{response}\"")
            
            self.last_bot_response = response
            await self.processor.save_message("bot", response)
            await self.processor.add_to_history("assistant", response)
            
            # Generate TTS
            print(f"   🔊 Generating audio...")
            tts_start = time.time()
            
            audio = await asyncio.wait_for(
                self.processor.synthesize_speech(response),
                timeout=10.0
            )
            
            tts_ms = (time.time() - tts_start) * 1000
            print(f"   ⏱️ TTS: {tts_ms:.0f}ms")
            
            # Play audio
            print(f"   🔊 Playing...")
            self.play_audio_blocking(audio)
            
            # Stats
            total_ms = (time.time() - turn_start) * 1000
            self.latency_stats["llm"].append(llm_ms)
            self.latency_stats["tts"].append(tts_ms)
            self.latency_stats["total"].append(total_ms)
            self.latency_stats["turns"] += 1
            
            print(f"   ⏱️ TOTAL: {total_ms:.0f}ms")
            print(f"{'─' * 60}")
            
            # Check for call end
            if hasattr(self.processor, 'agent'):
                stage = str(getattr(self.processor.agent, 'current_stage', ''))
                if "closing" in stage.lower():
                    print("\n✅ Conversation complete!")
                    self.is_listening = False
            
        except asyncio.TimeoutError:
            print(f"   ❌ Timeout!")
        except Exception as e:
            print(f"   ❌ Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.is_processing = False
            if self.is_listening:
                print("\n🎤 Listening...\n")

    async def calibrate_microphone(self, stream) -> float:
        """Calibrate noise floor"""
        print("🔊 Calibrating (2 seconds) - BE SILENT!")
        
        samples = []
        for _ in range(int(self.RATE / self.CHUNK * 2)):
            data = stream.read(self.CHUNK, exception_on_overflow=False)
            rms = self.get_rms(data)
            samples.append(rms)
        
        sorted_samples = sorted(samples)
        median = sorted_samples[len(sorted_samples) // 2]
        p95 = sorted_samples[int(len(sorted_samples) * 0.95)]
        
        self.noise_floor = median
        threshold = max(p95 * 2.5, 800)
        threshold = min(threshold, 4000)
        
        print(f"   Noise floor: {median:.0f}")
        print(f"   Threshold: {threshold:.0f}")
        
        return threshold

    def setup_ptt_listener(self):
        """Setup push-to-talk"""
        if not self.push_to_talk or not KEYBOARD_AVAILABLE:
            return
        
        def on_press(event):
            if event.name == self.ptt_key and not self.ptt_active:
                self.ptt_active = True
                print("🎤 [RECORDING]", end=" ", flush=True)
        
        def on_release(event):
            if event.name == self.ptt_key and self.ptt_active:
                self.ptt_active = False
                print("[STOPPED]")
        
        keyboard.on_press(on_press)
        keyboard.on_release(on_release)

    async def listen(self):
        """Main listening loop with streaming STT"""
        
        # List audio devices
        print("🎤 Available input devices:")
        for i in range(self.audio.get_device_count()):
            info = self.audio.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0:
                marker = " ← SELECTED" if self.device_index == i else ""
                print(f"   [{i}] {info['name']}{marker}")
        print()
        
        # Open microphone
        try:
            stream_kwargs = {
                "format": self.FORMAT,
                "channels": self.CHANNELS,
                "rate": self.RATE,
                "input": True,
                "frames_per_buffer": self.CHUNK
            }
            if self.device_index is not None:
                stream_kwargs["input_device_index"] = self.device_index
            
            stream = self.audio.open(**stream_kwargs)
        except Exception as e:
            print(f"❌ Could not open microphone: {e}")
            return
        
        # Setup
        self.setup_ptt_listener()
        self.volume_threshold = await self.calibrate_microphone(stream)
        
        # Initialize streaming STT
        if self.use_streaming:
            await self._init_streaming_stt()
        
        print("\n" + "=" * 60)
        print("🎤 LISTENING - Speak clearly!")
        if self.use_streaming:
            print("   ⚡ Streaming STT active")
        print("=" * 60 + "\n")
        
        try:
            while self.is_listening:
                try:
                    data = stream.read(self.CHUNK, exception_on_overflow=False)
                except:
                    await asyncio.sleep(0.01)
                    continue
                
                # Skip if bot is speaking or processing
                if self.bot_speaking or self.is_processing:
                    # Send keepalive to streaming STT
                    if self.stt and self.stt.is_connected:
                        await self.stt.send_keepalive()
                    await asyncio.sleep(0.01)
                    continue
                
                # Check for speech
                is_speech = self.is_speech(data)
                
                if is_speech:
                    self.speech_frames += 1
                    self.silence_frames = 0
                    
                    # Start of speech
                    if not self.is_speaking and self.speech_frames >= self.min_speech_frames:
                        print("🗣️ Speech detected...")
                        self.is_speaking = True
                        self.audio_buffer.clear()
                        
                        # Ensure STT connected
                        if self.use_streaming:
                            await self._ensure_stt_connected()
                    
                    # During speech - stream audio
                    if self.is_speaking:
                        self.audio_buffer.extend(data)
                        
                        # Stream to Deepgram
                        if self.use_streaming and self.stt and self.stt.is_connected:
                            await self.stt.send_audio(data)
                        
                        # Check max length
                        if len(self.audio_buffer) >= self.RATE * 2 * self.max_speech_seconds:
                            print(f"   ⏹️ Max length reached")
                            await self._end_speech()
                
                else:
                    self.silence_frames += 1
                    
                    # Reset speech counter after silence
                    if self.silence_frames > 3:
                        self.speech_frames = 0
                    
                    # End of speech detection
                    if self.is_speaking:
                        self.audio_buffer.extend(data)
                        
                        # Stream silence too (for Deepgram endpointing)
                        if self.use_streaming and self.stt and self.stt.is_connected:
                            await self.stt.send_audio(data)
                        
                        if self.silence_frames >= self.silence_needed:
                            if len(self.audio_buffer) >= self.min_speech_bytes:
                                await self._end_speech()
                            else:
                                print("   ⚠️ Too short, ignoring")
                                self._reset_speech_state()
                
                await asyncio.sleep(0.001)
                
        except KeyboardInterrupt:
            pass
        finally:
            stream.stop_stream()
            stream.close()

    async def _end_speech(self):
        """Handle end of speech - get transcript and process"""
        print(f"✋ End of speech ({len(self.audio_buffer) // 1024}KB)")
        
        stt_start = time.time()
        
        # Get transcript
        if self.use_streaming and self.stt:
            transcript = await self.process_speech_streaming()
        else:
            transcript = await self.process_speech_batch(bytes(self.audio_buffer))
        
        stt_ms = (time.time() - stt_start) * 1000
        self.latency_stats["stt"].append(stt_ms)
        
        # Reset state
        self._reset_speech_state()
        
        # Process if valid
        if transcript and not self.is_hallucination(transcript) and not self.is_echo(transcript):
            await self.handle_user_turn(transcript)
        else:
            if transcript:
                print(f"   ⚠️ Filtered: '{transcript}'")
            print("\n🎤 Listening...\n")

    def _reset_speech_state(self):
        """Reset speech detection state"""
        self.is_speaking = False
        self.speech_frames = 0
        self.silence_frames = 0
        self.audio_buffer.clear()

    async def run(self):
        """Main entry point"""
        try:
            # Play opening message
            opening = self.processor.get_opening_message(self.customer_name, self.customer_phone)
            print(f"🤖 Agent: \"{opening}\"\n")
            
            self.last_bot_response = opening
            await self.processor.add_to_history("assistant", opening)
            await self.processor.save_message("bot", opening)
            
            print("🔊 Generating opening audio...")
            audio = await self.processor.synthesize_speech(opening)
            
            print("🔊 Playing opening...")
            self.play_audio_blocking(audio)
            
            # Start listening
            await self.listen()
            
        except KeyboardInterrupt:
            print("\n\n⏹️ Stopping...")
        finally:
            self._print_summary()
            await self._cleanup()

    def _print_summary(self):
        """Print session statistics"""
        stats = self.latency_stats
        if stats["turns"] == 0:
            return
        
        def avg(lst):
            return sum(lst) / len(lst) if lst else 0
        
        print("\n" + "=" * 50)
        print("📊 SESSION SUMMARY")
        print("=" * 50)
        print(f"   Turns: {stats['turns']}")
        print(f"   Avg STT:   {avg(stats['stt']):>6.0f}ms")
        print(f"   Avg LLM:   {avg(stats['llm']):>6.0f}ms")
        print(f"   Avg TTS:   {avg(stats['tts']):>6.0f}ms")
        print(f"   Avg Total: {avg(stats['total']):>6.0f}ms")
        print("=" * 50 + "\n")

    async def _cleanup(self):
        """Cleanup resources"""
        try:
            if self.stt:
                await self.stt.stop_stream()
        except:
            pass
        
        try:
            self.audio.terminate()
        except:
            pass
        
        try:
            if hasattr(self.processor, 'close'):
                self.processor.close()
        except:
            pass
        
        print("✅ Simulator closed")


async def main():
    parser = argparse.ArgumentParser(
        description="Streaming Voice Agent Simulator",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument("--script", "-s", type=str, help="Script ID")
    parser.add_argument("--script-path", "-p", type=str, help="Script path")
    parser.add_argument("--name", "-n", type=str, default="Customer")
    parser.add_argument("--debug", "-d", action="store_true")
    parser.add_argument("--ptt", action="store_true", help="Push-to-talk mode")
    parser.add_argument("--ptt-key", type=str, default="space")
    parser.add_argument("--vad-mode", type=int, default=3, choices=[0, 1, 2, 3])
    parser.add_argument("--device", type=int, help="Microphone device index")
    parser.add_argument("--no-streaming", action="store_true", help="Disable streaming STT")
    
    args = parser.parse_args()
    
    # Override streaming if requested
    global STREAMING_AVAILABLE
    if args.no_streaming:
        STREAMING_AVAILABLE = False
        print("⚠️ Streaming STT disabled by --no-streaming flag")
    
    sim = StreamingVoiceSimulator(
        script_path=args.script_path,
        script_id=args.script,
        customer_name=args.name,
        debug=args.debug,
        push_to_talk=args.ptt,
        ptt_key=args.ptt_key,
        vad_mode=args.vad_mode,
        device_index=args.device
    )
    
    await sim.run()


if __name__ == "__main__":
    asyncio.run(main())