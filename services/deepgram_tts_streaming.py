# services/deepgram_tts_streaming.py - Deepgram Aura TTS with HTTP Streaming
"""
Deepgram Aura TTS Service - Fast text-to-speech with HTTP streaming

Deepgram Aura TTS uses HTTP streaming (not WebSocket) for real-time audio delivery.
Audio chunks are streamed as they're generated via chunked transfer encoding.

Key Features:
- HTTP streaming: First audio chunk in ~150-300ms
- Chunked delivery: Audio arrives as it's generated
- Multiple voices: Aura voice collection (asteria, luna, stella, etc.)
- Telephony optimized: 8kHz mulaw for Twilio

Deepgram Aura Voices:
- aura-asteria-en (female, American) - DEFAULT
- aura-luna-en (female, American)  
- aura-stella-en (female, American)
- aura-athena-en (female, British)
- aura-hera-en (female, American)
- aura-orion-en (male, American)
- aura-arcas-en (male, American)
- aura-perseus-en (male, American)
- aura-angus-en (male, Irish)
- aura-orpheus-en (male, American)
- aura-helios-en (male, British)
- aura-zeus-en (male, American)

Usage:
    # Streaming (recommended for real-time):
    tts = DeepgramStreamingTTS()
    async for chunk in tts.synthesize_stream("Hello, how are you?"):
        play_audio(chunk)
    
    # One-shot (simpler but higher latency):
    audio_bytes = await tts.synthesize("Hello, how are you?")

Environment Variables:
    DEEPGRAM_API_KEY or DEEP_GRAM_API_KEY - API key
    DEEPGRAM_TTS_VOICE - Default voice (default: aura-asteria-en)
    DEEPGRAM_TTS_SAMPLE_RATE - Sample rate (default: 8000 for telephony)
    DEEPGRAM_TTS_ENCODING - Audio encoding (default: mulaw for Twilio)
"""

import os
import asyncio
import time
import json
import logging
from typing import Optional, AsyncGenerator, Generator

logger = logging.getLogger(__name__)

# Debug flag
DEBUG_TTS = os.getenv("DEBUG_TTS", "false").lower() == "true"

# Supported voices
AURA_VOICES = [
    "aura-asteria-en",   # Female, American (default)
    "aura-luna-en",      # Female, American
    "aura-stella-en",    # Female, American
    "aura-athena-en",    # Female, British
    "aura-hera-en",      # Female, American
    "aura-orion-en",     # Male, American
    "aura-arcas-en",     # Male, American
    "aura-perseus-en",   # Male, American
    "aura-angus-en",     # Male, Irish
    "aura-orpheus-en",   # Male, American
    "aura-helios-en",    # Male, British
    "aura-zeus-en",      # Male, American
]

# Supported encodings
ENCODINGS = ["linear16", "mulaw", "alaw", "mp3", "opus", "flac", "aac"]

# Supported sample rates
SAMPLE_RATES = [8000, 16000, 24000, 48000]


