# services/deepgram_streaming_v2.py - FIXED Real-time WebSocket STT
"""
Deepgram WebSocket Streaming STT - Fixed Version

Key fixes:
1. Proper real-time audio streaming (no buffering)
2. Correct transcript accumulation
3. Better connection handling
4. Proper async patterns

Usage:
    stt = DeepgramStreamingSTT()
    await stt.start_stream(language="en")
    
    # Stream audio as it arrives
    await stt.send_audio(chunk)
    
    # Get transcript when speech ends
    transcript = await stt.get_transcript()
"""

import os
import asyncio
import time
import json
import logging
from typing import Optional, Callable, Awaitable, List

logger = logging.getLogger(__name__)


class DeepgramStreamingSTT:
    """Real-time streaming STT using Deepgram WebSocket API"""

    def __init__(self):
        self.api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
        if not self.api_key:
            raise ValueError("Missing DEEPGRAM_API_KEY")

        self.ws = None
        self.is_connected = False
        
        # Transcript state
        self._final_transcripts: List[str] = []  # Accumulated final transcripts
        self._interim_transcript: str = ""        # Current interim result
        self._speech_final = False                # Speech ended flag
        
        # Timing
        self._audio_start_time: Optional[float] = None
        self._first_result_time: Optional[float] = None
        
        # Async coordination
        self._receive_task: Optional[asyncio.Task] = None
        self._transcript_ready = asyncio.Event()
        
        # Callback for real-time updates (optional)
        self.on_transcript: Optional[Callable[[str, bool], Awaitable[None]]] = None
        
        logger.info("DeepgramStreamingSTT initialized")

    async def start_stream(self, language: str = "en", sample_rate: int = 8000) -> bool:
        """Start WebSocket connection to Deepgram"""
        
        if self.is_connected:
            await self.stop_stream()
        
        try:
            import websockets
        except ImportError:
            logger.error("websockets not installed: pip install websockets")
            return False
        
        # Build URL with parameters
        params = {
            "model": "nova-2",
            "language": language,
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": "1",
            "punctuate": "false",
            "smart_format": "false",
            "endpointing": "300",       # 300ms silence = speech end
            "interim_results": "true",  # Get results while speaking
            "utterance_end_ms": "1000", # 1s silence = utterance end
            "vad_events": "true",       # Voice activity detection events
        }
        
        query = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"wss://api.deepgram.com/v1/listen?{query}"
        headers = {"Authorization": f"Token {self.api_key}"}
        
        logger.info(f"Connecting to Deepgram WebSocket (lang={language})...")
        
        try:
            # Try connection methods
            try:
                self.ws = await asyncio.wait_for(
                    websockets.connect(url, extra_headers=headers),
                    timeout=10.0
                )
            except TypeError:
                self.ws = await asyncio.wait_for(
                    websockets.connect(url, additional_headers=headers),
                    timeout=10.0
                )
            
            self.is_connected = True
            self._reset_state()
            
            # Start receiver task
            self._receive_task = asyncio.create_task(self._receive_loop())
            
            logger.info("Deepgram WebSocket connected!")
            return True
            
        except asyncio.TimeoutError:
            logger.error("Deepgram WebSocket connection timeout")
            return False
        except Exception as e:
            logger.error(f"Deepgram WebSocket error: {e}")
            return False

    def _reset_state(self):
        """Reset transcript state for new utterance"""
        self._final_transcripts = []
        self._interim_transcript = ""
        self._speech_final = False
        self._audio_start_time = None
        self._first_result_time = None
        self._transcript_ready.clear()

    async def send_audio(self, audio_bytes: bytes) -> bool:
        """Send audio chunk to Deepgram"""
        if not self.is_connected or not self.ws:
            return False
        
        # Track first audio send
        if self._audio_start_time is None:
            self._audio_start_time = time.time()
        
        try:
            await self.ws.send(audio_bytes)
            return True
        except Exception as e:
            logger.error(f"Error sending audio: {e}")
            self.is_connected = False
            return False

    async def _receive_loop(self):
        """Background task to receive and process messages"""
        try:
            async for message in self.ws:
                if isinstance(message, str):
                    await self._handle_message(json.loads(message))
        except asyncio.CancelledError:
            pass
        except Exception as e:
            if self.is_connected:
                logger.error(f"Receive error: {e}")
            self.is_connected = False

    async def _handle_message(self, data: dict):
        """Handle incoming Deepgram message"""
        msg_type = data.get("type", "")
        
        if msg_type == "Results":
            channel = data.get("channel", {})
            alternatives = channel.get("alternatives", [])
            
            if alternatives:
                transcript = alternatives[0].get("transcript", "").strip()
                confidence = alternatives[0].get("confidence", 0)
                is_final = data.get("is_final", False)
                speech_final = data.get("speech_final", False)
                
                # Track timing
                if transcript and self._first_result_time is None:
                    self._first_result_time = time.time()
                    if self._audio_start_time:
                        latency = (self._first_result_time - self._audio_start_time) * 1000
                        logger.info(f"First result latency: {latency:.0f}ms")
                
                if transcript:
                    if is_final:
                        # Final result - accumulate it
                        self._final_transcripts.append(transcript)
                        self._interim_transcript = ""
                        logger.debug(f"Final: '{transcript}' (conf={confidence:.2f})")
                    else:
                        # Interim result - store for display
                        self._interim_transcript = transcript
                        logger.debug(f"Interim: '{transcript}'")
                    
                    # Callback
                    if self.on_transcript:
                        try:
                            await self.on_transcript(transcript, is_final)
                        except Exception as e:
                            logger.error(f"Callback error: {e}")
                
                # Check if speech ended
                if speech_final:
                    self._speech_final = True
                    self._transcript_ready.set()
                    logger.debug("Speech final detected")
        
        elif msg_type == "UtteranceEnd":
            # Longer silence - utterance definitely ended
            self._speech_final = True
            self._transcript_ready.set()
            logger.debug("Utterance end detected")
        
        elif msg_type == "SpeechStarted":
            logger.debug("Speech started")
        
        elif msg_type == "Metadata":
            request_id = data.get("request_id", "")
            logger.debug(f"Session: {request_id[:16]}...")
        
        elif msg_type == "Error":
            error = data.get("message", "Unknown error")
            logger.error(f"Deepgram error: {error}")

    async def get_transcript(self, timeout: float = 5.0) -> str:
        """
        Get accumulated transcript.
        
        Waits for speech to end or timeout, then returns all final transcripts.
        """
        if not self.is_connected:
            return self._get_full_transcript()
        
        try:
            # Wait for speech_final event
            await asyncio.wait_for(
                self._transcript_ready.wait(),
                timeout=timeout
            )
        except asyncio.TimeoutError:
            logger.debug(f"Transcript timeout after {timeout}s")
        
        return self._get_full_transcript()

    def _get_full_transcript(self) -> str:
        """Combine all final transcripts"""
        result = " ".join(self._final_transcripts).strip()
        
        # Include interim if no finals yet
        if not result and self._interim_transcript:
            result = self._interim_transcript.strip()
        
        return result

    def get_interim_transcript(self) -> str:
        """Get current interim transcript (what's being said now)"""
        if self._interim_transcript:
            return self._interim_transcript
        return self._get_full_transcript()

    def get_latency_ms(self) -> Optional[float]:
        """Get time-to-first-result in milliseconds"""
        if self._first_result_time and self._audio_start_time:
            return (self._first_result_time - self._audio_start_time) * 1000
        return None

    async def finalize(self) -> str:
        """
        Signal end of audio and get final transcript.
        
        Call this when you know the user stopped speaking
        (e.g., after silence detection).
        """
        if self.ws and self.is_connected:
            try:
                # Tell Deepgram we're done sending audio
                await self.ws.send(json.dumps({"type": "Finalize"}))
                
                # Wait briefly for final results
                await asyncio.sleep(0.3)
            except:
                pass
        
        return self._get_full_transcript()

    async def stop_stream(self):
        """Close the WebSocket connection"""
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
                await self.ws.send(json.dumps({"type": "CloseStream"}))
                await self.ws.close()
            except:
                pass
            self.ws = None
        
        logger.info("Deepgram WebSocket closed")

    async def reset(self):
        """Reset for new utterance (keeps connection open)"""
        self._reset_state()

    async def send_keepalive(self) -> bool:
        """Send keepalive to prevent timeout during bot speech"""
        if not self.is_connected or not self.ws:
            return False
        try:
            await self.ws.send(json.dumps({"type": "KeepAlive"}))
            return True
        except:
            return False


