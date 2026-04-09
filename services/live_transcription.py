# services/live_transcription.py
"""
Real-Time Live Transcription Service

Enables supervisors to monitor active calls in real-time:
- Stream live transcripts as they happen
- Track call sentiment and stage changes
- Support multiple viewers per call
- Efficient room-based broadcasting
"""

import asyncio
import logging
from typing import Optional, Dict, List, Any, Callable
from datetime import datetime
from pydantic import BaseModel, Field
from enum import Enum

logger = logging.getLogger(__name__)


# ============================================================================
# SCHEMAS
# ============================================================================

class TranscriptType(str, Enum):
    """Type of transcript message"""
    CUSTOMER = "customer"
    BOT = "bot"
    SYSTEM = "system"


class LiveTranscriptMessage(BaseModel):
    """A single live transcript message"""
    call_sid: str
    message_id: str = Field(default_factory=lambda: datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    speaker: TranscriptType
    text: str
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    is_final: bool = True  # For streaming STT, can be interim
    confidence: Optional[float] = None
    duration_ms: Optional[int] = None  # Time since last message


class LiveCallState(BaseModel):
    """Current state of a live call"""
    call_sid: str
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    script_id: Optional[str] = None
    stage: Optional[str] = None
    sentiment: Optional[str] = None
    sentiment_score: Optional[float] = None
    start_time: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    messages: List[LiveTranscriptMessage] = Field(default_factory=list)
    viewer_count: int = 0
    is_active: bool = True


class LiveSentimentUpdate(BaseModel):
    """Real-time sentiment update"""
    call_sid: str
    sentiment: str
    sentiment_score: float
    customer_text: Optional[str] = None
    stage: Optional[str] = None
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class LiveStageChange(BaseModel):
    """Call stage transition event"""
    call_sid: str
    old_stage: str
    new_stage: str
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


# ============================================================================
# LIVE TRANSCRIPTION MANAGER
# ============================================================================

class LiveTranscriptionManager:
    """
    Manages real-time transcription streams for active calls.

    Features:
    - Track active calls with live transcription
    - Emit events to connected viewers
    - Buffer recent messages for late joiners
    - Handle viewer join/leave
    """

    def __init__(self):
        self.active_calls: Dict[str, LiveCallState] = {}
        self._emit_callback: Optional[Callable] = None
        self._message_buffer_size = 50  # Keep last 50 messages per call

    def set_emit_callback(self, callback: Callable):
        """Set the Socket.IO emit callback function"""
        self._emit_callback = callback

    async def _emit(self, event: str, data: dict, room: str = None):
        """Emit event to Socket.IO clients"""
        if self._emit_callback:
            try:
                await self._emit_callback(event, data, room)
            except Exception as e:
                logger.error(f"Failed to emit {event}: {e}")

    # =========================================================================
    # CALL LIFECYCLE
    # =========================================================================

    def start_call(
        self,
        call_sid: str,
        customer_name: str = None,
        customer_phone: str = None,
        script_id: str = None
    ) -> LiveCallState:
        """
        Register a new call for live transcription.

        Args:
            call_sid: Unique call identifier
            customer_name: Customer's name
            customer_phone: Customer's phone number
            script_id: Script being used

        Returns:
            LiveCallState for the new call
        """
        state = LiveCallState(
            call_sid=call_sid,
            customer_name=customer_name,
            customer_phone=customer_phone,
            script_id=script_id
        )
        self.active_calls[call_sid] = state

        # Emit call started event
        asyncio.create_task(self._emit('live:call_started', {
            'call_sid': call_sid,
            'customer_name': customer_name,
            'customer_phone': customer_phone,
            'script_id': script_id,
            'start_time': state.start_time
        }))

        logger.info(f"Live transcription started for call {call_sid}")
        return state

    def end_call(self, call_sid: str, outcome: str = None):
        """
        Mark call as ended and notify viewers.

        Args:
            call_sid: Call to end
            outcome: Final call outcome
        """
        if call_sid not in self.active_calls:
            return

        state = self.active_calls[call_sid]
        state.is_active = False

        # Emit call ended event
        asyncio.create_task(self._emit('live:call_ended', {
            'call_sid': call_sid,
            'outcome': outcome,
            'duration_seconds': self._calculate_duration(state),
            'message_count': len(state.messages),
            'final_sentiment': state.sentiment,
            'final_stage': state.stage
        }, room=f"live:{call_sid}"))

        # Also broadcast to active calls list
        asyncio.create_task(self._emit('live:call_ended', {
            'call_sid': call_sid,
            'outcome': outcome
        }))

        # Keep call in memory briefly for late viewers, then clean up
        asyncio.create_task(self._delayed_cleanup(call_sid, delay=60))

        logger.info(f"Live transcription ended for call {call_sid}")

    async def _delayed_cleanup(self, call_sid: str, delay: int = 60):
        """Remove call from active calls after delay"""
        await asyncio.sleep(delay)
        if call_sid in self.active_calls:
            del self.active_calls[call_sid]
            logger.debug(f"Cleaned up live call state for {call_sid}")

    def _calculate_duration(self, state: LiveCallState) -> int:
        """Calculate call duration in seconds"""
        try:
            start = datetime.fromisoformat(state.start_time)
            return int((datetime.utcnow() - start).total_seconds())
        except:
            return 0

    # =========================================================================
    # TRANSCRIPT STREAMING
    # =========================================================================

    async def add_transcript(
        self,
        call_sid: str,
        speaker: str,
        text: str,
        is_final: bool = True,
        confidence: float = None
    ) -> Optional[LiveTranscriptMessage]:
        """
        Add a transcript message and broadcast to viewers.

        Args:
            call_sid: Call to add transcript to
            speaker: "customer", "bot", or "system"
            text: Transcript text
            is_final: Whether this is final (vs interim) transcript
            confidence: STT confidence score

        Returns:
            The created LiveTranscriptMessage or None if call not found
        """
        if call_sid not in self.active_calls:
            # Auto-register call if not exists
            self.start_call(call_sid)

        state = self.active_calls[call_sid]

        # Calculate duration since last message
        duration_ms = None
        if state.messages:
            try:
                last_time = datetime.fromisoformat(state.messages[-1].timestamp)
                duration_ms = int((datetime.utcnow() - last_time).total_seconds() * 1000)
            except:
                pass

        # Create message
        message = LiveTranscriptMessage(
            call_sid=call_sid,
            speaker=TranscriptType(speaker) if speaker in ['customer', 'bot', 'system'] else TranscriptType.SYSTEM,
            text=text,
            is_final=is_final,
            confidence=confidence,
            duration_ms=duration_ms
        )

        # Add to buffer (only final messages)
        if is_final:
            state.messages.append(message)
            # Trim buffer if too large
            if len(state.messages) > self._message_buffer_size:
                state.messages = state.messages[-self._message_buffer_size:]

        # Emit to call room
        await self._emit('live:transcript', {
            'call_sid': call_sid,
            'message_id': message.message_id,
            'speaker': message.speaker.value,
            'text': text,
            'is_final': is_final,
            'confidence': confidence,
            'timestamp': message.timestamp,
            'duration_ms': duration_ms
        }, room=f"live:{call_sid}")

        return message

    async def update_sentiment(
        self,
        call_sid: str,
        sentiment: str,
        sentiment_score: float,
        customer_text: str = None,
        stage: str = None
    ):
        """
        Update call sentiment and broadcast to viewers.

        Args:
            call_sid: Call to update
            sentiment: Sentiment label (positive, neutral, negative)
            sentiment_score: Numeric sentiment score
            customer_text: Recent customer text (for context)
            stage: Current call stage
        """
        if call_sid not in self.active_calls:
            return

        state = self.active_calls[call_sid]
        state.sentiment = sentiment
        state.sentiment_score = sentiment_score
        if stage:
            state.stage = stage

        # Emit sentiment update
        await self._emit('live:sentiment', {
            'call_sid': call_sid,
            'sentiment': sentiment,
            'sentiment_score': sentiment_score,
            'customer_text': customer_text[:100] if customer_text else None,
            'stage': stage,
            'timestamp': datetime.utcnow().isoformat()
        }, room=f"live:{call_sid}")

    async def update_stage(self, call_sid: str, old_stage: str, new_stage: str):
        """
        Update call stage and notify viewers.

        Args:
            call_sid: Call to update
            old_stage: Previous stage
            new_stage: New stage
        """
        if call_sid not in self.active_calls:
            return

        state = self.active_calls[call_sid]
        state.stage = new_stage

        # Emit stage change
        await self._emit('live:stage_change', {
            'call_sid': call_sid,
            'old_stage': old_stage,
            'new_stage': new_stage,
            'timestamp': datetime.utcnow().isoformat()
        }, room=f"live:{call_sid}")

    # =========================================================================
    # VIEWER MANAGEMENT
    # =========================================================================

    def viewer_join(self, call_sid: str) -> Optional[LiveCallState]:
        """
        Handle viewer joining a call's live feed.

        Args:
            call_sid: Call to join

        Returns:
            Current call state with message history, or None if not found
        """
        if call_sid not in self.active_calls:
            return None

        state = self.active_calls[call_sid]
        state.viewer_count += 1

        logger.debug(f"Viewer joined live feed for {call_sid}, count={state.viewer_count}")
        return state

    def viewer_leave(self, call_sid: str):
        """
        Handle viewer leaving a call's live feed.

        Args:
            call_sid: Call to leave
        """
        if call_sid not in self.active_calls:
            return

        state = self.active_calls[call_sid]
        state.viewer_count = max(0, state.viewer_count - 1)

        logger.debug(f"Viewer left live feed for {call_sid}, count={state.viewer_count}")

    # =========================================================================
    # QUERY METHODS
    # =========================================================================

    def get_active_calls(self) -> List[Dict[str, Any]]:
        """
        Get list of all active calls available for live monitoring.

        Returns:
            List of active call summaries
        """
        calls = []
        for call_sid, state in self.active_calls.items():
            if state.is_active:
                calls.append({
                    'call_sid': call_sid,
                    'customer_name': state.customer_name,
                    'customer_phone': state.customer_phone,
                    'script_id': state.script_id,
                    'stage': state.stage,
                    'sentiment': state.sentiment,
                    'start_time': state.start_time,
                    'message_count': len(state.messages),
                    'viewer_count': state.viewer_count,
                    'duration_seconds': self._calculate_duration(state)
                })
        return calls

    def get_call_state(self, call_sid: str) -> Optional[Dict[str, Any]]:
        """
        Get full state for a specific call.

        Args:
            call_sid: Call to get state for

        Returns:
            Full call state including message history
        """
        if call_sid not in self.active_calls:
            return None

        state = self.active_calls[call_sid]
        return {
            'call_sid': state.call_sid,
            'customer_name': state.customer_name,
            'customer_phone': state.customer_phone,
            'script_id': state.script_id,
            'stage': state.stage,
            'sentiment': state.sentiment,
            'sentiment_score': state.sentiment_score,
            'start_time': state.start_time,
            'is_active': state.is_active,
            'viewer_count': state.viewer_count,
            'duration_seconds': self._calculate_duration(state),
            'messages': [
                {
                    'message_id': m.message_id,
                    'speaker': m.speaker.value,
                    'text': m.text,
                    'timestamp': m.timestamp,
                    'is_final': m.is_final,
                    'confidence': m.confidence,
                    'duration_ms': m.duration_ms
                }
                for m in state.messages
            ]
        }

    def get_stats(self) -> Dict[str, Any]:
        """Get live transcription statistics"""
        active_count = sum(1 for s in self.active_calls.values() if s.is_active)
        total_viewers = sum(s.viewer_count for s in self.active_calls.values())
        total_messages = sum(len(s.messages) for s in self.active_calls.values())

        return {
            'active_calls': active_count,
            'total_tracked_calls': len(self.active_calls),
            'total_viewers': total_viewers,
            'total_messages': total_messages
        }


# ============================================================================
# SINGLETON
# ============================================================================

_live_manager: Optional[LiveTranscriptionManager] = None

def get_live_manager() -> LiveTranscriptionManager:
    """Get or create LiveTranscriptionManager singleton"""
    global _live_manager
    if _live_manager is None:
        _live_manager = LiveTranscriptionManager()
    return _live_manager