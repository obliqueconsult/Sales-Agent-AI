# services/tts_service.py - UPDATED with improved Deepgram streaming
"""
Unified TTS Service with multiple providers:
- ElevenLabs (high quality)
- Google Cloud TTS (reliable)  
- Deepgram Aura (fast)

UPDATED: Improved DeepgramTTSService with better streaming support
"""

import os
import time
import logging
from abc import ABC, abstractmethod

# Network error types for retry logic
try:
    import httpx
    NETWORK_ERRORS = (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError)
except ImportError:
    NETWORK_ERRORS = (Exception,)

logger = logging.getLogger(__name__)

# Retry configuration
TTS_MAX_RETRIES = 2
TTS_RETRY_BACKOFF_MS = [100, 200]  # Backoff delays in ms

# =============================================================================
# BASE CLASS
# =============================================================================

class BaseTTSService(ABC):
    @abstractmethod
    def synthesize(self, text: str) -> bytes:
        pass


# =============================================================================
# GOOGLE TTS
# =============================================================================

class GoogleTTSService(BaseTTSService):
    """
    Google Cloud TTS with streaming support.

    Uses streaming_synthesize() API for lower latency when available,
    falls back to batch synthesize() for compatibility.
    """

    def __init__(self, lang="en-US", voice="en-US-Chirp3-HD-Charon", sample_rate=8000):
        from google.cloud import texttospeech
        self.client = texttospeech.TextToSpeechClient()
        self.lang = lang
        self.voice = voice
        self.sample_rate = sample_rate
        self.provider = "google"

        # Google TTS streaming is complex and unreliable - use batch mode with chunked output
        self._streaming_supported = False

        print(f"[OK] Google TTS initialized: {voice} @ {sample_rate}Hz")
        print(f"     Mode: Batch with chunked output")

    def synthesize(self, text: str) -> bytes:
        """Batch synthesis - generates complete audio at once"""
        from google.cloud import texttospeech

        start_time = time.time()
        synthesis_input = texttospeech.SynthesisInput(text=text)
        voice = texttospeech.VoiceSelectionParams(language_code=self.lang, name=self.voice)
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=self.sample_rate
        )
        response = self.client.synthesize_speech(
            input=synthesis_input, voice=voice, audio_config=audio_config
        )
        audio_bytes = response.audio_content
        elapsed = (time.time() - start_time) * 1000
        print(f"[OK] Google TTS: {len(audio_bytes)} bytes in {elapsed:.0f}ms")
        return audio_bytes

    def synthesize_stream(self, text: str):
        """
        Streaming synthesis - yields audio chunks as they are generated.

        Note: Google TTS streaming_synthesize() API is complex and requires
        specific SDK versions. For reliability, we use batch synthesis with
        chunked output to simulate streaming behavior.
        """
        if not text or not text.strip():
            return

        # Google TTS streaming API is unreliable - use batch with chunked output
        # This still provides the full audio but in manageable chunks
        audio_bytes = self.synthesize(text)
        if audio_bytes:
            # Yield in chunks for better streaming behavior (4KB chunks)
            chunk_size = 4096
            for i in range(0, len(audio_bytes), chunk_size):
                yield audio_bytes[i:i + chunk_size]


# =============================================================================
# ELEVENLABS TTS
# =============================================================================

