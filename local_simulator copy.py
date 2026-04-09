# local_simulator.py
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

# Configuration
CHUNK_SIZE = 2048
FORMAT = pyaudio.paInt16
CHANNELS = 1
SAMPLE_RATE = 16000
SILENCE_THRESHOLD = 300
SILENCE_DURATION = 2.5

class LocalAudioSimulator:
    """
    I/O Layer for local testing
    Handles: Microphone input, Speaker output, WAV recording
    Delegates business logic to CallProcessor
    """
    
    def __init__(self, call_processor: CallProcessor):
        self.processor = call_processor
        self.audio = pyaudio.PyAudio()
        
        # Recording only (no business logic here)
        ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        self.customer_wav = wave.open(f"rec_{self.processor.call_sid}_customer.wav", "wb")
        self.customer_wav.setnchannels(CHANNELS)
        self.customer_wav.setsampwidth(self.audio.get_sample_size(FORMAT))
        self.customer_wav.setframerate(SAMPLE_RATE)
        
        self.bot_wav = wave.open(f"rec_{self.processor.call_sid}_bot.wav", "wb")
        self.bot_wav.setnchannels(CHANNELS)
        self.bot_wav.setsampwidth(self.audio.get_sample_size(FORMAT))
        self.bot_wav.setframerate(SAMPLE_RATE)
    
    def _detect_silence(self, audio_chunk: np.ndarray) -> bool:
        """Detect silence in audio chunk"""
        energy = np.sqrt(np.mean(audio_chunk.astype(np.float32) ** 2))
        return energy < SILENCE_THRESHOLD
    
    async def capture_audio_until_silence(self) -> bytes:
        """Capture microphone audio until silence detected"""
        stream = self.audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=SAMPLE_RATE,
            input=True,
            frames_per_buffer=CHUNK_SIZE
        )
        
        print("\n🎤 Listening... (speak now, silence to end)")
        audio_buffer = []
        silence_chunks = 0
        silence_chunks_threshold = int(SILENCE_DURATION * SAMPLE_RATE / CHUNK_SIZE)
        
        try:
            while True:
                data = stream.read(CHUNK_SIZE)
                audio_buffer.append(data)
                audio_np = np.frombuffer(data, dtype=np.int16)
                
                if self._detect_silence(audio_np):
                    silence_chunks += 1
                    if silence_chunks > silence_chunks_threshold:
                        print("✓ Silence detected, processing...")
                        break
                else:
                    silence_chunks = 0
        finally:
            stream.stop_stream()
            stream.close()
        
        audio_bytes = b"".join(audio_buffer)
        self.customer_wav.writeframes(audio_bytes)
        return audio_bytes
    
    async def play_audio(self, audio_bytes: bytes) -> None:
        """Play audio through speakers"""
        stream = self.audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=SAMPLE_RATE,
            output=True,
            frames_per_buffer=CHUNK_SIZE
        )
        
        try:
            stream.write(audio_bytes)
        finally:
            stream.stop_stream()
            stream.close()
    
    async def run_conversation_turn(self) -> bool:
        """
        Run one turn: capture → transcribe → respond → play
        Returns: True to continue, False to end
        """
        try:
            # Capture audio from microphone
            audio_bytes = await self.capture_audio_until_silence()
            
            if len(audio_bytes) == 0:
                print("[WARN]  No audio captured.")
                return True
            
            # Transcribe Urdu audio → Urdu text (NO TRANSLATION)
            urdu_text = await self.processor.process_audio(
                audio_bytes,
                language="ur"
            )
            
            if not urdu_text.strip():
                print("[WARN]  Could not understand. Please repeat.")
                return True
            
            print(f"📝 Customer (Urdu): {urdu_text}")
            
            # Save and add to history
            self.processor.save_message("customer", urdu_text)
            self.processor.add_to_history("user", urdu_text)
            
            # Get agent response (Urdu in, Urdu out)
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
            
            # Check for end conditions (customer or bot says goodbye)
            if any(word in urdu_text.lower() for word in ["خدا حافظ", "الوداع", "بائے", "bye"]):
                print("\n👋 Customer ended call...")
                return False
            
            if any(word in response.lower() for word in ["خدا حافظ", "الوداع"]):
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
                await asyncio.sleep(0.5)
        finally:
            self.close()
    
    def close(self) -> None:
        """Clean up resources"""
        print("\n🧹 Cleaning up...")
        
        try:
            self.customer_wav.close()
            self.bot_wav.close()
        except Exception as e:
            print(f"[WARN]  Error closing WAV: {e}")
        
        self.audio.terminate()
        self.processor.close()
        
        print(f"[OK] Recordings: rec_{self.processor.call_sid}_*.wav")
        print(f"[OK] Call logged with ID: {self.processor.call_sid}")

async def main():
    """Main entry point"""
    import json
    
    # Load script from JSON file
    with open("scripts/banking_agent.json", "r", encoding="utf-8") as f:
        agent_config = json.load(f)
    
    # Create processor (business logic)
    processor = CallProcessor(CallType.OUTBOUND, agent_config)
    
    # Create simulator (I/O layer)
    simulator = LocalAudioSimulator(processor)
    
    # Run
    await simulator.run()

if __name__ == "__main__":
    asyncio.run(main())