# =============================================================================
# CONVENIENCE WRAPPER for voice_simulator.py
# =============================================================================

class StreamingSTTSession:
    """
    High-level wrapper for streaming STT in voice conversations.
    
    Handles:
    - Connection lifecycle
    - Automatic reconnection
    - Transcript accumulation
    - Latency tracking
    """
    
    def __init__(self, language: str = "en", sample_rate: int = 8000):
        self.language = language
        self.sample_rate = sample_rate
        self._stt: Optional[DeepgramStreamingSTT] = None
        self._connected = False
    
    async def ensure_connected(self) -> bool:
        """Ensure STT is connected, reconnecting if needed"""
        if self._stt and self._stt.is_connected:
            return True
        
        self._stt = DeepgramStreamingSTT()
        self._connected = await self._stt.start_stream(
            language=self.language,
            sample_rate=self.sample_rate
        )
        return self._connected
    
    async def process_audio(self, audio_bytes: bytes) -> None:
        """Send audio chunk for processing"""
        if await self.ensure_connected():
            await self._stt.send_audio(audio_bytes)
    
    async def get_transcript(self, timeout: float = 3.0) -> str:
        """Get transcript after speech ends"""
        if not self._stt:
            return ""
        
        # Signal end and get result
        transcript = await self._stt.finalize()
        
        # Reset for next utterance
        await self._stt.reset()
        
        return transcript
    
    async def close(self):
        """Close the session"""
        if self._stt:
            await self._stt.stop_stream()
            self._stt = None
        self._connected = False