class ElevenLabsTTSService(BaseTTSService):
    def __init__(self, voice_id=None, api_key=None, model="eleven_multilingual_v2", expressive=True, streaming=True):
        try:
            from elevenlabs.client import ElevenLabs
            from elevenlabs import VoiceSettings
            self.VoiceSettings = VoiceSettings
        except ImportError:
            raise ImportError("ElevenLabs not installed. Install with: pip install elevenlabs")

        api_key = api_key or os.getenv("ELEVENLABS_API_KEY")
        self.client = ElevenLabs(api_key=api_key)

        self.voice_id = voice_id or os.getenv("ELEVENLABS_VOICE_ID") or "56bWURjYFHyYyVf490Dp"
        self.model = model or os.getenv("ELEVENLABS_MODEL") or "eleven_turbo_v2_5"
        self.streaming = streaming
        self.optimize_streaming_latency = 4 if streaming else 0

        if expressive:
            self.voice_settings = self.VoiceSettings(
                stability=0.35, similarity_boost=0.75, style=0.4, use_speaker_boost=True
            )
        else:
            self.voice_settings = self.VoiceSettings(
                stability=0.65, similarity_boost=0.75, style=0.1, use_speaker_boost=True
            )

        print(f"✅ ElevenLabs initialized: Voice {self.voice_id}, Model: {self.model}")

    def synthesize(self, text: str) -> bytes:
        start_time = time.time()
        print(f"🎤 ElevenLabs: Generating {len(text)} chars")

        audio_generator = self.client.text_to_speech.convert(
            voice_id=self.voice_id,
            text=text,
            model_id=self.model,
            output_format="ulaw_8000",
            voice_settings=self.voice_settings,
            optimize_streaming_latency=self.optimize_streaming_latency
        )

        audio_bytes = b"".join(audio_generator)
        elapsed = (time.time() - start_time) * 1000
        print(f"✅ ElevenLabs: {len(audio_bytes)} bytes in {elapsed:.0f}ms")
        return audio_bytes

    def synthesize_stream(self, text: str):
        start_time = time.time()
        first_chunk_time = None
        total_bytes = 0
        chunk_count = 0

        print(f"🎤 ElevenLabs STREAMING: {len(text)} chars")

        audio_generator = self.client.text_to_speech.convert(
            voice_id=self.voice_id,
            text=text,
            model_id=self.model,
            output_format="ulaw_8000",
            voice_settings=self.voice_settings,
            optimize_streaming_latency=4
        )

        for chunk in audio_generator:
            if chunk:
                chunk_count += 1
                total_bytes += len(chunk)
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                    ttfb = (first_chunk_time - start_time) * 1000
                    print(f"⚡ ElevenLabs TTFB: {ttfb:.0f}ms")
                yield chunk

        total_time = (time.time() - start_time) * 1000
        print(f"✅ ElevenLabs stream: {total_bytes} bytes, {chunk_count} chunks, {total_time:.0f}ms")

    async def synthesize_stream_async(self, text: str):
        import asyncio
        loop = asyncio.get_event_loop()
        chunks = await loop.run_in_executor(None, lambda: list(self.synthesize_stream(text)))
        for chunk in chunks:
            yield chunk


# =============================================================================
# DEEPGRAM TTS - IMPROVED WITH BETTER STREAMING
# =============================================================================