class DeepgramStreamingTTS:
    """
    Deepgram Aura TTS with HTTP streaming support
    
    Uses chunked HTTP streaming for lower latency than batch requests.
    """
    
    API_URL = "https://api.deepgram.com/v1/speak"
    
    def __init__(
        self,
        voice: str = None,
        sample_rate: int = None,
        encoding: str = None,
    ):
        """
        Initialize Deepgram TTS
        
        Args:
            voice: Aura voice ID (default: aura-asteria-en)
            sample_rate: Audio sample rate (default: 8000 for telephony)
            encoding: Audio encoding - linear16, mulaw, alaw, mp3 (default: mulaw)
        """
        # API key
        self.api_key = os.getenv("DEEPGRAM_API_KEY") or os.getenv("DEEP_GRAM_API_KEY")
        if not self.api_key:
            raise ValueError("Missing DEEPGRAM_API_KEY or DEEP_GRAM_API_KEY")
        
        # Voice configuration
        self.voice = voice or os.getenv("DEEPGRAM_TTS_VOICE", "aura-asteria-en")
        if self.voice not in AURA_VOICES:
            logger.warning(f"Unknown voice '{self.voice}', using aura-asteria-en")
            self.voice = "aura-asteria-en"
        
        # Audio configuration
        self.sample_rate = sample_rate or int(os.getenv("DEEPGRAM_TTS_SAMPLE_RATE", "8000"))
        if self.sample_rate not in SAMPLE_RATES:
            logger.warning(f"Unsupported sample rate {self.sample_rate}, using 8000")
            self.sample_rate = 8000
        
        self.encoding = encoding or os.getenv("DEEPGRAM_TTS_ENCODING", "mulaw")
        if self.encoding not in ENCODINGS:
            logger.warning(f"Unsupported encoding '{self.encoding}', using mulaw")
            self.encoding = "mulaw"
        
        # Statistics
        self.total_requests = 0
        self.total_chars = 0
        self.total_audio_bytes = 0
        
        logger.info(f"Deepgram TTS initialized:")
        logger.info(f"  Voice: {self.voice}")
        logger.info(f"  Sample rate: {self.sample_rate}Hz")
        logger.info(f"  Encoding: {self.encoding}")

    def _build_url(self, voice: str = None) -> str:
        """Build API URL with query parameters"""
        effective_voice = voice or self.voice
        params = {
            "model": effective_voice,
            "encoding": self.encoding,
            "sample_rate": str(self.sample_rate),
        }
        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.API_URL}?{query_string}"

    def _get_headers(self) -> dict:
        """Get request headers"""
        return {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "application/json",
        }

    async def synthesize_stream(
        self, 
        text: str,
        voice: str = None
    ) -> AsyncGenerator[bytes, None]:
        """
        Stream audio synthesis - yields audio chunks as they're generated
        
        Uses HTTP chunked transfer encoding for streaming response.
        First chunk typically arrives in ~150-300ms.
        
        Args:
            text: Text to synthesize
            voice: Override voice for this request (optional)
            
        Yields:
            Audio chunks (bytes) in configured encoding
        """
        if not text or not text.strip():
            return
        
        text = text.strip()
        
        start_time = time.time()
        first_chunk_time = None
        total_bytes = 0
        chunk_count = 0
        
        self.total_requests += 1
        self.total_chars += len(text)
        
        if DEBUG_TTS:
            logger.debug(f"TTS stream start: '{text[:50]}...' voice={voice or self.voice}")
        
        try:
            import httpx
            
            url = self._build_url(voice)
            headers = self._get_headers()
            body = {"text": text}
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                async with client.stream(
                    "POST",
                    url,
                    headers=headers,
                    json=body
                ) as response:
                    # Check for errors
                    if response.status_code != 200:
                        error_body = await response.aread()
                        logger.error(f"Deepgram TTS error {response.status_code}: {error_body.decode()}")
                        raise Exception(f"Deepgram TTS error: {response.status_code}")
                    
                    # Stream audio chunks
                    async for chunk in response.aiter_bytes(chunk_size=4096):
                        if chunk:
                            if first_chunk_time is None:
                                first_chunk_time = time.time()
                                ttfb = (first_chunk_time - start_time) * 1000
                                logger.info(f"TTS TTFB: {ttfb:.0f}ms")
                            
                            total_bytes += len(chunk)
                            chunk_count += 1
                            yield chunk
            
            # Log stats
            total_time = (time.time() - start_time) * 1000
            self.total_audio_bytes += total_bytes
            
            logger.info(
                f"TTS complete: {len(text)} chars -> {total_bytes} bytes "
                f"({chunk_count} chunks) in {total_time:.0f}ms"
            )
            
        except ImportError:
            logger.error("httpx library not installed! Run: pip install httpx")
            raise
        except Exception as e:
            logger.error(f"TTS stream error: {type(e).__name__}: {e}")
            raise

    async def synthesize(self, text: str, voice: str = None) -> bytes:
        """
        Synthesize text to audio (collects all chunks)
        
        For simpler use cases where you don't need streaming.
        
        Args:
            text: Text to synthesize
            voice: Override voice for this request (optional)
            
        Returns:
            Complete audio bytes
        """
        chunks = []
        async for chunk in self.synthesize_stream(text, voice):
            chunks.append(chunk)
        return b"".join(chunks)

    async def synthesize_batch(self, text: str, voice: str = None) -> bytes:
        """
        Synthesize using non-streaming HTTP request
        
        Simpler but slightly higher latency than streaming.
        
        Args:
            text: Text to synthesize
            voice: Override voice for this request (optional)
            
        Returns:
            Complete audio bytes
        """
        if not text or not text.strip():
            return b""
        
        text = text.strip()
        
        start_time = time.time()
        self.total_requests += 1
        self.total_chars += len(text)
        
        try:
            import httpx
            
            url = self._build_url(voice)
            headers = self._get_headers()
            body = {"text": text}
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, headers=headers, json=body)
                
                if response.status_code != 200:
                    logger.error(f"Deepgram TTS error {response.status_code}: {response.text}")
                    raise Exception(f"Deepgram TTS error: {response.status_code}")
                
                audio_bytes = response.content
            
            elapsed_ms = (time.time() - start_time) * 1000
            self.total_audio_bytes += len(audio_bytes)
            
            logger.info(
                f"TTS batch: {len(text)} chars -> {len(audio_bytes)} bytes "
                f"in {elapsed_ms:.0f}ms"
            )
            
            return audio_bytes
            
        except Exception as e:
            logger.error(f"TTS batch error: {type(e).__name__}: {e}")
            raise

    def synthesize_stream_sync(self, text: str, voice: str = None) -> Generator[bytes, None, None]:
        """
        Synchronous streaming synthesis (generator)
        
        For use in sync code (e.g., existing TTS service).
        Uses httpx sync client for true streaming.
        
        Args:
            text: Text to synthesize
            voice: Override voice for this request (optional)
            
        Yields:
            Audio chunks (bytes)
        """
        if not text or not text.strip():
            return
        
        text = text.strip()
        
        start_time = time.time()
        first_chunk_time = None
        total_bytes = 0
        chunk_count = 0
        
        self.total_requests += 1
        self.total_chars += len(text)
        
        try:
            import httpx
            
            url = self._build_url(voice)
            headers = self._get_headers()
            body = {"text": text}
            
            with httpx.Client(timeout=30.0) as client:
                with client.stream(
                    "POST",
                    url,
                    headers=headers,
                    json=body
                ) as response:
                    if response.status_code != 200:
                        error_body = response.read()
                        logger.error(f"Deepgram TTS error {response.status_code}: {error_body.decode()}")
                        raise Exception(f"Deepgram TTS error: {response.status_code}")
                    
                    for chunk in response.iter_bytes(chunk_size=4096):
                        if chunk:
                            if first_chunk_time is None:
                                first_chunk_time = time.time()
                                ttfb = (first_chunk_time - start_time) * 1000
                                logger.info(f"TTS TTFB (sync): {ttfb:.0f}ms")
                            
                            total_bytes += len(chunk)
                            chunk_count += 1
                            yield chunk
            
            total_time = (time.time() - start_time) * 1000
            self.total_audio_bytes += total_bytes
            
            logger.info(
                f"TTS sync complete: {len(text)} chars -> {total_bytes} bytes "
                f"({chunk_count} chunks) in {total_time:.0f}ms"
            )
            
        except Exception as e:
            logger.error(f"TTS sync stream error: {type(e).__name__}: {e}")
            raise

    def synthesize_sync(self, text: str, voice: str = None) -> bytes:
        """
        Synchronous batch synthesis
        
        Args:
            text: Text to synthesize
            voice: Override voice for this request (optional)
            
        Returns:
            Complete audio bytes
        """
        chunks = list(self.synthesize_stream_sync(text, voice))
        return b"".join(chunks)

    def get_format(self) -> str:
        """Get audio format string for Twilio/playback"""
        if self.encoding == "mulaw":
            return "ulaw"  # Twilio uses "ulaw" not "mulaw"
        return self.encoding

    def supports_streaming(self) -> bool:
        """Check if streaming is supported"""
        return True

    def get_stats(self) -> dict:
        """Get usage statistics"""
        return {
            "total_requests": self.total_requests,
            "total_chars": self.total_chars,
            "total_audio_bytes": self.total_audio_bytes,
            "voice": self.voice,
            "sample_rate": self.sample_rate,
            "encoding": self.encoding
        }


