# local_simulator.py (FIXED - BETTER FILTER)
"""
Local Audio Simulator - I/O layer only
Uses CallProcessor for all business logic
"""

import os
import asyncio
import wave
from datetime import datetime
from dotenv import load_dotenv
import pyaudio
import numpy as np

from services.call_processor import CallProcessor
from services.conversation_agent import CallType
from db import init_db

load_dotenv()
init_db()

# Configuration (OPTIMIZED)
CHUNK_SIZE = 2048
FORMAT = pyaudio.paInt16
CHANNELS = 1
SAMPLE_RATE = 16000
SILENCE_THRESHOLD = 300  # Aligned with production (call_session.py uses 300 base, adaptive 200-600)
SILENCE_DURATION = 1.5

# ✨ HALLUCINATION FILTER (ONLY MUSIC/NOISE - NOT COMMON URDU WORDS!)
COMMON_HALLUCINATIONS = [
    # Musical terms only
    "موسیقی", "music", "song", "singing", "melody",
    
    # Noise markers
    "[MUSIC]", "[BLANK_AUDIO]", "[NOISE]", "(music)",
    
    # English courtesy (but NOT Urdu شکریہ)
    "thank you for watching", "please subscribe",
]

class LocalAudioSimulator:
    """
    I/O Layer for local testing
    Handles: Microphone input, Speaker output, WAV recording
    Delegates business logic to CallProcessor
    """
    
    def __init__(self, call_processor: CallProcessor):
        self.processor = call_processor
        self.audio = pyaudio.PyAudio()
        
        # Recording
        ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        self.customer_wav = wave.open(f"rec_{self.processor.call_sid}_customer.wav", "wb")
        self.customer_wav.setnchannels(CHANNELS)
        self.customer_wav.setsampwidth(self.audio.get_sample_size(FORMAT))
        self.customer_wav.setframerate(SAMPLE_RATE)
        
        self.bot_wav = wave.open(f"rec_{self.processor.call_sid}_bot.wav", "wb")
        self.bot_wav.setnchannels(CHANNELS)
        self.bot_wav.setsampwidth(self.audio.get_sample_size(FORMAT))
        self.bot_wav.setframerate(SAMPLE_RATE)
    
    def _is_hallucination(self, text: str) -> bool:
        """Check if transcription is a hallucination (STRICT - only obvious ones)"""
        if not text or len(text.strip()) < 2:
            return True
        
        text_lower = text.lower().strip()
        
        # ✨ NEW: Check for repeated characters (hallucination pattern)
        if len(text) > 20:
            # Count unique characters
            unique_chars = len(set(text))
            total_chars = len(text)
            # If less than 10% unique characters, likely hallucination
            if unique_chars < total_chars * 0.1:
                print(f"[WARN] Filtered repeated character hallucination: '{text[:50]}...'")
                return True
        
        # Only filter if it's EXACTLY one of these terms (not just contains)
        if text_lower in ["موسیقی", "music", "song", "thank you"]:
            print(f"[WARN] Filtered hallucination: '{text}'")
            return True
        
        # Or if it contains noise markers
        for marker in ["[MUSIC]", "[BLANK_AUDIO]", "[NOISE]"]:
            if marker.lower() in text_lower:
                print(f"[WARN] Filtered noise marker: '{text}'")
                return True
        
        return False
    
    async def capture_audio_until_silence(self) -> bytes:
        """Capture from mic until silence detected"""
        print("🎤 Listening... (speak now, silence to end)")
        
        stream = self.audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=SAMPLE_RATE,
            input=True,
            frames_per_buffer=CHUNK_SIZE
        )
        
        frames = []
        silent_chunks = 0
        recording = False
        max_wait_chunks = 300  # ~15 seconds max wait
        wait_chunks = 0
        
        try:
            while True:
                data = stream.read(CHUNK_SIZE, exception_on_overflow=False)
                audio_chunk = np.frombuffer(data, dtype=np.int16)
                volume = np.abs(audio_chunk).mean()
                
                # Debug: Show volume every 20 chunks (~1 second)
                if wait_chunks % 20 == 0 and not recording:
                    print(f"   Volume: {volume:.0f} (threshold: {SILENCE_THRESHOLD})")
                
                if volume > SILENCE_THRESHOLD:
                    if not recording:
                        print(f"✓ Speech detected (volume: {volume:.0f})")
                    recording = True
                    silent_chunks = 0
                    frames.append(data)
                    wait_chunks = 0  # Reset timeout when speech detected
                elif recording:
                    frames.append(data)
                    silent_chunks += 1
                    
                    required_silent_chunks = int(SILENCE_DURATION * SAMPLE_RATE / CHUNK_SIZE)
                    if silent_chunks > required_silent_chunks:
                        print("✓ Silence detected, processing...")
                        break
                else:
                    # Not recording yet, increment wait counter
                    wait_chunks += 1
                    # ✨ TIMEOUT: If no speech for 15 seconds, prompt customer
                    if wait_chunks > max_wait_chunks:
                        print("⏱️ No response detected, prompting...")
                        break
        finally:
            stream.stop_stream()
            stream.close()
        
        return b''.join(frames)
    
    async def play_audio(self, audio_bytes: bytes) -> None:
        """Play audio to speaker"""
        stream = self.audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=SAMPLE_RATE,
            output=True
        )
        
        try:
            stream.write(audio_bytes)
        finally:
            stream.stop_stream()
            stream.close()
    
    async def run_conversation_turn(self) -> bool:
        """
        Run one turn of conversation
        Returns False if conversation should end
        """
        try:
            # Capture audio
            audio_bytes = await self.capture_audio_until_silence()
            
            # ✨ TIMEOUT HANDLING: If no audio captured (timeout), prompt customer
            if len(audio_bytes) == 0:
                print("[WARN] No audio captured (timeout).")
                # Agent prompts customer
                prompt = "جی، سن رہی ہوں. کچھ بولیں؟"
                print(f"🤖 Agent (prompt): {prompt}")
                audio_bytes = await self.processor.synthesize_speech(prompt)
                await self.play_audio(audio_bytes)
                return True
            
            # Transcribe
            urdu_text = await self.processor.process_audio(
                audio_bytes,
                language="ur"
            )
            
            if not urdu_text.strip():
                print("[WARN] Could not understand. Agent will ask to repeat.")
                # Agent asks to repeat
                repeat_msg = "Sorry, سنائی نہیں دیا. Dobara bol sakti hain?"
                print(f"🤖 Agent: {repeat_msg}")
                audio_bytes = await self.processor.synthesize_speech(repeat_msg)
                await self.play_audio(audio_bytes)
                return True
            
            # Filter hallucinations (ONLY obvious ones)
            if self._is_hallucination(urdu_text):
                print("[WARN] Ignoring hallucination, listening again...")
                return True
            
            print(f"📝 Customer (Urdu): {urdu_text}")
            
            # Save and add to history
            self.processor.save_message("customer", urdu_text)
            self.processor.add_to_history("user", urdu_text)
            
            # Get agent response
            response = await self.processor.get_agent_response(urdu_text)
            print(f"🤖 Agent (Urdu): {response}")
            
            # Save and add to history
            self.processor.save_message("bot", response)
            self.processor.add_to_history("assistant", response)
            
            # Synthesize and play
            print("🔊 Synthesizing speech...")
            audio_bytes = await self.processor.synthesize_speech(response)
            self.bot_wav.writeframes(audio_bytes)
            await self.play_audio(audio_bytes)
            
            # Check for end
            if any(word in urdu_text.lower() for word in ["خدا حافظ", "الوداع", "بائے", "bye"]):
                print("\n👋 Customer ended call...")
                return False
            
            if any(word in response.lower() for word in ["خدا حافظ", "الوداع", "allah hafiz"]):
                print("\n👋 Agent ended call...")
                return False
            
            return True
        
        except Exception as e:
            print(f"[ERROR] Error: {e}")
            import traceback
            traceback.print_exc()
            return True
    
    async def run(self) -> None:
        """Run full conversation"""
        print("\n" + "="*60)
        print("🎙️  LOCAL AUDIO SIMULATOR - Voice Agent Test")
        print("="*60)
        print(f"Call ID: {self.processor.call_sid}")
        print(f"Agent: {self.processor.agent.config.get('agent_name', 'Banking Assistant')}")
        print("="*60)
        
        # Play opening message
        opening = self.processor.get_opening_message()
        print(f"\n🤖 Agent: {opening}")
        audio_bytes = await self.processor.synthesize_speech(opening)
        self.bot_wav.writeframes(audio_bytes)
        await self.play_audio(audio_bytes)
        self.processor.save_message("bot", opening)
        
        print("="*60 + "\n")
        
        try:
            while await self.run_conversation_turn():
                await asyncio.sleep(0.1)
        finally:
            self.close()
    
    def close(self) -> None:
        """Clean up resources"""
        print("\n🧹 Cleaning up...")
        
        try:
            self.customer_wav.close()
            self.bot_wav.close()
        except Exception as e:
            print(f"[WARN] Error closing WAV: {e}")
        
        self.audio.terminate()
        self.processor.close()
        
        print(f"[OK] Recordings: rec_{self.processor.call_sid}_*.wav")
        print(f"[OK] Call logged with ID: {self.processor.call_sid}")

async def main():
    """Main entry point"""
    import json
    
    with open("scripts/oblique_sales_english.json", "r", encoding="utf-8") as f:
        agent_config = json.load(f)
    
    processor = CallProcessor(CallType.OUTBOUND, agent_config)
    simulator = LocalAudioSimulator(processor)
    await simulator.run()

if __name__ == "__main__":
    asyncio.run(main())