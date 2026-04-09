# voice_simulator.py - FIXED: Echo Prevention + Dynamic Script Support
"""
Voice Agent Simulator for local testing
FIXED: Proper echo prevention - waits for audio playback before listening
"""

import asyncio
import pyaudio
import numpy as np
import json
import os
from datetime import datetime
import threading
import audioop
import argparse
import time

# Load .env
from dotenv import load_dotenv
load_dotenv()

# Verify env
print(f"🔍 TTS_PROVIDER: {os.getenv('TTS_PROVIDER', 'NOT SET')}")
print(f"🔍 WHISPER_USE_OPENAI: {os.getenv('WHISPER_USE_OPENAI', 'NOT SET')}")

# Import services
from services.call_processor import CallProcessor
from services.conversation_agent import CallType


class VoiceSimulator:
    """
    Voice testing with microphone
    FIXED: Proper echo prevention
    """
    
    def __init__(self, script_path: str = None, script_id: str = None, 
                 customer_name: str = "Customer", customer_phone: str = ""):
        """
        Initialize simulator
        
        Args:
            script_path: Path to JSON script file
            script_id: Script ID to load from scripts/ folder
            customer_name: Customer name for personalization
            customer_phone: Customer phone number
        """
        # Audio settings
        self.CHUNK = 1024
        self.RATE = 8000
        self.FORMAT = pyaudio.paInt16
        
        self.audio = pyaudio.PyAudio()
        
        # Speech detection - LOWERED for quiet microphones
        self.buffer = bytearray()
        self.speaking = False
        self.silence_count = 0
        self.silence_needed = 15  # ~480ms of silence
        self.volume_threshold = 200  # LOWERED from 500 for quiet mics
        
        # Control flags - CRITICAL FOR ECHO PREVENTION
        self.is_listening = True
        self.is_processing = False
        self.bot_speaking = False  # Track bot speaking state
        self.playback_complete = threading.Event()  # Signal when playback done
        self.playback_complete.set()  # Initially not playing
        self.barge_in_occurred = False  # Track if barge-in just happened
        
        # Store customer info
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        
        # =====================================================================
        # LOAD SCRIPT
        # =====================================================================
        
        if script_path:
            self.script_path = script_path
        elif script_id:
            self.script_path = f"scripts/{script_id}.json"
        else:
            self.script_path = os.getenv("DEFAULT_SCRIPT_PATH", "scripts/oblique_sales_english.json")
        
        if os.path.exists(self.script_path):
            with open(self.script_path, 'r', encoding='utf-8') as f:
                self.script = json.load(f)
            
            print(f"\n{'='*60}")
            print(f"📜 SCRIPT LOADED: {self.script_path}")
            print(f"{'='*60}")
            print(f"   Script ID: {self.script.get('script_id', 'unknown')}")
            print(f"   Language: {self._get_script_language()}")
            print(f"   Agent: {self._get_agent_name()}")
            print(f"   Company: {self._get_company_name()}")
            print(f"{'='*60}\n")
        else:
            print(f"⚠️ Script not found: {self.script_path}")
            self.script = None
        
        # =====================================================================
        # CREATE PROCESSOR
        # =====================================================================
        
        call_sid = f"SIM_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        self.processor = CallProcessor(
            call_type=CallType.OUTBOUND,
            call_sid=call_sid,
            script=self.script,
            customer_name=customer_name,
            customer_phone=customer_phone
        )
        
        self.audio_format = self.processor.audio_format
        
        print(f"✅ Processor initialized")
        print(f"   Call SID: {call_sid}")
        print(f"   Audio format: {self.audio_format}")
        print(f"   Customer: {customer_name}")
        
        if hasattr(self.processor, 'language'):
            print(f"   Language: {self.processor.language} ({self.processor.language_code})")
        
        print()
    
    # =========================================================================
    # SCRIPT HELPERS
    # =========================================================================
    
    def _get_script_language(self) -> str:
        if not self.script:
            return "english"
        lang = self.script.get("language", {})
        if isinstance(lang, str):
            return lang
        return lang.get("primary", "english")
    
    def _get_agent_name(self) -> str:
        if not self.script:
            return "Agent"
        agent = self.script.get("agent", {})
        return agent.get("name", self.script.get("agent_name", "Agent"))
    
    def _get_company_name(self) -> str:
        if not self.script:
            return "Company"
        agent = self.script.get("agent", {})
        return agent.get("company", self.script.get("company", "Company"))
    
    # =========================================================================
    # AUDIO UTILITIES
    # =========================================================================
    
    def get_volume(self, data: bytes) -> float:
        """Calculate audio volume (RMS)"""
        arr = np.frombuffer(data, dtype=np.int16)
        return np.sqrt(np.mean(arr.astype(float)**2))
    
    def amplify_audio(self, audio_bytes: bytes, target_rms: float = 8000) -> bytes:
        """Amplify audio to target RMS level - VERY AGGRESSIVE for quiet mics"""
        audio_array = np.frombuffer(audio_bytes, dtype=np.int16)
        current_rms = np.sqrt(np.mean(audio_array.astype(float)**2))

        if current_rms < 20:  # Almost no signal
            print(f"⚠️ Audio too quiet to amplify (RMS: {current_rms:.0f})")
            return audio_bytes

        # VERY aggressive amplification for very quiet mics (up to 100x)
        amplification = min(target_rms / max(current_rms, 20), 100.0)
        amplified = np.clip(audio_array * amplification, -32767, 32767).astype(np.int16)

        new_rms = np.sqrt(np.mean(amplified.astype(float)**2))
        print(f"🔊 Amplified: {current_rms:.0f} → {new_rms:.0f} RMS (x{amplification:.1f})")

        return amplified.tobytes()
    
    def play_audio_blocking(self, audio_bytes: bytes):
        """
        Play audio through speakers - BLOCKING version
        Waits for playback to complete before returning
        """
        self.bot_speaking = True
        self.playback_complete.clear()
        self.buffer.clear()  # Clear any buffered audio
        
        try:
            # Convert mu-law to PCM16 if needed
            if self.audio_format == "ulaw":
                pcm_audio = audioop.ulaw2lin(audio_bytes, 2)
            else:
                pcm_audio = audio_bytes

            # Open output stream
            out_stream = self.audio.open(
                format=self.FORMAT,
                channels=1,
                rate=self.RATE,
                output=True
            )

            # Open input stream for barge-in detection
            in_stream = self.audio.open(
                format=self.FORMAT,
                channels=1,
                rate=self.RATE,
                input=True,
                frames_per_buffer=self.CHUNK
            )

            # Barge-in settings
            barge_in_threshold = 1500  # Higher than normal to avoid false triggers
            barge_in_counter = 0
            barge_in_chunks_needed = 3  # Need 3 consecutive loud chunks
            interrupted = False

            # Play in chunks while checking for barge-in
            for i in range(0, len(pcm_audio), 1024):
                out_stream.write(pcm_audio[i:i+1024])

                # Check for barge-in (customer interruption)
                try:
                    mic_data = in_stream.read(self.CHUNK, exception_on_overflow=False)
                    rms = self.get_volume(mic_data)

                    if rms > barge_in_threshold:
                        barge_in_counter += 1
                        if barge_in_counter >= barge_in_chunks_needed:
                            print(f"\n🛑 BARGE-IN DETECTED! Customer interrupted (RMS: {rms:.0f})")
                            interrupted = True
                            self.barge_in_occurred = True
                            # Store mic data that triggered barge-in
                            self.buffer.extend(mic_data)
                            break
                    else:
                        barge_in_counter = 0
                except:
                    pass

            out_stream.close()
            in_stream.close()

            if not interrupted:
                # Wait a bit for audio to fully clear speakers
                time.sleep(0.3)
                print("✅ Audio playback finished")
            else:
                print("⏹️ Playback stopped by customer")
            
        except Exception as e:
            print(f"❌ Playback error: {e}")
        
        finally:
            # Only clear buffer if no barge-in (keep customer speech if interrupted)
            if not self.barge_in_occurred:
                self.buffer.clear()
            else:
                # Barge-in happened - mark as speaking to continue capturing
                self.speaking = True
            self.silence_count = 0
            self.bot_speaking = False
            self.playback_complete.set()
    
    def play_audio(self, audio_bytes: bytes):
        """Play audio in background thread with proper state management"""
        thread = threading.Thread(target=self.play_audio_blocking, args=(audio_bytes,), daemon=True)
        thread.start()
        return thread
    
    # =========================================================================
    # SPEECH PROCESSING
    # =========================================================================
    
    async def process_speech(self, audio_data: bytes):
        """Process recorded speech through the voice agent pipeline"""
        if self.is_processing:
            print("⚠️ Already processing, please wait...")
            return
        
        self.is_processing = True
        
        try:
            print(f"\n{'='*60}")
            print("🎤 Processing your speech...")
            
            # Amplify audio
            amplified_audio = self.amplify_audio(audio_data, target_rms=3000)
            
            # Get source language
            source_lang = "en"
            if hasattr(self.processor, 'language_code'):
                source_lang = self.processor.language_code
            elif hasattr(self.processor.agent, 'get_language_code'):
                source_lang = self.processor.agent.get_language_code()
            
            print(f"🌍 Source language: {source_lang}")
            
            # STT
            text = await self.processor.translate_audio_to_english(
                amplified_audio, 
                source_language=source_lang
            )
            
            if not text or len(text.strip()) < 2:
                print("⚠️ No clear speech detected")
                print(f"{'='*60}\n")
                return
            
            # CHECK FOR ECHO - if transcription matches bot's last response, ignore it
            if hasattr(self, 'last_bot_response'):
                # Simple similarity check
                text_lower = text.lower().strip()
                bot_lower = self.last_bot_response.lower().strip()
                
                # Check if customer's speech is part of bot's response (echo)
                if text_lower in bot_lower or bot_lower.startswith(text_lower[:20]):
                    print(f"🔇 ECHO DETECTED - Ignoring: '{text[:50]}...'")
                    print(f"{'='*60}\n")
                    return
            
            print(f"📝 You said: '{text}'")
            
            # Add to history
            await self.processor.add_to_history("user", text)
            
            # Get response
            print("🤖 Agent is thinking...")
            response = await self.processor.get_agent_response(text)
            print(f"💬 Agent says: '{response}'")
            
            # Store for echo detection
            self.last_bot_response = response
            
            # Show stage
            if hasattr(self.processor.agent, 'current_stage'):
                stage = self.processor.agent.current_stage
                if hasattr(stage, 'value'):
                    stage = stage.value
                print(f"📍 Stage: {stage}")
            
            # Add to history
            await self.processor.add_to_history("assistant", response)
            
            # TTS
            print("🔊 Generating speech audio...")
            audio = await self.processor.synthesize_speech(response)
            
            # Play response - BLOCKING to prevent echo
            print("🔊 Playing response...")
            self.play_audio_blocking(audio)  # Use blocking version!
            
            print(f"{'='*60}\n")
            print("🎤 Ready for your response...\n")
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            self.is_processing = False
            self.bot_speaking = False
            self.barge_in_occurred = False  # Reset barge-in flag

    # =========================================================================
    # MICROPHONE LISTENING
    # =========================================================================
    
    async def listen(self):
        """Listen to microphone and detect speech"""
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
            print("✅ Microphone opened successfully\n")
        except Exception as e:
            print(f"❌ Could not open microphone: {e}")
            return
        
        # Test microphone
        print("🔊 Testing microphone for 3 seconds... SPEAK LOUDLY NOW!")
        max_volume = 0
        for _ in range(int(self.RATE / self.CHUNK * 3)):
            data = stream.read(self.CHUNK, exception_on_overflow=False)
            vol = self.get_volume(data)
            if vol > max_volume:
                max_volume = vol
            print(f"Volume: {vol:.0f} | Max: {max_volume:.0f}  ", end="\r")
        
        print(f"\n✅ Mic test complete! Max volume: {max_volume:.0f}")
        
        if max_volume < 500:
            print("⚠️ ⚠️ ⚠️ YOUR MICROPHONE IS VERY QUIET!")
            print("💡 Use HEADPHONES to prevent echo!")
            print("💡 Or increase mic volume in Windows settings\n")

        # For quiet mics, use a VERY low threshold
        # 20% of max volume, but minimum 50 and maximum 200
        suggested_threshold = max(int(max_volume * 0.2), 50)
        suggested_threshold = min(suggested_threshold, 200)
        print(f"💡 Using speech threshold: {suggested_threshold} (max vol was {max_volume:.0f})\n")
        self.volume_threshold = suggested_threshold
        
        print(f"🎤 Now listening... SPEAK LOUDLY and clearly!")
        print("💡 TIP: Use headphones to prevent echo!")
        print("="*60 + "\n")
        
        try:
            while self.is_listening:
                # Read audio
                try:
                    data = stream.read(self.CHUNK, exception_on_overflow=False)
                except Exception:
                    continue
                
                # SKIP if bot is speaking or processing (ECHO PREVENTION)
                if self.bot_speaking or self.is_processing:
                    continue
                
                volume = self.get_volume(data)
                
                # Show activity indicator
                if not self.speaking and volume > 200:
                    print(".", end="", flush=True)
                
                # Speech detection
                if volume >= self.volume_threshold:
                    if not self.speaking:
                        print(f"\n🗣️ Speech detected! (volume: {volume:.0f})")
                        self.speaking = True
                    
                    self.silence_count = 0
                    self.buffer.extend(data)
                    
                else:
                    if self.speaking:
                        self.silence_count += 1
                        self.buffer.extend(data)
                        
                        # End of speech
                        if self.silence_count >= self.silence_needed:
                            print("✋ Speech ended, processing...\n")
                            
                            audio_copy = bytes(self.buffer)
                            self.buffer.clear()
                            self.speaking = False
                            self.silence_count = 0
                            
                            # Process
                            await self.process_speech(audio_copy)
                
                await asyncio.sleep(0.001)
        
        except KeyboardInterrupt:
            pass
        
        finally:
            stream.stop_stream()
            stream.close()
            print("\n🎤 Microphone closed")
    
    # =========================================================================
    # MAIN RUN
    # =========================================================================
    
    async def run(self):
        """Run the voice simulator"""
        try:
            print("\n" + "="*60)
            print("🎙️  VOICE AGENT SIMULATOR")
            print("="*60)
            print(f"   Script: {self.script_path}")
            print(f"   Customer: {self.customer_name}")
            print("   💡 USE HEADPHONES to prevent echo!")
            print("="*60 + "\n")
            
            # Get opening message
            opening = self.processor.get_opening_message(
                self.customer_name, 
                self.customer_phone
            )
            
            print(f"🤖 Agent: {opening}\n")
            
            # Store for echo detection
            self.last_bot_response = opening
            
            # Generate and play opening audio - BLOCKING
            print("🔊 Generating opening audio...")
            opening_audio = await self.processor.synthesize_speech(opening)
            await self.processor.add_to_history("assistant", opening)
            
            print("🔊 Playing opening...\n")
            self.play_audio_blocking(opening_audio)  # BLOCKING!
            
            # Small pause before listening
            await asyncio.sleep(0.5)
            
            # Start listening
            await self.listen()
            
        except KeyboardInterrupt:
            print("\n\n⏹️  Stopping...\n")
        
        finally:
            self.is_listening = False
            await asyncio.sleep(0.5)
            self.audio.terminate()
            self.processor.close()
            print("✅ Done!")


