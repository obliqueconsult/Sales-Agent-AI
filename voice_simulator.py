# voice_simulator.py - Local Voice Agent Simulator with Noise Filtering
"""
Voice Agent Simulator with PUSH-TO-TALK and VAD for noisy environments.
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

# Try to import VAD
try:
    import webrtcvad
    VAD_AVAILABLE = True
    print("✅ WebRTC VAD available")
except ImportError:
    VAD_AVAILABLE = False
    print("⚠️ WebRTC VAD not available (pip install webrtcvad)")

# Try to import keyboard for push-to-talk
try:
    import keyboard
    KEYBOARD_AVAILABLE = True
    print("✅ Keyboard module available")
except ImportError:
    KEYBOARD_AVAILABLE = False
    print("⚠️ Keyboard module not available (pip install keyboard)")


class VoiceSimulator:
    def __init__(
        self,
        script_path: str = None,
        script_id: str = None,
        customer_name: str = "Customer",
        customer_phone: str = "+1234567890",
        debug: bool = False,
        push_to_talk: bool = False,
        ptt_key: str = "space",
        vad_mode: int = 3,  # 0-3, higher = more aggressive filtering
        device_index: int = None
    ):
        # Audio settings
        self.CHUNK = 480  # 30ms at 16kHz (required for VAD)
        self.RATE = 16000  # 16kHz for better VAD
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
        self.vad_mode = vad_mode  # 0=least aggressive, 3=most aggressive
        if self.use_vad:
            self.vad = webrtcvad.Vad(vad_mode)
        
        # Speech detection
        self.buffer = bytearray()
        self.speaking = False
        self.silence_count = 0
        self.silence_needed = 20  # ~600ms silence
        self.speech_count = 0
        self.min_speech_frames = 10  # Need 10 speech frames to start
        
        # Noise gate settings
        self.noise_floor = 500
        self.volume_threshold = 1500  # High default threshold
        self.speech_threshold_multiplier = 3.0  # Speech must be 3x noise floor
        
        # Recording limits
        self.max_recording_seconds = 15
        self.max_recording_bytes = self.RATE * 2 * self.max_recording_seconds
        self.min_recording_bytes = self.RATE * 2 * 0.5  # Min 0.5 seconds
        self.recording_start_time = 0
        
        # State flags
        self.is_listening = True
        self.is_processing = False
        self.bot_speaking = False
        
        # Echo prevention
        self.last_bot_response = ""
        self.playback_lock = threading.Lock()
        self.post_playback_delay = 0.5
        
        # Latency tracking
        self.latency_stats = {"stt": [], "llm": [], "tts": [], "total": [], "turns": 0}
        
        # Customer info
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        
        # Load script
        self.script = self._load_script(script_path, script_id)
        
        # Create processor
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
        print("\n" + "="*70)
        print("🎙️  VOICE AGENT SIMULATOR (Noise Filtered)")
        print("="*70)
        
        if self.script:
            agent = self.script.get("agent", {})
            lang = self.script.get("language", {})
            lang_str = lang.get("primary", lang) if isinstance(lang, dict) else lang
            print(f"   Script:    {self.script_path}")
            print(f"   Agent:     {agent.get('name', 'Agent')}")
            print(f"   Language:  {lang_str}")
        
        print(f"   Customer:  {self.customer_name}")
        print(f"   Call SID:  {self.call_sid}")
        print("─"*70)
        print("   🔊 NOISE FILTERING:")
        print(f"      VAD:           {'✅ Enabled (mode {self.vad_mode})' if self.use_vad else '❌ Disabled'}")
        print(f"      Push-to-Talk:  {'✅ Enabled (hold ' + self.ptt_key.upper() + ')' if self.push_to_talk else '❌ Disabled'}")
        print("="*70)
        
        if self.push_to_talk:
            print(f"   🎯 PUSH-TO-TALK MODE: Hold [{self.ptt_key.upper()}] while speaking!")
        else:
            print("   💡 TIP: Use --ptt for push-to-talk in noisy environments")
        
        print("="*70 + "\n")
    
    def get_rms(self, data: bytes) -> float:
        arr = np.frombuffer(data, dtype=np.int16)
        return np.sqrt(np.mean(arr.astype(float)**2))
    
    def is_speech_vad(self, data: bytes) -> bool:
        """Use WebRTC VAD to detect speech"""
        if not self.vad:
            return True
        
        try:
            # VAD requires specific frame sizes: 10, 20, or 30ms
            # At 16kHz: 160, 320, or 480 samples
            return self.vad.is_speech(data, self.RATE)
        except Exception:
            return True
    
    def is_speech_energy(self, data: bytes) -> bool:
        """Energy-based speech detection"""
        rms = self.get_rms(data)
        return rms >= self.volume_threshold
    
    def is_speech(self, data: bytes) -> bool:
        """Combined speech detection"""
        # Push-to-talk mode - only listen when key is held
        if self.push_to_talk:
            if not self.ptt_active:
                return False
        
        # Energy check first (fast)
        if not self.is_speech_energy(data):
            return False
        
        # VAD check (more accurate)
        if self.use_vad:
            return self.is_speech_vad(data)
        
        return True
    
    def resample_to_8k(self, audio: bytes) -> bytes:
        """Resample 16kHz audio to 8kHz for STT/TTS"""
        arr = np.frombuffer(audio, dtype=np.int16)
        # Simple decimation by 2
        resampled = arr[::2]
        return resampled.tobytes()
    
    def amplify_audio(self, audio: bytes, target_rms: float = 5000) -> bytes:
        arr = np.frombuffer(audio, dtype=np.int16)
        rms = np.sqrt(np.mean(arr.astype(float)**2))
        
        if rms < 30:
            return audio
        
        gain = min(target_rms / max(rms, 50), 15.0)
        amplified = np.clip(arr * gain, -32767, 32767).astype(np.int16)
        
        new_rms = np.sqrt(np.mean(amplified.astype(float)**2))
        print(f"   📊 Amplified: {rms:.0f} → {new_rms:.0f} (x{gain:.1f})")
        
        return amplified.tobytes()
    
    def is_hallucination(self, text: str) -> bool:
        if not text or len(text.strip()) < 2:
            return True
        t = text.lower().strip()
        hallucinations = ["music", "thank you for watching", "subscribe", "you", "the", "a", "um", "uh", "hmm"]
        return t in hallucinations
    
    def is_echo(self, text: str) -> bool:
        """
        Check if transcribed text is an echo of bot's last response.
        
        FIXED: Less aggressive - only filter if text is a SUBSTANTIAL substring
        of bot response, not just partial word overlap.
        """
        if not self.last_bot_response:
            return False
        t = text.lower().strip()
        b = self.last_bot_response.lower().strip()

        # Only filter if user text is very short AND is contained in bot response
        # AND user text is not a common short phrase that could be a real answer
        common_short_answers = [
            "yes", "no", "yeah", "nope", "sure", "okay", "ok", "thanks", "thank you",
            "bye", "goodbye", "hello", "hi", "hey", "planning", "software", "tax",
            "accounting", "finance", "help", "support", "interested"
        ]
        
        # If it's a common answer word, don't filter even if it appears in bot response
        if t in common_short_answers:
            return False
        
        # Only filter if text is short (<=3 words) AND is exact substring of bot response
        if len(t.split()) <= 3 and t in b:
            # Additional check: the substring should be at least 40% of bot response
            # to be considered a true echo (not just coincidental word match)
            if len(t) < len(b) * 0.4:
                return False  # Too short to be a real echo
            return True
        
        # Word overlap check - only for longer phrases
        t_words = set(t.split())
        b_words = set(b.split())
        if len(t_words) > 4:  # Raised from 2 to 4 - need more words to consider overlap
            overlap = len(t_words & b_words) / len(t_words)
            if overlap > 0.8:  # Raised from 0.6 to 0.8 - need higher overlap
                return True
        return False
    
    def play_audio_blocking(self, audio_bytes: bytes):
        with self.playback_lock:
            self.bot_speaking = True
            self.buffer.clear()
            
            try:
                if self.audio_format == "ulaw":
                    pcm = audioop.ulaw2lin(audio_bytes, 2)
                else:
                    pcm = audio_bytes
                
                # Play at 8kHz (original TTS rate)
                out_stream = self.audio.open(
                    format=self.FORMAT, channels=1,
                    rate=8000, output=True
                )
                
                for i in range(0, len(pcm), 1024):
                    out_stream.write(pcm[i:i+1024])
                
                out_stream.close()
                time.sleep(self.post_playback_delay)
                print(f"   ✅ Playback complete")
                
            except Exception as e:
                print(f"   ❌ Playback error: {e}")
            
            finally:
                self.buffer.clear()
                self.bot_speaking = False
    
    async def process_speech(self, audio_data: bytes):
        if self.is_processing:
            return
        
        self.is_processing = True
        
        try:
            print(f"\n{'─'*60}")
            
            # Resample to 8kHz for STT
            audio_8k = self.resample_to_8k(audio_data)
            print(f"🎤 Processing {len(audio_8k)} bytes (resampled from {len(audio_data)})...")
            
            if len(audio_8k) < 1600:
                print(f"   ⚠️ Audio too short, skipping")
                return
            
            audio = self.amplify_audio(audio_8k)
            
            lang = "en"
            if hasattr(self.processor, 'language_code'):
                lang = self.processor.language_code
            
            # STT
            print(f"   🗣️ Transcribing...")
            stt_start = time.time()
            
            try:
                text = await asyncio.wait_for(
                    self.processor.translate_audio_to_english(audio, source_language=lang),
                    timeout=10.0
                )
                stt_ms = (time.time() - stt_start) * 1000
                print(f"   ⏱️ STT: {stt_ms:.0f}ms")
            except asyncio.TimeoutError:
                print(f"   ❌ STT timeout!")
                return
            except Exception as e:
                print(f"   ❌ STT error: {e}")
                return
            
            if not text or len(text.strip()) < 2:
                print(f"   ⚠️ No speech detected")
                return
            
            if self.is_hallucination(text):
                print(f"   ⚠️ Filtered: '{text}'")
                return
            
            if self.is_echo(text):
                print(f"   🔇 Echo filtered: '{text}'")
                return
            
            print(f"   👤 You: \"{text}\"")
            
            await self.processor.save_message("customer", text)
            await self.processor.add_to_history("user", text)
            
            # LLM
            print(f"   🤖 Thinking...")
            llm_start = time.time()
            
            try:
                response = await asyncio.wait_for(
                    self.processor.get_agent_response(text),
                    timeout=15.0
                )
                llm_ms = (time.time() - llm_start) * 1000
                print(f"   ⏱️ LLM: {llm_ms:.0f}ms")
            except asyncio.TimeoutError:
                print(f"   ❌ LLM timeout!")
                return
            except Exception as e:
                print(f"   ❌ LLM error: {e}")
                return
            
            print(f"   🤖 Agent: \"{response}\"")
            
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = self.processor.agent.current_stage
                if hasattr(stage, 'value'):
                    stage = stage.value
                print(f"   📍 Stage: {stage}")
            
            self.last_bot_response = response
            await self.processor.save_message("bot", response)
            await self.processor.add_to_history("assistant", response)
            
            # TTS
            print(f"   🔊 Generating audio...")
            tts_start = time.time()
            
            try:
                audio = await asyncio.wait_for(
                    self.processor.synthesize_speech(response),
                    timeout=10.0
                )
                tts_ms = (time.time() - tts_start) * 1000
                print(f"   ⏱️ TTS: {tts_ms:.0f}ms")
            except asyncio.TimeoutError:
                print(f"   ❌ TTS timeout!")
                return
            except Exception as e:
                print(f"   ❌ TTS error: {e}")
                return
            
            print(f"   🔊 Playing...")
            self.play_audio_blocking(audio)
            
            total_ms = stt_ms + llm_ms + tts_ms
            self.latency_stats["stt"].append(stt_ms)
            self.latency_stats["llm"].append(llm_ms)
            self.latency_stats["tts"].append(tts_ms)
            self.latency_stats["total"].append(total_ms)
            self.latency_stats["turns"] += 1
            
            print(f"   ⏱️ TOTAL: {total_ms:.0f}ms")
            print(f"{'─'*60}")
            
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = str(self.processor.agent.current_stage)
                if "closing" in stage.lower():
                    print("\n✅ Conversation complete!")
                    self.is_listening = False
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            self.is_processing = False
            if self.is_listening:
                if self.push_to_talk:
                    print(f"\n🎤 Hold [{self.ptt_key.upper()}] and speak...\n")
                else:
                    print("\n🎤 Listening...\n")
    
    async def calibrate_microphone(self, stream) -> float:
        print("🔊 Calibrating (3 seconds) - BE SILENT!")
        print("   Measuring background noise...\n")
        
        samples = []
        for _ in range(int(self.RATE / self.CHUNK * 3)):
            data = stream.read(self.CHUNK, exception_on_overflow=False)
            rms = self.get_rms(data)
            samples.append(rms)
            bar = "█" * min(int(rms / 100), 30)
            print(f"   {rms:>6.0f} {bar}", end="\r")
        
        sorted_samples = sorted(samples)
        median = sorted_samples[len(sorted_samples)//2]
        p95 = sorted_samples[int(len(sorted_samples)*0.95)]
        
        print(f"\n\n   Noise floor (median): {median:.0f}")
        print(f"   Noise peaks (95th):   {p95:.0f}")
        
        # Set threshold VERY high above noise
        self.noise_floor = median
        threshold = max(p95 * self.speech_threshold_multiplier, 1000)
        threshold = min(threshold, 5000)
        
        print(f"   ➡️  Speech threshold: {threshold:.0f} ({self.speech_threshold_multiplier}x peaks)")
        
        if median > 800:
            print("\n   ⚠️  VERY HIGH NOISE! Recommend using --ptt mode")
        
        return threshold
    
    def setup_ptt_listener(self):
        """Setup push-to-talk key listener"""
        if not self.push_to_talk or not KEYBOARD_AVAILABLE:
            return
        
        def on_press(event):
            if event.name == self.ptt_key:
                if not self.ptt_active:
                    self.ptt_active = True
                    print("🎤 [RECORDING]", end=" ", flush=True)
        
        def on_release(event):
            if event.name == self.ptt_key:
                if self.ptt_active:
                    self.ptt_active = False
                    print("[STOPPED]")
        
        keyboard.on_press(on_press)
        keyboard.on_release(on_release)
        print(f"✅ Push-to-talk: Hold [{self.ptt_key.upper()}] to speak\n")
    
    async def listen(self):
        print("🎤 Available input devices:")
        for i in range(self.audio.get_device_count()):
            info = self.audio.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0:
                marker = " ← SELECTED" if self.device_index == i else ""
                print(f"   [{i}] {info['name']}{marker}")
        print()
        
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
        
        # Setup push-to-talk
        self.setup_ptt_listener()
        
        # Calibrate
        self.volume_threshold = await self.calibrate_microphone(stream)
        
        print("\n" + "="*60)
        if self.push_to_talk:
            print(f"🎤 PUSH-TO-TALK MODE - Hold [{self.ptt_key.upper()}] while speaking!")
        else:
            print("🎤 LISTENING MODE - Speak clearly!")
            print(f"   VAD: {'ON' if self.use_vad else 'OFF'}")
            print(f"   Threshold: {self.volume_threshold:.0f}")
        print("="*60 + "\n")
        
        try:
            vad_speech_frames = 0
            vad_silence_frames = 0
            
            while self.is_listening:
                try:
                    data = stream.read(self.CHUNK, exception_on_overflow=False)
                except:
                    await asyncio.sleep(0.01)
                    continue
                
                if self.bot_speaking or self.is_processing:
                    await asyncio.sleep(0.001)
                    continue
                
                # Check if this frame is speech
                is_speech_frame = self.is_speech(data)
                rms = self.get_rms(data)
                
                if is_speech_frame:
                    vad_speech_frames += 1
                    vad_silence_frames = 0
                    
                    # Start recording after enough speech frames
                    if not self.speaking and vad_speech_frames >= self.min_speech_frames:
                        print(f"🗣️ Speech detected (RMS: {rms:.0f}, VAD frames: {vad_speech_frames})")
                        self.speaking = True
                        self.recording_start_time = time.time()
                    
                    if self.speaking:
                        self.buffer.extend(data)
                        self.silence_count = 0
                        
                        if len(self.buffer) % 15360 == 0:  # Every ~0.5s
                            elapsed = time.time() - self.recording_start_time
                            print(f"   📝 {len(self.buffer)//1024}KB, {elapsed:.1f}s")
                        
                        if len(self.buffer) >= self.max_recording_bytes:
                            print(f"   ⏹️ Max recording ({self.max_recording_seconds}s)")
                            audio = bytes(self.buffer)
                            self.buffer.clear()
                            self.speaking = False
                            vad_speech_frames = 0
                            await self.process_speech(audio)
                else:
                    vad_silence_frames += 1
                    
                    # Reset speech counter if silence
                    if vad_silence_frames > 5:
                        vad_speech_frames = 0
                    
                    if self.speaking:
                        self.buffer.extend(data)
                        self.silence_count += 1
                        
                        if self.silence_count >= self.silence_needed:
                            if len(self.buffer) >= self.min_recording_bytes:
                                print(f"✋ End of speech ({len(self.buffer)//1024}KB)")
                                audio = bytes(self.buffer)
                                self.buffer.clear()
                                self.speaking = False
                                self.silence_count = 0
                                vad_speech_frames = 0
                                await self.process_speech(audio)
                            else:
                                print(f"   ⚠️ Too short")
                                self.buffer.clear()
                                self.speaking = False
                                self.silence_count = 0
                                vad_speech_frames = 0
                
                await asyncio.sleep(0.001)
        
        except KeyboardInterrupt:
            pass
        
        finally:
            stream.stop_stream()
            stream.close()
    
    async def run(self):
        try:
            opening = self.processor.get_opening_message(self.customer_name, self.customer_phone)
            print(f"🤖 Agent: \"{opening}\"\n")
            
            self.last_bot_response = opening
            await self.processor.add_to_history("assistant", opening)
            await self.processor.save_message("bot", opening)
            
            print("🔊 Generating opening audio...")
            try:
                audio = await asyncio.wait_for(
                    self.processor.synthesize_speech(opening),
                    timeout=15.0
                )
            except Exception as e:
                print(f"❌ TTS error: {e}")
                return
            
            print("🔊 Playing opening...")
            self.play_audio_blocking(audio)
            
            await self.listen()
            
        except KeyboardInterrupt:
            print("\n\n⏹️ Stopping...")
        
        finally:
            self._print_summary()
            self.cleanup()
    
    def _print_summary(self):
        stats = self.latency_stats
        if stats["turns"] == 0:
            return
        
        def avg(l): return sum(l)/len(l) if l else 0
        
        print("\n" + "="*50)
        print("📊 SESSION SUMMARY")
        print("="*50)
        print(f"   Turns: {stats['turns']}")
        print(f"   Avg STT:   {avg(stats['stt']):>6.0f}ms")
        print(f"   Avg LLM:   {avg(stats['llm']):>6.0f}ms")
        print(f"   Avg TTS:   {avg(stats['tts']):>6.0f}ms")
        print(f"   Avg Total: {avg(stats['total']):>6.0f}ms")
        print("="*50 + "\n")
    
    def cleanup(self):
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


def list_scripts():
    print("\n📜 Available scripts:")
    scripts_dir = "scripts"
    if os.path.exists(scripts_dir):
        for f in sorted(os.listdir(scripts_dir)):
            if f.endswith('.json'):
                print(f"   • {f.replace('.json', '')}")
    print()


async def main():
    parser = argparse.ArgumentParser(
        description="Voice Agent Simulator with Noise Filtering",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
NOISE FILTERING OPTIONS:

  --ptt              Push-to-talk mode (hold SPACE to speak)
  --ptt-key KEY      Change PTT key (default: space)
  --vad-mode N       VAD aggressiveness 0-3 (default: 3, most aggressive)
  --device N         Select specific microphone by index

EXAMPLES:
  # Noisy environment - use push-to-talk
  python voice_simulator.py --script sales --ptt
  
  # Very noisy - aggressive VAD
  python voice_simulator.py --script sales --vad-mode 3
  
  # Select specific microphone
  python voice_simulator.py --script sales --device 1
        """
    )
    
    parser.add_argument("--script", "-s", type=str, help="Script ID")
    parser.add_argument("--script-path", "-p", type=str, help="Script path")
    parser.add_argument("--name", "-n", type=str, default="Customer")
    parser.add_argument("--debug", "-d", action="store_true")
    parser.add_argument("--list", "-l", action="store_true")
    
    # Noise filtering options
    parser.add_argument("--ptt", action="store_true", help="Push-to-talk mode (hold key to speak)")
    parser.add_argument("--ptt-key", type=str, default="space", help="Push-to-talk key (default: space)")
    parser.add_argument("--vad-mode", type=int, default=3, choices=[0,1,2,3], help="VAD aggressiveness 0-3")
    parser.add_argument("--device", type=int, help="Microphone device index")
    
    args = parser.parse_args()
    
    if args.list:
        list_scripts()
        return
    
    # Check requirements for PTT
    if args.ptt and not KEYBOARD_AVAILABLE:
        print("❌ Push-to-talk requires: pip install keyboard")
        print("   (Run as Administrator on Windows)")
        return
    
    sim = VoiceSimulator(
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