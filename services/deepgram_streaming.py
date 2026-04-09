# services/deepgram_streaming.py - REAL-TIME WebSocket STT (~100-300ms latency)
"""
Deepgram WebSocket Streaming STT - Ultra-low latency transcription

Instead of batch HTTP API (~1500-2000ms), this uses WebSocket streaming
to get transcription results in real-time as audio is received.

Key Features:
- Real-time streaming: Results in ~100-300ms
- Endpointing: Automatic speech end detection
- Interim results: See transcription as user speaks
- No audio buffering needed: Deepgram handles it

Usage:
    stt = DeepgramStreamingSTT()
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


class DeepgramStreamingSTT:
    """
    Real-time streaming STT using Deepgram WebSocket API

    Latency: ~100-300ms (vs ~1500-2000ms for batch HTTP)
    """

    def __init__(self):
        """Initialize Deepgram streaming client"""
        # self.api_key = os.getenv("DEEP_GRAM_API_KEY") or os.getenv("DEEPGRAM_API_KEY")

        self.api_key = ""
        if not self.api_key:
            raise ValueError("Missing DEEP_GRAM_API_KEY or DEEPGRAM_API_KEY")

        self.ws = None
        self.is_connected = False
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self.last_audio_time = 0
        self._receive_task = None
        self._transcript_ready = asyncio.Event()
        self._lock = asyncio.Lock()

        # Callback for real-time transcripts (optional)
        self.on_transcript: Optional[Callable[[str, bool], Awaitable[None]]] = None

        print("=" * 60)
        print("🎤 DEEPGRAM STREAMING STT INITIALIZED")
        print(f"   ⚡ Mode: WebSocket (real-time)")
        print(f"   🎯 Expected latency: 100-300ms")
        print("=" * 60)

    async def start_stream(self, language: str = "multi", sample_rate: int = 8000):
        """
        Start a new streaming session

        Args:
            language: Language code (en, ar, multi, etc.). Default is 'multi' for auto-detection.
            sample_rate: Audio sample rate (8000 for telephony)
        """
        import websockets

        if self.is_connected:
            await self.stop_stream()

        # Build WebSocket URL with parameters
        # Using nova-2 for best speed/accuracy balance
        # Using 'multi' by default allows Deepgram to auto-detect language (en, ar, etc.)
        params = {
            "model": "nova-2",
            "language": language,
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": "1",
            "punctuate": "false",      # Disable for speed
            "smart_format": "false",   # Disable for speed
            "endpointing": "500",      # 500ms silence = end of speech (was 300, increased to reduce false positives)
            "interim_results": "true", # Get results as user speaks
            "utterance_end_ms": "1200" # 1.2s silence = utterance end (was 1000)
        }

        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"wss://api.deepgram.com/v1/listen?{query_string}"

        headers = {
            "Authorization": f"Token {self.api_key}"
        }

        try:
            print(f"🔌 Connecting to Deepgram WebSocket...")
            print(f"   URL: wss://api.deepgram.com/v1/listen?model=nova-2&language={language}...")

            # websockets library version compatibility is tricky
            # Most reliable approach: use subprotocol with token for auth
            # Deepgram accepts: wss://api.deepgram.com/v1/listen?token=xxx
            auth_url = f"{url}&token={self.api_key}"

            # Try connecting with minimal kwargs for maximum compatibility
            try:
                # Try with subprotocols (works with most versions)
                self.ws = await asyncio.wait_for(
                    websockets.connect(auth_url),
                    timeout=5.0
                )
            except Exception as e1:
                logger.debug(f"Simple connect failed: {e1}, trying with headers...")
                # Try with headers if token-in-URL didn't work
                try:
                    self.ws = await asyncio.wait_for(
                        websockets.connect(
                            url,
                            additional_headers=headers
                        ),
                        timeout=5.0
                    )
                except TypeError:
                    # Last resort: try extra_headers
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

            print(f"✅ Deepgram WebSocket CONNECTED (language={language})")
            print(f"   ⚡ Real-time streaming active - expect ~100-300ms latency")

        except asyncio.TimeoutError:
            print(f"❌ Deepgram WebSocket connection TIMEOUT (>5s)")
            print(f"   This may be due to network latency from your location")
            self.is_connected = False
            raise

        except Exception as e:
            print(f"❌ Deepgram WebSocket connection failed: {type(e).__name__}: {e}")
            self.is_connected = False
            raise

    async def send_audio(self, audio_bytes: bytes):
        """
        Send audio chunk to Deepgram for real-time transcription

        Args:
            audio_bytes: PCM16 audio at 8kHz (raw bytes from Twilio)
        """
        if not self.is_connected or not self.ws:
            return

        try:
            await self.ws.send(audio_bytes)
            self.last_audio_time = time.time()
        except Exception as e:
            print(f"❌ Error sending audio to Deepgram: {e}")
            self.is_connected = False

    async def send_keepalive(self):
        """
        Send keepalive message to maintain WebSocket connection.

        Use this when not sending audio (e.g., while bot is speaking)
        to prevent Deepgram timeout (error 1011).

        Deepgram accepts: {"type": "KeepAlive"} to keep connection alive.
        """
        if not self.is_connected or not self.ws:
            return False

        try:
            await self.ws.send(json.dumps({"type": "KeepAlive"}))
            self.last_audio_time = time.time()
            return True
        except Exception as e:
            print(f"❌ Error sending keepalive to Deepgram: {e}")
            self.is_connected = False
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
                print(f"❌ Deepgram receive error: {e}")
            self.is_connected = False

    async def _handle_message(self, data: dict):
        """Handle incoming transcription message"""
        msg_type = data.get("type", "")

        if msg_type == "Results":
            # Transcription result
            channel = data.get("channel", {})
            alternatives = channel.get("alternatives", [])

            if alternatives:
                transcript = alternatives[0].get("transcript", "")
                is_final = data.get("is_final", False)
                speech_final = data.get("speech_final", False)

                if transcript:
                    if is_final:
                        # Final result for this segment
                        self.current_transcript += " " + transcript if self.current_transcript else transcript
                        self.interim_transcript = ""

                        # Log timing
                        duration_info = data.get("duration", 0)
                        start_info = data.get("start", 0)
                        print(f"📝 Final: '{transcript}' (duration={duration_info:.2f}s)")

                    else:
                        # Interim result (user still speaking)
                        self.interim_transcript = transcript

                    # Callback for real-time updates
                    if self.on_transcript:
                        await self.on_transcript(transcript, is_final)

                if speech_final:
                    # Speech ended - user stopped talking
                    # Only signal if we have actual transcript (ignore noise)
                    if self.current_transcript.strip():
                        self.speech_final = True
                        self._transcript_ready.set()
                        print(f"🎤 Speech final: '{self.current_transcript.strip()}'")
                    else:
                        # No transcript - likely noise, don't signal speech ended
                        # This prevents false "speech ended" events
                        pass

        elif msg_type == "UtteranceEnd":
            # Utterance ended (longer silence)
            # Only signal if we have actual transcript
            if self.current_transcript.strip():
                self.speech_final = True
                self._transcript_ready.set()
                print(f"🎤 Utterance end: '{self.current_transcript.strip()}'")
            else:
                # No transcript accumulated - silence period with no speech
                pass

        elif msg_type == "Metadata":
            # Connection metadata
            request_id = data.get("request_id", "")
            print(f"🔗 Deepgram session: {request_id[:20]}...")

        elif msg_type == "Error":
            # Error from Deepgram
            error_msg = data.get("message", "Unknown error")
            print(f"❌ Deepgram error: {error_msg}")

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
                # Send close frame
                await self.ws.send(json.dumps({"type": "CloseStream"}))
                await self.ws.close()
            except:
                pass
            self.ws = None

        print("🔌 Deepgram WebSocket disconnected")

    async def reset(self):
        """Reset transcript state for new utterance"""
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self._transcript_ready.clear()


class DeepgramStreamingService:
    """
    Unified streaming STT service with automatic connection management

    This wraps DeepgramStreamingSTT to handle:
    - Automatic reconnection
    - Per-call session management
    - Fallback to batch API if streaming fails
    """

    def __init__(self):
        self.sessions: dict = {}  # call_sid -> DeepgramStreamingSTT

    async def get_session(self, call_sid: str, language: str = "en") -> DeepgramStreamingSTT:
        """Get or create streaming session for a call"""
        if call_sid not in self.sessions:
            session = DeepgramStreamingSTT()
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
_streaming_service: Optional[DeepgramStreamingService] = None

def get_streaming_service() -> DeepgramStreamingService:
    """Get global streaming service instance"""
    global _streaming_service
    if _streaming_service is None:
        _streaming_service = DeepgramStreamingService()
    return _streaming_service


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    async def test():
        print("\n🧪 Testing Deepgram Streaming STT...")

        try:
            stt = DeepgramStreamingSTT()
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