# =============================================================================
# TEST
# =============================================================================

if __name__ == "__main__":
    async def test():
        import numpy as np
        
        print("\n" + "=" * 50)
        print("  STREAMING STT TEST")
        print("=" * 50)
        
        stt = DeepgramStreamingSTT()
        
        # Track results
        results = []
        
        async def on_result(text: str, is_final: bool):
            marker = "✓" if is_final else "..."
            print(f"  {marker} \"{text}\"")
            if is_final:
                results.append(text)
        
        stt.on_transcript = on_result
        
        if not await stt.start_stream(language="en", sample_rate=8000):
            print("Failed to connect!")
            return
        
        print("\n📊 Sending 3 seconds of audio...")
        
        # Send audio in real-time
        for i in range(30):
            # 100ms chunk at 8kHz
            samples = 800
            t = np.linspace(i * 0.1, (i + 1) * 0.1, samples, dtype=np.float32)
            audio = np.sin(2 * np.pi * 440 * t) * 0.3
            chunk = (audio * 32767).astype(np.int16).tobytes()
            
            await stt.send_audio(chunk)
            await asyncio.sleep(0.1)  # Real-time pacing
        
        # Finalize and get result
        print("\n⏳ Finalizing...")
        transcript = await stt.finalize()
        
        print(f"\n📝 Final: \"{transcript}\"")
        print(f"   Latency: {stt.get_latency_ms() or 'N/A'}ms")
        
        await stt.stop_stream()
        print("\n✅ Done!")
    
    asyncio.run(test())