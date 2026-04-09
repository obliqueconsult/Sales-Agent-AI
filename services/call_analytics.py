# services/call_analytics.py
"""
Centralized Call Analytics & Persistence Layer
Clean interface for saving all call data
"""

import asyncio
from datetime import datetime
from typing import Optional, Dict, Any
from app.db.db import CallDB
import logging

logger = logging.getLogger(__name__)


class CallAnalytics:
    """
    Persistence layer for call data
    Single responsibility: Save everything about a call
    """
    
    def __init__(self, call_sid: str):
        self.call_sid = call_sid
        self.costs = {
            "whisper": 0.0,
            "gpt": 0.0,
            "tts": 0.0,
            "total": 0.0
        }
        self.turn_count = 0
        self.question_count = 0
        
    # ========================================================================
    # CALL LIFECYCLE
    # ========================================================================
    
    async def create_call(
        self,
        call_type: str,
        script_id: str,
        customer_phone: Optional[str] = None,
        customer_name: Optional[str] = None,
        stream_sid: str = ""
    ):
        """Create call record"""
        try:
            await asyncio.to_thread(
                CallDB.create_call,
                call_sid=self.call_sid,
                stream_sid=stream_sid,
                call_type=call_type,
                script_id=script_id,
                customer_phone=customer_phone,
                customer_name=customer_name
            )
            logger.info(f"📝 Call created: {self.call_sid}")
        except Exception as e:
            logger.error(f"❌ Error creating call: {e}")
    
    async def end_call(
        self,
        outcome: Optional[str] = None,
        interested: Optional[bool] = None,
        sentiment: Optional[str] = None,
        sentiment_score: Optional[float] = None,
        sentiment_history: Optional[list] = None,
        collected_answers: Optional[Dict] = None,
        final_stage: Optional[str] = None
    ):
        """End call and save final data with full analysis"""
        try:
            # Build comprehensive metadata
            metadata = {
                "costs": self.costs,
                "total_cost": self.costs["total"],
                "turn_count": self.turn_count,
                "question_count": self.question_count,
                "final_stage": final_stage,
                "analysis": {
                    "sentiment_history": sentiment_history or [],
                    "collected_answers": collected_answers or {},
                    "sentiment_trend": self._calculate_sentiment_trend(sentiment_history)
                }
            }

            await asyncio.to_thread(
                CallDB.end_call,
                self.call_sid,
                outcome=outcome,
                interested=interested,
                metadata=metadata,
                sentiment=sentiment,
                sentiment_score=sentiment_score
            )

            logger.info(f"✅ Call ended: {self.call_sid}")
            logger.info(f"💰 Total cost: ${self.costs['total']:.4f}")
            logger.info(f"🔄 Total turns: {self.turn_count}")
            logger.info(f"💭 Final sentiment: {sentiment} ({sentiment_score})")
            logger.info(f"📊 Final stage: {final_stage}")

        except Exception as e:
            logger.error(f"❌ Error ending call: {e}")

    def _calculate_sentiment_trend(self, sentiment_history: Optional[list]) -> str:
        """Calculate sentiment trend from history"""
        if not sentiment_history or len(sentiment_history) < 2:
            return "stable"

        # Get first and last scores
        first_score = sentiment_history[0].get("score", 0.5)
        last_score = sentiment_history[-1].get("score", 0.5)

        diff = last_score - first_score
        if diff > 0.15:
            return "improving"
        elif diff < -0.15:
            return "declining"
        else:
            return "stable"
    
    # ========================================================================
    # MESSAGES
    # ========================================================================
    
    async def save_message(
        self,
        role: str,
        text: str,
        stage: Optional[str] = None,
        metadata: Optional[Dict] = None
    ):
        """Save a conversation message"""
        try:
            # Build metadata
            msg_metadata = metadata or {}
            if stage:
                msg_metadata["stage"] = stage
            
            await asyncio.to_thread(
                CallDB.save_message,
                self.call_sid,
                role,
                text,
                "text",
                msg_metadata if msg_metadata else None
            )
            
            # Increment turn count
            if role in ["customer", "user"]:
                self.turn_count += 1
            
            logger.debug(f"💾 Message saved: {role} [{stage or 'no_stage'}]")
            
        except Exception as e:
            logger.error(f"❌ Error saving message: {e}")
    
    async def save_question(self, question_text: str, stage: Optional[str] = None):
        """Track that customer asked a question"""
        try:
            self.question_count += 1
            
            metadata = {
                "type": "question_detected",
                "stage": stage,
                "question_number": self.question_count
            }
            
            await asyncio.to_thread(
                CallDB.save_message,
                self.call_sid,
                "system",
                f"Question: {question_text}",
                "event",
                metadata
            )
            
            logger.info(f"❓ Question #{self.question_count}: {question_text[:50]}")
            
        except Exception as e:
            logger.error(f"❌ Error saving question: {e}")
    
    # ========================================================================
    # COSTS
    # ========================================================================
    
    def track_whisper_cost(self, audio_duration_seconds: float):
        """Track Whisper STT cost"""
        # Azure Whisper: $0.006 per minute
        minutes = audio_duration_seconds / 60
        cost = minutes * 0.006
        
        self.costs["whisper"] += cost
        self.costs["total"] += cost
        
        logger.debug(f"💰 Whisper: +${cost:.6f} (total: ${self.costs['whisper']:.4f})")
    
    def track_gpt_cost(self, input_tokens: int, output_tokens: int):
        """Track GPT cost"""
        # GPT-4o-mini: $0.150/1M input, $0.600/1M output
        input_cost = (input_tokens / 1_000_000) * 0.150
        output_cost = (output_tokens / 1_000_000) * 0.600
        total_cost = input_cost + output_cost
        
        self.costs["gpt"] += total_cost
        self.costs["total"] += total_cost
        
        logger.debug(f"💰 GPT: +${total_cost:.6f} (total: ${self.costs['gpt']:.4f})")
    
    def track_tts_cost(self, character_count: int):
        """Track TTS cost"""
        # ElevenLabs: ~$0.30 per 1000 characters
        cost = (character_count / 1000) * 0.30
        
        self.costs["tts"] += cost
        self.costs["total"] += cost
        
        logger.debug(f"💰 TTS: +${cost:.6f} (total: ${self.costs['tts']:.4f})")
    
    # ========================================================================
    # EVENTS
    # ========================================================================
    
    async def save_event(
        self,
        event_type: str,
        description: str,
        metadata: Optional[Dict] = None
    ):
        """Save system event (error, stage change, etc)"""
        try:
            await asyncio.to_thread(
                CallDB.save_message,
                self.call_sid,
                "system",
                description,
                "event",
                metadata or {"event_type": event_type}
            )
            
            logger.debug(f"📌 Event: {event_type} - {description}")
            
        except Exception as e:
            logger.error(f"❌ Error saving event: {e}")
    
    async def save_stage_change(self, old_stage: str, new_stage: str):
        """Track conversation stage changes"""
        await self.save_event(
            "stage_change",
            f"Stage: {old_stage} → {new_stage}",
            {"old_stage": old_stage, "new_stage": new_stage}
        )
    
    async def save_error(self, error_type: str, error_message: str):
        """Track errors during call"""
        await self.save_event(
            "error",
            f"{error_type}: {error_message}",
            {"error_type": error_type, "error_message": error_message}
        )
    
    # ========================================================================
    # ANALYTICS HELPERS
    # ========================================================================
    
    def get_current_costs(self) -> Dict[str, float]:
        """Get current cost breakdown"""
        return self.costs.copy()
    
    def get_call_summary(self) -> Dict[str, Any]:
        """Get summary of call so far"""
        return {
            "call_sid": self.call_sid,
            "turns": self.turn_count,
            "questions": self.question_count,
            "costs": self.costs.copy(),
            "total_cost": self.costs["total"]
        }