class DeepgramTTSService(BaseTTSService):
    """
    Deepgram Aura TTS - Fast, natural sounding voices
    
    IMPROVED: Uses httpx for better streaming support and JSON body format
    
    Voices (aura-*-en):
    - asteria (female, warm) - DEFAULT
    - luna (female, soft)
    - stella (female, confident)  
    - athena (female, British)
    - orion (male, clear)
    - arcas (male, conversational)
    - perseus (male, deep)
    - angus (male, Irish)
    - orpheus (male, rich)
    - helios (male, British)
    - zeus (male, authoritative)
    """
    
    API_URL = "https://api.deepgram.com/v1/speak"
    
    def __init__(self, voice=None, api_key=None, sample_rate=8000, encoding="mulaw"):
        self.api_key = (
            api_key or
            os.getenv("DEEPGRAM_API_KEY") or
            os.getenv("DEEP_GRAM_API_KEY")
        )
        
        if not self.api_key:
            raise ValueError("Missing DEEPGRAM_API_KEY or DEEP_GRAM_API_KEY")
        
        # Voice configuration
        self.voice = voice or os.getenv("DEEPGRAM_TTS_VOICE") or "aura-asteria-en"
        if not self.voice.startswith("aura-"):
            self.voice = f"aura-{self.voice}-en"
        
        self.sample_rate = sample_rate
        self.encoding = encoding
        
        # Stats
        self.total_requests = 0
        self.total_chars = 0
        self.total_audio_bytes = 0
        
        print(f"✅ Deepgram TTS initialized: {self.voice} @ {sample_rate}Hz ({encoding})")

    def _build_url(self, voice: str = None) -> str:
        """Build API URL with query parameters"""
        v = voice or self.voice
        return f"{self.API_URL}?model={v}&encoding={self.encoding}&sample_rate={self.sample_rate}"
    
    def _get_headers(self) -> dict:
        """Get request headers"""
        return {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "application/json",
        }

    def synthesize(self, text: str) -> bytes:
        """
        Generate audio from text using Deepgram Aura
        Returns: mulaw 8kHz audio (ready for Twilio)
        """
        if not text or not text.strip():
            return b""
        
        text = text.strip()
        start_time = time.time()
        self.total_requests += 1
        self.total_chars += len(text)
        
        print(f"🎤 Deepgram TTS: Generating {len(text)} chars with voice={self.voice}")
        
        try:
            import httpx
            
            url = self._build_url()
            headers = self._get_headers()
            body = {"text": text}
            
            with httpx.Client(timeout=30.0) as client:
                response = client.post(url, headers=headers, json=body)
                
                if response.status_code != 200:
                    # Try plain text fallback (older API compatibility)
                    print(f"⚠️ JSON request failed ({response.status_code}), trying plain text...")
                    headers["Content-Type"] = "text/plain"
                    response = client.post(url, headers=headers, content=text)
                    response.raise_for_status()
                
                audio_bytes = response.content
            
            elapsed = (time.time() - start_time) * 1000
            self.total_audio_bytes += len(audio_bytes)
            print(f"✅ Deepgram TTS: {len(audio_bytes)} bytes ({self.encoding} {self.sample_rate}Hz) in {elapsed:.0f}ms")
            
            return audio_bytes
            
        except Exception as e:
            print(f"❌ Deepgram TTS error: {e}")
            import traceback
            traceback.print_exc()
            raise

    def synthesize_stream(self, text: str):
        """
        STREAMING: Generate audio chunks as they become available
        
        Uses HTTP chunked transfer encoding for streaming response.
        Yields chunks immediately for lower time-to-first-byte.

        UPDATED: Includes retry logic for transient network errors.
        Retries up to 2 times with exponential backoff before raising.
        
        Yields: audio chunks (bytes) in mulaw 8kHz format
        """
        if not text or not text.strip():
            return
        
        text = text.strip()
        
        self.total_requests += 1
        self.total_chars += len(text)
        
        print(f"🎤 Deepgram TTS STREAMING: {len(text)} chars")
        
        last_error = None
        
        for attempt in range(TTS_MAX_RETRIES + 1):
            try:
                start_time = time.time()
                first_chunk_time = None
                total_bytes = 0
                chunk_count = 0
                
                url = self._build_url()
                headers = self._get_headers()
                body = {"text": text}
                
                with httpx.Client(timeout=30.0) as client:
                    with client.stream("POST", url, headers=headers, json=body) as response:
                        if response.status_code != 200:
                            # Fallback to plain text
                            print(f"⚠️ JSON streaming failed ({response.status_code}), trying plain text...")
                            headers["Content-Type"] = "text/plain"
                            with client.stream("POST", url, headers=headers, content=text) as response2:
                                response2.raise_for_status()
                                for chunk in response2.iter_bytes(chunk_size=4096):
                                    if chunk:
                                        if first_chunk_time is None:
                                            first_chunk_time = time.time()
                                            ttfb = (first_chunk_time - start_time) * 1000
                                            print(f"⚡ Deepgram TTS TTFB: {ttfb:.0f}ms")
                                        chunk_count += 1
                                        total_bytes += len(chunk)
                                        yield chunk
                            
                            total_time = (time.time() - start_time) * 1000
                            self.total_audio_bytes += total_bytes
                            print(f"✅ Deepgram TTS stream: {total_bytes} bytes, {chunk_count} chunks, {total_time:.0f}ms")
                            return
                        
                        # JSON request succeeded, stream response
                        for chunk in response.iter_bytes(chunk_size=4096):
                            if chunk:
                                if first_chunk_time is None:
                                    first_chunk_time = time.time()
                                    ttfb = (first_chunk_time - start_time) * 1000
                                    print(f"⚡ Deepgram TTS TTFB: {ttfb:.0f}ms")
                                
                                chunk_count += 1
                                total_bytes += len(chunk)
                                yield chunk
                
                total_time = (time.time() - start_time) * 1000
                self.total_audio_bytes += total_bytes
                print(f"✅ Deepgram TTS stream: {total_bytes} bytes, {chunk_count} chunks, {total_time:.0f}ms")
                return  # Success, exit retry loop
                
            except NETWORK_ERRORS as e:
                last_error = e
                if attempt < TTS_MAX_RETRIES:
                    backoff_ms = TTS_RETRY_BACKOFF_MS[attempt] if attempt < len(TTS_RETRY_BACKOFF_MS) else 200
                    print(f"⚠️ Deepgram TTS network error (attempt {attempt + 1}/{TTS_MAX_RETRIES + 1}): {e}")
                    print(f"🔄 Retrying in {backoff_ms}ms...")
                    time.sleep(backoff_ms / 1000.0)
                else:
                    print(f"❌ Deepgram TTS streaming failed after {TTS_MAX_RETRIES + 1} attempts: {e}")
                    import traceback
                    traceback.print_exc()
                    raise
                    
            except Exception as e:
                # Non-retryable error
                print(f"❌ Deepgram TTS streaming error: {e}")
                import traceback
                traceback.print_exc()
                raise

    async def synthesize_async(self, text: str) -> bytes:
        """Async synthesis"""
        if not text or not text.strip():
            return b""
        
        text = text.strip()
        start_time = time.time()
        self.total_requests += 1
        self.total_chars += len(text)
        
        try:
            import httpx
            
            url = self._build_url()
            headers = self._get_headers()
            body = {"text": text}
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, headers=headers, json=body)
                
                if response.status_code != 200:
                    headers["Content-Type"] = "text/plain"
                    response = await client.post(url, headers=headers, content=text)
                    response.raise_for_status()
                
                audio_bytes = response.content
            
            elapsed = (time.time() - start_time) * 1000
            self.total_audio_bytes += len(audio_bytes)
            print(f"✅ Deepgram TTS async: {len(audio_bytes)} bytes in {elapsed:.0f}ms")
            
            return audio_bytes
            
        except Exception as e:
            print(f"❌ Deepgram TTS async error: {e}")
            raise

    async def synthesize_stream_async(self, text: str):
        """
        ASYNC STREAMING: Generate audio chunks for async contexts

        UPDATED: Includes retry logic for transient network errors.
        
        Yields: audio chunks (bytes) in mulaw 8kHz format
        """
        if not text or not text.strip():
            return
        
        text = text.strip()
        
        self.total_requests += 1
        self.total_chars += len(text)
        
        import asyncio
        
        for attempt in range(TTS_MAX_RETRIES + 1):
            try:
                start_time = time.time()
                first_chunk_time = None
                total_bytes = 0
                chunk_count = 0
                
                url = self._build_url()
                headers = self._get_headers()
                body = {"text": text}
                
                async with httpx.AsyncClient(timeout=30.0) as client:
                    async with client.stream("POST", url, headers=headers, json=body) as response:
                        if response.status_code != 200:
                            # Fallback to plain text
                            headers["Content-Type"] = "text/plain"
                            async with client.stream("POST", url, headers=headers, content=text) as response2:
                                response2.raise_for_status()
                                async for chunk in response2.aiter_bytes(chunk_size=4096):
                                    if chunk:
                                        if first_chunk_time is None:
                                            first_chunk_time = time.time()
                                            ttfb = (first_chunk_time - start_time) * 1000
                                            print(f"⚡ Deepgram TTS async TTFB: {ttfb:.0f}ms")
                                        chunk_count += 1
                                        total_bytes += len(chunk)
                                        yield chunk
                            
                            total_time = (time.time() - start_time) * 1000
                            self.total_audio_bytes += total_bytes
                            print(f"✅ Deepgram TTS async stream: {total_bytes} bytes, {chunk_count} chunks, {total_time:.0f}ms")
                            return
                        
                        async for chunk in response.aiter_bytes(chunk_size=4096):
                            if chunk:
                                if first_chunk_time is None:
                                    first_chunk_time = time.time()
                                    ttfb = (first_chunk_time - start_time) * 1000
                                    print(f"⚡ Deepgram TTS async TTFB: {ttfb:.0f}ms")
                                
                                chunk_count += 1
                                total_bytes += len(chunk)
                                yield chunk
                
                total_time = (time.time() - start_time) * 1000
                self.total_audio_bytes += total_bytes
                print(f"✅ Deepgram TTS async stream: {total_bytes} bytes, {chunk_count} chunks, {total_time:.0f}ms")
                return  # Success
                
            except NETWORK_ERRORS as e:
                if attempt < TTS_MAX_RETRIES:
                    backoff_ms = TTS_RETRY_BACKOFF_MS[attempt] if attempt < len(TTS_RETRY_BACKOFF_MS) else 200
                    print(f"⚠️ Deepgram TTS async network error (attempt {attempt + 1}/{TTS_MAX_RETRIES + 1}): {e}")
                    print(f"🔄 Retrying in {backoff_ms}ms...")
                    await asyncio.sleep(backoff_ms / 1000.0)
                else:
                    print(f"❌ Deepgram TTS async streaming failed after {TTS_MAX_RETRIES + 1} attempts: {e}")
                    raise
                    
            except Exception as e:
                print(f"❌ Deepgram TTS async streaming error: {e}")
                raise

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