# =============================================================================
# CLI ENTRY POINT
# =============================================================================

async def main():
    """Main entry point with CLI argument parsing"""
    parser = argparse.ArgumentParser(
        description="Voice Agent Simulator - Test voice agents locally",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python voice_simulator.py
  python voice_simulator.py --script banking_agent
  python voice_simulator.py --script-path scripts/oblique_sales_arabic.json
  python voice_simulator.py --script english --name "John Doe"

IMPORTANT: Use headphones to prevent echo!
        """
    )
    
    parser.add_argument("--script", "-s", type=str, default=None,
                        help="Script ID to load (e.g., 'banking_agent')")
    parser.add_argument("--script-path", "-p", type=str, default=None,
                        help="Full path to script JSON file")
    parser.add_argument("--name", "-n", type=str, default="Customer",
                        help="Customer name for personalization")
    parser.add_argument("--phone", type=str, default="",
                        help="Customer phone number")
    parser.add_argument("--list-scripts", "-l", action="store_true",
                        help="List available scripts and exit")
    
    args = parser.parse_args()
    
    if args.list_scripts:
        scripts_dir = "scripts"
        if os.path.exists(scripts_dir):
            print("\n📜 Available scripts:")
            for f in os.listdir(scripts_dir):
                if f.endswith('.json'):
                    script_id = f.replace('.json', '')
                    filepath = os.path.join(scripts_dir, f)
                    try:
                        with open(filepath, 'r', encoding='utf-8') as file:
                            data = json.load(file)
                            lang = data.get("language", {})
                            if isinstance(lang, dict):
                                lang = lang.get("primary", "unknown")
                            print(f"   • {script_id:<25} [{lang}]")
                    except:
                        print(f"   • {script_id:<25} [error]")
        return
    
    print("\n" + "="*60)
    print("⚠️  IMPORTANT: USE HEADPHONES TO PREVENT ECHO!")
    print("="*60 + "\n")
    
    simulator = VoiceSimulator(
        script_path=args.script_path,
        script_id=args.script,
        customer_name=args.name,
        customer_phone=args.phone
    )
    
    await simulator.run()


if __name__ == "__main__":
    asyncio.run(main())