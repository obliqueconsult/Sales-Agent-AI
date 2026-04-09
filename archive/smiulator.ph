# simulator.py - Simple voice testing with laptop mic
"""
Dead simple voice agent testing
Uses CallProcessor directly - no APIs, no WebSocket
"""

import asyncio
import pyaudio
import numpy as np
import json
import os
from datetime import datetime

# Import your existing backend components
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
        self.volume_threshold = 1500
        
        # Load config
        config_path = "config/oblique_consult_config.json"
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        print(f"✅ Loaded config: {self.config.get('company')}")
        
        # Create processor (same as backend!)
        self.processor = CallProcessor(
            call_type=CallType.OUTBOUND,
            agent_config=self.config,
            call_sid=f"TEST_{datetime.now().strftime('%H%M%S')}"
        )
        
        print(f"✅ Processor ready")
    
    def get_volume(self, data):
        """Calculate audio volume"""
        arr = np.frombuffer(data, dtype=np.int16)
        return np.sqrt(np.mean(arr.astype(float)**2))
    
    def play_audio(self, audio_bytes):
        """Play audio through speakers"""
        stream = self.audio.open(
            format=self.FORMAT,
            channels=1,
            rate=self.RATE,
            output=True
        )
        
        # Play in chunks
        for i in range(0, len(audio_bytes), 1024):
            stream.write(audio_bytes[i:i+1024])
        
        stream.close()
    
    async def process_speech(self, audio_data):
        """Process recorded speech"""
        try:
            print(f"\n{'='*50}")
            print("🎤 Processing audio...")
            
            # STT
            text = await self.processor.translate_audio_to_english(audio_data, "en")
            
            if not text or len(text.strip()) < 2:
                print("⚠️ No speech detected")
                return
            
            print(f"📝 You: {text}")
            
            # Add to history
            await self.processor.add_to_history("user", text)
            
            # Get response
            response = await self.processor.get_agent_response(text)
            print(f"🤖 Agent: {response}")
            
            # Add to history
            await self.processor.add_to_history("assistant", response)
            
            # TTS
            audio = await self.processor.synthesize_speech(response)
            
            # Play
            print("🔊 Playing response...")
            self.play_audio(audio)
            
            print(f"{'='*50}\n")
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
    
    async def listen(self):
        """Listen to microphone"""
        stream = self.audio.open(
            format=self.FORMAT,
            channels=1,
            rate=self.RATE,
            input=True,
            frames_per_buffer=self.CHUNK
        )
        
        print("\n🎤 Listening... (Ctrl+C to stop)\n")
        
        try:
            while True:
                # Read audio
                data = stream.read(self.CHUNK, exception_on_overflow=False)
                volume = self.get_volume(data)
                
                # Speech detection
                if volume >= self.volume_threshold:
                    if not self.speaking:
                        print(f"🗣️ Speaking... ({volume:.0f})")
                        self.speaking = True
                    
                    self.silence_count = 0
                    self.buffer.extend(data)
                    
                else:
                    if self.speaking:
                        self.silence_count += 1
                        self.buffer.extend(data)
                        
                        # End of speech
                        if self.silence_count >= self.silence_needed:
                            print("✋ Speech ended")
                            
                            # Process
                            audio_copy = bytes(self.buffer)
                            self.buffer.clear()
                            self.speaking = False
                            self.silence_count = 0
                            
                            await self.process_speech(audio_copy)
                
                await asyncio.sleep(0.01)
        
        finally:
            stream.close()
    
    async def run(self):
        """Run the test"""
        try:
            print("\n" + "="*50)
            print("🎙️  VOICE AGENT TEST")
            print("="*50 + "\n")
            
            # Play opening
            customer_name = self.config.get('customer_name', 'there')
            customer_phone = self.config.get('customer_phone', '')
            opening = self.processor.get_opening_message(customer_name, customer_phone)
            
            print(f"🤖 Agent: {opening}\n")
            
            opening_audio = await self.processor.synthesize_speech(opening)
            await self.processor.add_to_history("assistant", opening)
            
            print("🔊 Playing opening...")
            self.play_audio(opening_audio)
            
            # Start listening
            await self.listen()
            
        except KeyboardInterrupt:
            print("\n\n⏹️ Stopping...\n")
        
        finally:
            self.audio.terminate()
            self.processor.close()
            print("✅ Done")


async def main():
    tester = SimpleVoiceTest()
    await tester.run()


if __name__ == "__main__":
    asyncio.run(main())