# =============================================================================
# UNIFIED TTS SERVICE
# =============================================================================

class TTSService:
    """Unified TTS service with automatic fallback"""

    def __init__(self, provider=None, **kwargs):
        # Respect the provider parameter - don't hardcode!
        self.provider = (provider or os.getenv("TTS_PROVIDER", "deepgram")).lower()

        print(f"🎯 TTS Provider selected: {self.provider.upper()}")

        if self.provider == "deepgram":
            try:
                voice = kwargs.get('voice') or os.getenv('DEEPGRAM_TTS_VOICE') or "aura-asteria-en"
                api_key = kwargs.get('api_key') or os.getenv('DEEPGRAM_API_KEY') or os.getenv('DEEP_GRAM_API_KEY')
                
                if not api_key:
                    print(f"❌ Deepgram API key missing! Falling back to Google.")
                    self._fallback_to_google(**kwargs)
                    return
                
                self.service = DeepgramTTSService(voice=voice, api_key=api_key)
                self.output_format = "ulaw"
                print(f"✅ TTS: Deepgram Aura ready (mulaw 8kHz)")
                
            except Exception as e:
                print(f"⚠️ Deepgram TTS failed: {e}")
                import traceback
                traceback.print_exc()
                self._fallback_to_google(**kwargs)

        elif self.provider == "elevenlabs":
            try:
                voice_id = kwargs.get('voice_id') or os.getenv('ELEVENLABS_VOICE_ID')
                api_key = kwargs.get('api_key') or os.getenv('ELEVENLABS_API_KEY')
                model = kwargs.get('model') or os.getenv('ELEVENLABS_MODEL') or "eleven_turbo_v2_5"
                
                if not api_key:
                    print(f"❌ ElevenLabs API key missing! Falling back to Google.")
                    self._fallback_to_google(**kwargs)
                    return
                
                expressive = kwargs.get('expressive', os.getenv('ELEVENLABS_EXPRESSIVE', 'true').lower() == 'true')
                
                self.service = ElevenLabsTTSService(
                    voice_id=voice_id, api_key=api_key, model=model, expressive=expressive
                )
                self.output_format = "ulaw"
                print(f"✅ TTS: ElevenLabs ready (ulaw 8kHz)")
                
            except Exception as e:
                print(f"⚠️ ElevenLabs failed: {e}")
                import traceback
                traceback.print_exc()
                self._fallback_to_google(**kwargs)
        else:
            self._fallback_to_google(**kwargs)
    
    def _fallback_to_google(self, **kwargs):
        """Initialize Google TTS as fallback or primary"""
        self.provider = "google"
        lang = kwargs.get('lang') or os.getenv('TTS_OUTPUT_LANGUAGE', 'en-US')
        voice = kwargs.get('voice') or os.getenv('TTS_OUTPUT_VOICE', 'en-US-Chirp3-HD-Charon')

        self.service = GoogleTTSService(lang=lang, voice=voice, sample_rate=8000)
        self.output_format = "pcm16"
        print(f"✅ TTS: Google Cloud ready (PCM16 8kHz)")
    
    def synthesize(self, text: str) -> bytes:
        """Generate speech audio from text with automatic fallback"""
        try:
            return self.service.synthesize(text)
        except Exception as e:
            if self.provider in ("elevenlabs", "deepgram"):
                print(f"⚠️ {self.provider} failed: {e}")
                print(f"🔄 Falling back to Google TTS...")
                try:
                    import audioop
                    google_service = GoogleTTSService(
                        lang=os.getenv("TTS_OUTPUT_LANGUAGE", "en-US"),
                        voice=os.getenv("TTS_OUTPUT_VOICE", "en-US-Standard-D"),
                        sample_rate=8000
                    )
                    pcm_audio = google_service.synthesize(text)
                    ulaw_audio = audioop.lin2ulaw(pcm_audio, 2)
                    print(f"✅ Google TTS fallback: {len(pcm_audio)} PCM → {len(ulaw_audio)} ulaw")
                    return ulaw_audio
                except Exception as google_error:
                    print(f"❌ Google TTS fallback failed: {google_error}")
                    raise
            raise

    def synthesize_stream(self, text: str):
        """
        STREAMING: Generate audio chunks as they become available

        Available for ElevenLabs, Deepgram, and Google providers.
        Falls back to batch synthesis on streaming failure.
        """
        if hasattr(self.service, 'synthesize_stream'):
            try:
                yield from self.service.synthesize_stream(text)
            except Exception as e:
                # Fallback to batch synthesis on streaming failure
                print(f"⚠️ {self.provider} streaming failed: {e}")
                print(f"🔄 Falling back to batch synthesis...")
                try:
                    audio = self.synthesize(text)
                    if audio:
                        yield audio
                except Exception as fallback_error:
                    print(f"❌ Batch fallback also failed: {fallback_error}")
                    raise
        else:
            yield self.synthesize(text)

    async def synthesize_stream_async(self, text: str):
        """ASYNC STREAMING: Generate audio chunks for async contexts"""
        if hasattr(self.service, 'synthesize_stream_async'):
            try:
                async for chunk in self.service.synthesize_stream_async(text):
                    yield chunk
            except Exception as e:
                print(f"⚠️ {self.provider} async streaming failed: {e}")
                print(f"🔄 Falling back to batch synthesis...")
                try:
                    audio = self.synthesize(text)
                    if audio:
                        yield audio
                except Exception as fallback_error:
                    print(f"❌ Batch fallback also failed: {fallback_error}")
                    raise
        elif hasattr(self.service, 'synthesize_stream'):
            # Wrap sync streaming in async
            import asyncio
            loop = asyncio.get_event_loop()
            chunks = await loop.run_in_executor(None, lambda: list(self.service.synthesize_stream(text)))
            for chunk in chunks:
                yield chunk
        else:
            yield self.synthesize(text)

    def supports_streaming(self) -> bool:
        """Check if current provider supports streaming"""
        # Google TTS streaming requires google-cloud-texttospeech >= 2.14.0
        if self.provider == "google" and hasattr(self.service, '_streaming_supported'):
            return self.service._streaming_supported
        return self.provider in ("elevenlabs", "deepgram", "google")

    def get_format(self) -> str:
        """Return audio format: 'ulaw' or 'pcm16'"""
        return self.output_format

    def get_provider(self) -> str:
        """Return current provider name"""
        return self.provider
    
    def shutdown(self):
        """Clean up resources"""
        pass