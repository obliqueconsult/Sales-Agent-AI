# services/elevenlabs_streaming.py - REAL-TIME WebSocket STT (~100-300ms latency)
"""
ElevenLabs WebSocket Streaming STT - Real-time transcription using Scribe model

Uses WebSocket streaming for real-time speech-to-text transcription.
Based on ElevenLabs' Realtime Speech-to-Text API.

Key Features:
- Real-time streaming: Results in ~100-300ms
- VAD-based endpointing: Automatic speech end detection
- Partial results: See transcription as user speaks
- Multiple language support

Usage:
    stt = ElevenLabsStreamingSTT()
    await stt.start_stream(language="en")

    # As audio arrives from Twilio:
    await stt.send_audio(audio_chunk)

    # Get final transcript when speech ends:
    transcript = await stt.get_transcript()

    await stt.stop_stream()
"""

import os
import asyncio
import time
import json
import base64
import logging
from typing import Optional, Callable, Awaitable

logger = logging.getLogger(__name__)


class ElevenLabsStreamingSTT:
    """
    Real-time streaming STT using ElevenLabs WebSocket API (Scribe model)

    Latency: ~100-300ms (real-time streaming)
    """

    # WebSocket endpoint
    WS_URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"

    def __init__(self):
        """Initialize ElevenLabs streaming client"""
        self.api_key = os.getenv("ELEVENLABS_API_KEY")
        if not self.api_key:
            raise ValueError("Missing ELEVENLABS_API_KEY")

        self.ws = None
        self.is_connected = False
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self.last_audio_time = 0
        self._receive_task = None
        self._transcript_ready = asyncio.Event()
        self._lock = asyncio.Lock()

        # Rate limiting to prevent queue_overflow
        self._send_queue = asyncio.Queue(maxsize=50)  # Buffer up to 50 chunks (~1.6s)
        self._send_task = None
        self._chunks_sent = 0
        self._last_send_time = 0

        # Callback for real-time transcripts (optional)
        self.on_transcript: Optional[Callable[[str, bool], Awaitable[None]]] = None

        # Check low latency mode for display
        low_latency = os.getenv("ELEVENLABS_LOW_LATENCY_MODE", "true").lower() == "true"

        print("=" * 60)
        print("🎤 ELEVENLABS STREAMING STT INITIALIZED")
        print(f"   ⚡ Mode: WebSocket (real-time)")
        print(f"   🎯 Low latency mode: {'ENABLED' if low_latency else 'DISABLED'}")
        print(f"   🎯 Expected latency: {'200-500ms' if low_latency else '400-700ms'}")
        print("=" * 60)

    async def start_stream(self, language: str = "en", sample_rate: int = 8000):
        """
        Start a new streaming session

        Args:
            language: Language code (en, ar, etc.). Use ISO 639-1 format.
            sample_rate: Audio sample rate (8000 for telephony)
        """
        import websockets

        if self.is_connected:
            await self.stop_stream()

        # Build WebSocket URL with parameters
        # Using pcm_8000 for 8kHz PCM16 audio (Twilio format after mulaw conversion)
        # ElevenLabs also supports ulaw_8000 directly
        audio_format = "pcm_8000" if sample_rate == 8000 else f"pcm_{sample_rate}"

        # Check for low-latency mode (env var for rollback safety)
        low_latency_mode = os.getenv("ELEVENLABS_LOW_LATENCY_MODE", "true").lower() == "true"

        # VAD silence threshold: lower = faster response but risk of cutting off speech
        # Low latency: 300ms (ElevenLabs minimum seems to be ~0.3), Standard: 400ms
        # Note: 0.25 causes "invalid_request" error - ElevenLabs doesn't allow below ~0.3
        vad_silence = "0.3" if low_latency_mode else "0.4"

        params = {
            "model_id": "scribe_v2_realtime",
            "audio_format": audio_format,
            "language_code": language,
            "commit_strategy": "vad",  # Use VAD for automatic speech end detection
            "include_timestamps": "false",  # Disable for speed
            "include_language_detection": "false",  # Disable for speed
            # VAD settings for telephony - BALANCED (accuracy over speed)
            # FIXED: Previous settings too aggressive, causing hallucinations on noise
            "vad_threshold": "0.5",  # Higher = less sensitive to noise (was 0.3)
            "vad_silence_threshold_secs": vad_silence,  # 300ms (low latency) or 400ms (standard)
            "min_speech_duration_ms": "200",  # Minimum 200ms of speech (was 50 - too short)
            "min_silence_duration_ms": "150",  # Minimum 150ms silence before commit (was 50)
        }

        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"{self.WS_URL}?{query_string}"

        headers = {
            "xi-api-key": self.api_key
        }

        try:
            print(f"🔌 Connecting to ElevenLabs WebSocket...")
            print(f"   URL: {self.WS_URL}?model_id=scribe_v2_realtime&language={language}...")

            # Try connecting with headers
            try:
                self.ws = await asyncio.wait_for(
                    websockets.connect(
                        url,
                        additional_headers=headers
                    ),
                    timeout=5.0
                )
            except TypeError:
                # Fallback for older websockets versions
                self.ws = await asyncio.wait_for(
                    websockets.connect(
                        url,
                        extra_headers=headers
                    ),
                    timeout=5.0
                )

            self.is_connected = True
            self.current_transcript = ""
            self.interim_transcript = ""
            self.speech_final = False
            self._transcript_ready.clear()

            # Start receiving messages
            self._receive_task = asyncio.create_task(self._receive_loop())

            print(f"✅ ElevenLabs WebSocket CONNECTED (language={language})")
            print(f"   ⚡ Real-time streaming active")
            print(f"   🎯 VAD silence threshold: {vad_silence}s")

        except asyncio.TimeoutError:
            print(f"❌ ElevenLabs WebSocket connection TIMEOUT (>5s)")
            print(f"   This may be due to network latency from your location")
            self.is_connected = False
            raise

        except Exception as e:
            print(f"❌ ElevenLabs WebSocket connection failed: {type(e).__name__}: {e}")
            self.is_connected = False
            raise

    async def send_audio(self, audio_bytes: bytes):
        """
        Send audio chunk to ElevenLabs for real-time transcription

        Args:
            audio_bytes: PCM16 audio at 8kHz (raw bytes from Twilio after mulaw conversion)

        Rate-limited to prevent queue_overflow errors.
        """
        if not self.is_connected or not self.ws:
            return

        try:
            # ElevenLabs expects base64-encoded audio in input_audio_chunk message
            audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')

            message = {
                "message_type": "input_audio_chunk",
                "audio_base_64": audio_b64
            }

            # Rate limiting: Ensure minimum gap between sends to prevent queue_overflow
            # Twilio sends ~32ms chunks, we send at same pace with small buffer
            current_time = time.time()
            time_since_last = current_time - self._last_send_time

            # If sending too fast (< 20ms gap), yield to event loop
            if time_since_last < 0.020:
                await asyncio.sleep(0.005)  # Small yield to prevent queue buildup

            await self.ws.send(json.dumps(message))
            self._last_send_time = time.time()
            self.last_audio_time = self._last_send_time
            self._chunks_sent += 1

        except Exception as e:
            print(f"❌ Error sending audio to ElevenLabs: {e}")
            self.is_connected = False

    async def send_keepalive(self):
        """
        Send keepalive to maintain WebSocket connection.

        Use this when not sending audio (e.g., while bot is speaking)
        to prevent timeout.
        """
        if not self.is_connected or not self.ws:
            return False

        try:
            # Send empty audio chunk as keepalive
            message = {
                "message_type": "input_audio_chunk",
                "audio_base_64": ""
            }
            await self.ws.send(json.dumps(message))
            self.last_audio_time = time.time()
            return True
        except Exception as e:
            print(f"❌ Error sending keepalive to ElevenLabs: {e}")
            self.is_connected = False
            return False

    async def commit(self):
        """
        Manually commit audio for transcription.

        Use this when you know the user has finished speaking
        (e.g., based on silence detection).
        """
        if not self.is_connected or not self.ws:
            return

        try:
            message = {
                "message_type": "input_audio_chunk",
                "audio_base_64": "",
                "commit": True
            }
            await self.ws.send(json.dumps(message))
        except Exception as e:
            print(f"❌ Error committing audio to ElevenLabs: {e}")

    async def force_commit(self):
        """
        Force commit when local silence detection triggers.

        This is called by call_session when it detects silence locally,
        to speed up transcript delivery instead of waiting for ElevenLabs VAD.

        Returns True if commit was sent, False otherwise.
        """
        if not self.is_connected or not self.ws:
            logger.debug("Force commit skipped: not connected")
            return False

        # Only force commit if we have interim transcript (speech was detected by ElevenLabs)
        if not self.interim_transcript and not self.current_transcript:
            # No transcript yet - ElevenLabs hasn't detected speech, but we can still try
            # to trigger commit in case audio is buffered but not yet transcribed
            logger.debug("Force commit: no interim transcript yet, sending commit anyway")
            # Fall through to send commit - it won't hurt

        try:
            message = {
                "message_type": "input_audio_chunk",
                "audio_base_64": "",
                "commit": True
            }
            await self.ws.send(json.dumps(message))
            interim_preview = self.interim_transcript[:30] if self.interim_transcript else "(none)"
            print(f"⚡ Force commit sent to ElevenLabs (interim: '{interim_preview}...')")
            return True
        except Exception as e:
            print(f"❌ Error force-committing to ElevenLabs: {e}")
            return False

    async def _receive_loop(self):
        """Background task to receive transcription results"""
        try:
            async for message in self.ws:
                if isinstance(message, str):
                    data = json.loads(message)
                    await self._handle_message(data)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            if self.is_connected:
                print(f"❌ ElevenLabs receive error: {e}")
            self.is_connected = False

    async def _handle_message(self, data: dict):
        """Handle incoming transcription message"""
        msg_type = data.get("message_type", "")

        if msg_type == "session_started":
            # Session started confirmation
            session_id = data.get("session_id", "")
            print(f"🔗 ElevenLabs session: {session_id[:20]}...")

        elif msg_type == "partial_transcript":
            # Partial/interim result (user still speaking)
            transcript = data.get("text", "")
            if transcript:
                self.interim_transcript = transcript
                # Callback for real-time updates
                if self.on_transcript:
                    await self.on_transcript(transcript, False)

        elif msg_type == "committed_transcript":
            # Final committed result
            transcript = data.get("text", "")
            if transcript:
                self.current_transcript += " " + transcript if self.current_transcript else transcript
                self.interim_transcript = ""
                print(f"📝 Final: '{transcript}'")

                # Callback for real-time updates
                if self.on_transcript:
                    await self.on_transcript(transcript, True)

                # Signal that we have a final transcript
                if self.current_transcript.strip():
                    self.speech_final = True
                    self._transcript_ready.set()

        elif msg_type == "committed_transcript_with_timestamps":
            # Final result with timestamps
            transcript = data.get("text", "")
            if transcript:
                self.current_transcript += " " + transcript if self.current_transcript else transcript
                self.interim_transcript = ""
                print(f"📝 Final (with timestamps): '{transcript}'")

                if self.on_transcript:
                    await self.on_transcript(transcript, True)

                if self.current_transcript.strip():
                    self.speech_final = True
                    self._transcript_ready.set()

        elif msg_type in ("auth_error", "quota_exceeded", "rate_limited", "resource_exhausted"):
            # Error from ElevenLabs
            error_msg = data.get("error", msg_type)
            print(f"❌ ElevenLabs error: {error_msg}")

        elif msg_type == "error":
            # Generic error
            error_msg = data.get("error", data.get("message", "Unknown error"))
            print(f"❌ ElevenLabs error: {error_msg}")

    async def get_transcript(self, timeout: float = 5.0) -> str:
        """
        Get the final transcript (waits for speech to end)

        Args:
            timeout: Maximum seconds to wait for speech end

        Returns:
            Transcribed text
        """
        if not self.is_connected:
            return self.current_transcript.strip()

        try:
            # Wait for speech_final or timeout
            await asyncio.wait_for(
                self._transcript_ready.wait(),
                timeout=timeout
            )
        except asyncio.TimeoutError:
            print(f"⏱️ Transcript timeout after {timeout}s")
            # If we have interim transcript but no final, commit it
            if self.interim_transcript and not self.current_transcript:
                self.current_transcript = self.interim_transcript

        result = self.current_transcript.strip()

        # Reset for next utterance
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self._transcript_ready.clear()

        return result

    async def get_interim_transcript(self) -> str:
        """Get current interim transcript (what user is saying now)"""
        return self.interim_transcript or self.current_transcript.strip()

    async def stop_stream(self):
        """Stop the streaming session"""
        self.is_connected = False

        if self._receive_task:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
            self._receive_task = None

        if self.ws:
            try:
                await self.ws.close()
            except:
                pass
            self.ws = None

        print("🔌 ElevenLabs WebSocket disconnected")

    async def reset(self):
        """Reset transcript state for new utterance"""
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self._transcript_ready.clear()

    # Alias methods for compatibility with other STT providers
    async def feed_audio(self, audio_bytes: bytes):
        """Alias for send_audio - compatibility with Google STT interface"""
        await self.send_audio(audio_bytes)

    async def start(self):
        """Alias for start_stream - compatibility with Google STT interface"""
        await self.start_stream()

    async def stop(self):
        """Alias for stop_stream - compatibility with Google STT interface"""
        await self.stop_stream()