class DeepgramTTSService:
    """
    Unified TTS service wrapping streaming and batch APIs
    
    Provides both async and sync interfaces.
    """
    
    def __init__(
        self,
        voice: str = None,
        sample_rate: int = None,
        encoding: str = None,
    ):
        """
        Initialize unified TTS service
        
        Args:
            voice: Aura voice ID
            sample_rate: Audio sample rate
            encoding: Audio encoding
        """
        self.tts = DeepgramStreamingTTS(
            voice=voice,
            sample_rate=sample_rate,
            encoding=encoding
        )
    
    # Async interface
    async def synthesize(self, text: str, voice: str = None) -> bytes:
        """Async synthesis (collects all chunks)"""
        return await self.tts.synthesize(text, voice)
    
    async def synthesize_stream(self, text: str, voice: str = None) -> AsyncGenerator[bytes, None]:
        """Async streaming synthesis"""
        async for chunk in self.tts.synthesize_stream(text, voice):
            yield chunk
    
    # Sync interface
    def synthesize_sync(self, text: str, voice: str = None) -> bytes:
        """Sync synthesis"""
        return self.tts.synthesize_sync(text, voice)
    
    def synthesize_stream_sync(self, text: str, voice: str = None) -> Generator[bytes, None, None]:
        """Sync streaming synthesis"""
        yield from self.tts.synthesize_stream_sync(text, voice)
    
    def get_format(self) -> str:
        """Get audio format"""
        return self.tts.get_format()
    
    def supports_streaming(self) -> bool:
        """Check streaming support"""
        return True
    
    def get_stats(self) -> dict:
        """Get usage statistics"""
        return self.tts.get_stats()


