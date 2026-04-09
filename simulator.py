# simulator.py - FIXED with audio amplification + pause mic during TTS
"""
Simple voice agent testing with laptop mic
Uses CallProcessor directly - no APIs, no WebSocket
"""

import asyncio
import pyaudio
import numpy as np
import json
from datetime import datetime
import threading
import audioop

# Import backend components
from services.call_processor import CallProcessor
from services.conversation_agent import CallType

class SimpleVoiceTest:
    """Simple voice testing with microphone"""
    
    def __init__(self):
        # Audio settings
        self.CHUNK = 1024
        self.RATE = 8000
        self.FORMAT = pyaudio.paInt16
        
        self.audio = pyaudio.PyAudio()
        
        # Speech detection
        self.buffer = bytearray()
        self.speaking = False
        self.silence_count = 0
        self.silence_needed = 15
        self.volume_threshold = 500
        
        # Control flags
        self.is_listening = True
        self.is_processing = False
        self.is_speaking = False        # <--- NEW: pause mic during TTS
        
        # Load config
        config_path = r"D:\VirtuoSoft\virtual_agent\scripts\banking_agent.json"
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        print(f"[OK] Loaded config: {self.config.get('company')}")
        
        # Create processor
        self.processor = CallProcessor(
            call_type=CallType.OUTBOUND,
            agent_config=self.config,
            call_sid=f"TEST_{datetime.now().strftime('%H%M%S')}"
        )
        
        # Get audio format
        self.audio_format = self.processor.audio_format
        print(f"[OK] Audio format: {self.audio_format}")
        print(f"[OK] Processor ready\n")
    
    def get_volume(self, data):
        """Calculate audio volume"""
        arr = np.frombuffer(data, dtype=np.int16)
        return np.sqrt(np.mean(arr.astype(float)**2))
    
    def amplify_audio(self, audio_bytes, target_rms=3000):
        """Amplify audio to target RMS level"""
        audio_array = np.frombuffer(audio_bytes, dtype=np.int16)
        current_rms = np.sqrt(np.mean(audio_array.astype(float)**2))
        
        if current_rms < 100:
            return audio_bytes
        
        amplification = target_rms / current_rms
        amplification = min(amplification, 10.0)
        
        amplified = audio_array * amplification
        amplified = np.clip(amplified, -32767, 32767).astype(np.int16)
        
        new_rms = np.sqrt(np.mean(amplified.astype(float)**2))
        print(f"🔊 Amplified audio: {current_rms:.0f} → {new_rms:.0f} RMS (x{amplification:.1f})")
        
        return amplified.tobytes()
    
    def play_audio(self, audio_bytes):
        """Play audio through speakers (non-blocking, pauses mic)"""
        def _play():
            try:
                self.is_speaking = True     # <--- mic OFF

                if self.audio_format == "ulaw":
                    pcm_audio = audioop.ulaw2lin(audio_bytes, 2)
                else:
                    pcm_audio = audio_bytes
                
                stream = self.audio.open(
                    format=self.FORMAT,
                    channels=1,
                    rate=self.RATE,
                    output=True
                )
                
                for i in range(0, len(pcm_audio), 1024):
                    stream.write(pcm_audio[i:i+1024])
                
                stream.close()
                print("[OK] Audio playback finished\n")
            except Exception as e:
                print(f"[ERROR] Playback error: {e}")
            finally:
                self.is_speaking = False    # <--- mic ON
        
        threading.Thread(target=_play, daemon=True).start()
    
    async def process_speech(self, audio_data):
        """Process recorded speech"""
        if self.is_processing:
            print("[WARN] Already processing, please wait...")
            return
        
        self.is_processing = True
        
        try:
            print(f"\n{'='*60}")
            print("🎤 Processing your speech...")
            
            amplified_audio = self.amplify_audio(audio_data, target_rms=3000)
            
            # STT
            text = await self.processor.translate_audio_to_english(amplified_audio, "en")
            
            if not text or len(text.strip()) < 2:
                print("[WARN] No clear speech detected, please try again")
                print(f"{'='*60}\n")
                return
            
            print(f"📝 You said: '{text}'")
            
            await self.processor.add_to_history("user", text)
            
            # LLM response
            print("🤖 Agent is thinking...")
            response = await self.processor.get_agent_response(text)
            print(f"💬 Agent says: '{response}'")
            
            await self.processor.add_to_history("assistant", response)
            
            # TTS
            print("🔊 Generating speech audio...")
            audio = await self.processor.synthesize_speech(response)
            
            print("🔊 Playing response...")
            self.play_audio(audio)
            
            print(f"{'='*60}\n")
            
        except Exception as e:
            print(f"[ERROR] Error: {e}")
        finally:
            await asyncio.sleep(2)
            self.is_processing = False
            print("🎤 Ready for your response...\n")
    
    async def listen(self):
        """Listen to microphone"""
        print("🎤 Available audio input devices:")
        for i in range(self.audio.get_device_count()):
            info = self.audio.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0:
                print(f"   [{i}] {info['name']}")
        print()
        
        try:
            stream = self.audio.open(
                format=self.FORMAT,
                channels=1,
                rate=self.RATE,
                input=True,
                frames_per_buffer=self.CHUNK
            )
            print("[OK] Microphone opened successfully\n")
        except Exception as e:
            print(f"[ERROR] Could not open microphone: {e}")
            return
        
        # Mic test
        print("🔊 Testing microphone for 3 seconds...")
        max_volume = 0
        for _ in range(int(self.RATE / self.CHUNK * 3)):
            data = stream.read(self.CHUNK, exception_on_overflow=False)
            vol = self.get_volume(data)
            max_volume = max(max_volume, vol)
            print(f"Volume: {vol:.0f} | Max: {max_volume:.0f}  ", end="\r")
        
        print(f"\n[OK] Mic test complete! Max volume: {max_volume:.0f}")
        
        if max_volume < 300:
            print("[WARN] [WARN] [WARN] YOUR MICROPHONE IS VERY QUIET!")
            print("💡 PLEASE: Speak much louder OR increase mic volume in Windows settings")
            print("💡 Right-click speaker icon → Sounds → Recording → Boost microphone\n")
        
        suggested_threshold = max(int(max_volume * 0.3), 300)
        print(f"💡 Using speech threshold: {suggested_threshold}\n")
        
        self.volume_threshold = suggested_threshold
        
        print("🎤 Now listening...")
        print("="*60 + "\n")
        
        try:
            while self.is_listening:
                try:
                    data = stream.read(self.CHUNK, exception_on_overflow=False)
                except Exception:
                    continue
                
                # ---- NEW: Pause listening during bot speech ----
                if self.is_speaking:
                    self.buffer.clear()     # discard noise
                    await asyncio.sleep(0.001)
                    continue
                # ------------------------------------------------
                
                volume = self.get_volume(data)
                
                if not self.speaking and not self.is_processing and volume > 200:
                    print(".", end="", flush=True)
                
                if volume >= self.volume_threshold and not self.is_processing:
                    if not self.speaking:
                        print(f"\n🗣 Speech detected! (volume: {volume:.0f})")
                        self.speaking = True
                    
                    self.silence_count = 0
                    self.buffer.extend(data)
                    
                else:
                    if self.speaking and not self.is_processing:
                        self.silence_count += 1
                        self.buffer.extend(data)
                        
                        if self.silence_count >= self.silence_needed:
                            print("✋ Speech ended, processing...\n")
                            
                            audio_copy = bytes(self.buffer)
                            self.buffer.clear()
                            self.speaking = False
                            self.silence_count = 0
                            
                            asyncio.create_task(self.process_speech(audio_copy))
                
                await asyncio.sleep(0.001)
        
        except KeyboardInterrupt:
            pass
        finally:
            stream.stop_stream()
            stream.close()
            print("\n🎤 Microphone closed")
    
    async def run(self):
        """Run the test"""
        try:
            print("\n" + "="*60)
            print("🎙  VOICE AGENT SIMULATOR")
            print("="*60 + "\n")
            
            # Opening line
            customer_name = self.config.get('customer_name', 'there')
            customer_phone = self.config.get('customer_phone', '')
            opening = self.processor.get_opening_message(customer_name, customer_phone)
            
            print(f"🤖 Agent: {opening}\n")
            
            print("🔊 Generating opening audio...")
            opening_audio = await self.processor.synthesize_speech(opening)
            await self.processor.add_to_history("assistant", opening)
            
            print("🔊 Playing opening...\n")
            self.play_audio(opening_audio)
            
            await asyncio.sleep(3)
            await self.listen()
            
        except KeyboardInterrupt:
            print("\n\n⏹  Stopping...\n")
        finally:
            self.is_listening = False
            await asyncio.sleep(0.5)
            self.audio.terminate()
            self.processor.close()
            print("[OK] Done!")


async def main():
    tester = SimpleVoiceTest()
    await tester.run()


if __name__ == "__main__":
    asyncio.run(main())