class ElevenLabsStreamingService:
    """
    Unified streaming STT service with automatic connection management

    This wraps ElevenLabsStreamingSTT to handle:
    - Automatic reconnection
    - Per-call session management
    - Fallback handling
    """

    def __init__(self):
        self.sessions: dict = {}  # call_sid -> ElevenLabsStreamingSTT

    async def get_session(self, call_sid: str, language: str = "en") -> ElevenLabsStreamingSTT:
        """Get or create streaming session for a call"""
        if call_sid not in self.sessions:
            session = ElevenLabsStreamingSTT()
            await session.start_stream(language=language)
            self.sessions[call_sid] = session

        return self.sessions[call_sid]

    async def send_audio(self, call_sid: str, audio_bytes: bytes, language: str = "en"):
        """Send audio to streaming session"""
        try:
            session = await self.get_session(call_sid, language)
            await session.send_audio(audio_bytes)
        except Exception as e:
            print(f"❌ Streaming send error: {e}")
            # Remove failed session
            if call_sid in self.sessions:
                await self.sessions[call_sid].stop_stream()
                del self.sessions[call_sid]

    async def get_transcript(self, call_sid: str, timeout: float = 5.0) -> str:
        """Get transcript from streaming session"""
        if call_sid not in self.sessions:
            return ""

        session = self.sessions[call_sid]
        return await session.get_transcript(timeout=timeout)

    async def close_session(self, call_sid: str):
        """Close streaming session for a call"""
        if call_sid in self.sessions:
            await self.sessions[call_sid].stop_stream()
            del self.sessions[call_sid]

    async def close_all(self):
        """Close all streaming sessions"""
        for call_sid in list(self.sessions.keys()):
            await self.close_session(call_sid)


# Global streaming service instance
_streaming_service: Optional[ElevenLabsStreamingService] = None


def get_elevenlabs_streaming_service() -> ElevenLabsStreamingService:
    """Get global streaming service instance"""
    global _streaming_service
    if _streaming_service is None:
        _streaming_service = ElevenLabsStreamingService()
    return _streaming_service


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    async def test():
        print("\n🧪 Testing ElevenLabs Streaming STT...")

        try:
            stt = ElevenLabsStreamingSTT()
            await stt.start_stream(language="en")

            # Send some silence
            import numpy as np
            silence = np.zeros(8000, dtype=np.int16).tobytes()

            for i in range(5):
                await stt.send_audio(silence)
                await asyncio.sleep(0.1)

            transcript = await stt.get_transcript(timeout=2.0)
            print(f"Result: '{transcript}'")

            await stt.stop_stream()
            print("✅ Test completed!")

        except Exception as e:
            print(f"❌ Test failed: {e}")
            import traceback
            traceback.print_exc()

    asyncio.run(test())
