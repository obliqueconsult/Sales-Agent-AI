# services/call_processor.py
"""
Call Processor - Core business logic independent of I/O
Used by Twilio, SIP, Simulator, or any other caller
"""

import asyncio
from email import message
import os
from dotenv import load_dotenv
import logging
logger = logging.getLogger("call_processor")
load_dotenv()  # Add at top
import numpy as np
from typing import Optional, Dict, List, Callable
from services.whisper_service import WhisperService
from services.tts_service import TTSService
from services.conversation_agent import ConversationAgentFactory, CallType
from app.db.db import CallDB
from datetime import datetime

class CallProcessor:
    """
    Core call processing logic - agnostic to input/output transport
    
    Responsibilities:
    - STT (Whisper)
    - Agent logic (conversation)
    - TTS (Google/ElevenLabs)
    - Database persistence
    """
    
    def __init__(self, call_type: CallType = CallType.OUTBOUND, 
             agent_config: Dict = None, call_sid: str = None):
        self.call_type = call_type
        self.agent_config = agent_config or {}
        self.call_sid = call_sid or f"call_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        
        # Initialize agent
        self.agent = ConversationAgentFactory.create_agent(call_type, agent_config)
        
        self.stt = WhisperService(
            model_size=os.getenv("WHISPER_MODEL_SIZE", "small"),
            device=os.getenv("WHISPER_DEVICE", "cpu")
        )
        
        tts_provider = os.getenv("TTS_PROVIDER", "deepgram")
        print(f"🔍 CallProcessor: Initializing TTS provider: {tts_provider}")
        
        if tts_provider.lower() == "elevenlabs":
            self.tts = TTSService(
                provider="elevenlabs",
                voice_id="56bWURjYFHyYyVf490Dp",
                model="eleven_multilingual_v2",
                expressive=False
            )
        else:
            self.tts = TTSService(
                provider="google",
                lang=os.getenv("TTS_OUTPUT_LANGUAGE", "ur-IN"),
                voice=os.getenv("TTS_OUTPUT_VOICE", "ur-IN-Chirp3-HD-Charon"),
                sample_rate=8000
            )
        
        self.audio_format = self.tts.get_format()  # ← Add this
        print(f"[OK] Audio format: {self.audio_format}")
        
        
        self.conversation_history = []
    
        if call_sid:
            try:
                CallDB.create_call(
                    call_sid=self.call_sid,
                    stream_sid="",
                    call_type=call_type.value,
                    script_id=agent_config.get("agent_name", "unknown") if agent_config else "unknown",
                    customer_phone=agent_config.get("customer_phone") if agent_config else None,
                    customer_name=agent_config.get("customer_name") if agent_config else None
                )
            except Exception as e:
                print(f"[WARN] Could not create call in DB: {e}")

    async def process_audio(self, audio_bytes: bytes, language: str = "ur") -> str:
        """
        STT: Convert audio to text
        
        Args:
            audio_bytes: PCM16 audio
            language: Language code (ur, en, hi, etc)
        
        Returns:
            Transcribed text
        """
        import asyncio
        loop = asyncio.get_event_loop()
        transcript = await loop.run_in_executor(
            None,
            self.stt.transcribe,
            audio_bytes,
            language
        )
        return transcript
    
    async def translate_audio_to_english(self, audio_bytes: bytes, source_language: str = "ur") -> str:
        """Translate audio to English using Whisper"""
        english_text = await self.stt.translate_to_english(audio_bytes, source_language)
        return english_text

    async def add_to_history(self, role: str, content: str) -> None:
        """Add message to conversation history for context"""
        self.conversation_history.append({
            "role": role,
            "content": content
        })
        print(f"📚 History size: {len(self.conversation_history)} messages")  # ADD THIS    
        
    async def get_agent_response(self, user_text: str) -> str:
        """
        Agent Logic: Get response based on conversation rules or LLM
        
        Args:
            user_text: Customer's message
        
        Returns:
            Agent's response text
        """
        response = await self.agent.get_response(user_text, self.conversation_history)
        return response
    
    async def synthesize_speech(self, text: str) -> bytes:
        """
        TTS: Convert text to audio
        Returns: ulaw 8kHz (ElevenLabs) or PCM16 8kHz (Google)
        """
        try:
            audio_bytes = self.tts.synthesize(text)
            print(f"🔍 CallProcessor: Generated {len(audio_bytes)} bytes")
            return audio_bytes
            
        except Exception as e:
            print(f"[ERROR] TTS synthesis error in CallProcessor: {e}")
            import traceback
            traceback.print_exc()
            raise
        
    async def save_message(self, role: str, text: str):
        """Save message to database - NON-BLOCKING"""
        try:
            message = {
                "call_sid": self.call_sid,
                "role": role,
                "text": text,
                "timestamp": datetime.utcnow()
            }
            # schedule background DB save
            asyncio.create_task(self._save_message_async(message))

        except Exception as e:
            logger.error(f"Error scheduling message save: {e}")


    async def _save_message_async(self, message: dict):
        """Actual async save"""
        try:
            # CORRECT SIGNATURE CALL
            await asyncio.to_thread(
                CallDB.save_message,
                message["call_sid"],     # call_sid
                message["role"],         # speaker
                message["text"],         # message_text
                "text",                  # message_type
                None                     # metadata
            )

            text_preview = (
                message["text"][:50] + "..."
                if len(message["text"]) > 50 else message["text"]
            )
            print(f"💾 Message saved: {message['role']} - {text_preview}")

        except Exception as e:
            logger.error(f"Error saving message: {e}")

    
    def get_opening_message(self,customer_name,customer_phone) -> str:
        """Get agent's opening message for outbound calls"""
        return self.agent.get_opening_message(customer_name,customer_phone)
    
    def close(self, outcome: str = None, interested: Optional[bool] = None) -> None:
        """Clean up call state and persist call end in DB.

        This will mark the call completed in the DB and optionally set outcome/interested.
         Args:
             outcome: Call outcome string
             interested: Whether customer was interested
         """
        try:
            # Persist call end and compute duration (CallDB.end_call handles start lookup)
            try:
                CallDB.end_call(self.call_sid, outcome=outcome, interested=interested)
            except Exception as e:
                # Log but continue; don't raise inside close()
                logger.exception(f"Error ending call {self.call_sid}: {e}")

            # If your TTS/STT services require teardown, do it here.
            # Example: if self.tts has a close/shutdown method:
            try:
                if hasattr(self.tts, "shutdown"):
                    self.tts.shutdown()
            except Exception:
                logger.debug("TTS provider shutdown failed (non-fatal).", exc_info=True)

        except Exception as e:
            # Fallback logging
            logger.exception(f"Unexpected error during CallProcessor.close: {e}")