# =============================================================================
# FACTORY FUNCTION
# =============================================================================

def create_deepgram_tts(
    voice: str = None,
    sample_rate: int = 8000,
    encoding: str = "mulaw"
) -> DeepgramTTSService:
    """
    Factory function to create Deepgram TTS service
    
    Args:
        voice: Aura voice ID (default: from env or aura-asteria-en)
        sample_rate: Audio sample rate (default: 8000 for telephony)
        encoding: Audio encoding (default: mulaw for Twilio)
        
    Returns:
        DeepgramTTSService instance
    """
    return DeepgramTTSService(
        voice=voice,
        sample_rate=sample_rate,
        encoding=encoding
    )


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    async def test():
        print("\n" + "=" * 60)
        print("🧪 TESTING DEEPGRAM TTS (HTTP Streaming)")
        print("=" * 60)
        
        try:
            # Initialize
            tts = DeepgramStreamingTTS()
            
            test_text = "Hello! This is a test of Deepgram's Aura text to speech."
            
            # Test 1: Async Streaming
            print(f"\n📝 Test 1: Async Streaming")
            print(f"   Text: '{test_text}'")
            
            start = time.time()
            chunks = []
            first_chunk_time = None
            
            async for chunk in tts.synthesize_stream(test_text):
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                    ttfb = (first_chunk_time - start) * 1000
                    print(f"   ⚡ First chunk in {ttfb:.0f}ms")
                chunks.append(chunk)
            
            total_time = (time.time() - start) * 1000
            total_bytes = sum(len(c) for c in chunks)
            print(f"   ✅ Complete: {len(chunks)} chunks, {total_bytes} bytes in {total_time:.0f}ms")
            
            # Test 2: Sync Streaming
            print(f"\n📝 Test 2: Sync Streaming")
            
            start = time.time()
            first_chunk_time = None
            chunks = []
            
            for chunk in tts.synthesize_stream_sync("Testing sync streaming."):
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                    ttfb = (first_chunk_time - start) * 1000
                    print(f"   ⚡ First chunk in {ttfb:.0f}ms")
                chunks.append(chunk)
            
            total_time = (time.time() - start) * 1000
            total_bytes = sum(len(c) for c in chunks)
            print(f"   ✅ Complete: {len(chunks)} chunks, {total_bytes} bytes in {total_time:.0f}ms")
            
            # Test 3: Different voice
            print(f"\n📝 Test 3: Different voice (aura-orion-en)")
            
            start = time.time()
            first_chunk_time = None
            async for chunk in tts.synthesize_stream("Testing male voice.", voice="aura-orion-en"):
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                    ttfb = (first_chunk_time - start) * 1000
                    print(f"   ⚡ First chunk in {ttfb:.0f}ms")
            print(f"   ✅ Complete")
            
            # Stats
            print(f"\n📊 Stats: {tts.get_stats()}")
            
            print("\n" + "=" * 60)
            print("✅ ALL TESTS PASSED")
            print("=" * 60)
            
        except Exception as e:
            print(f"\n❌ Test failed: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
    
    asyncio.run(test())