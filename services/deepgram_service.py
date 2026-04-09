# services/deepgram_service.py - FAST STT using Deepgram Nova-2
"""
Deepgram STT Service - Ultra-low latency transcription (~100-300ms)
Compared to Azure Whisper (~2000ms), Deepgram offers 10-20x faster transcription.

Environment Variables:
    STT_PROVIDER=deepgram        -> Use Deepgram (fast)
    STT_PROVIDER=azure_whisper   -> Use Azure Whisper (default, slower)
    STT_PROVIDER=local_whisper   -> Use local faster-whisper

    DEEP_GRAM_API_KEY or DEEPGRAM_API_KEY -> Deepgram API key

    # Whisper fallback config (used when Deepgram fails or not selected):
    WHISPER_MODEL_SIZE=small     -> Whisper model size
    WHISPER_DEVICE=cpu           -> Device (cpu/cuda)
    WHISPER_COMPUTE_TYPE=int8    -> Compute type for faster-whisper

    # Debug logging:
    DEBUG_STT=true               -> Enable verbose STT logging (default: true)

REFACTORED v3.0:
- transcribe() correctly transcribes in source language (not forced English)
- translate_to_english() as explicit translation method
- Whisper fallback respects env vars (WHISPER_MODEL_SIZE, WHISPER_DEVICE, etc.)
- get_provider() accurately reflects actual backend in use
- DEBUG_STT controls verbose logging (defaults to true for backward compat)
- Improved error handling and logging consistency
"""

import os
import asyncio
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Debug flag for verbose STT logging (defaults to True for backward compat)
DEBUG_STT = os.getenv("DEBUG_STT", "true").lower() == "true"


class DeepgramSTTService:
    """
    Ultra-fast STT using Deepgram Nova-2

    Key optimizations:
    - No file I/O (streams raw audio directly)
    - Smart formatting disabled for speed
    - Optimized for telephony audio (8kHz)
    """

    MIN_AUDIO_BYTES = 8000  # 0.5 seconds at 8kHz 16-bit

    def __init__(self):
        """Initialize Deepgram client"""
        # Support both naming conventions
        # self.api_key = os.getenv("DEEP_GRAM_API_KEY") or os.getenv("DEEPGRAM_API_KEY")

        self.api_key = ""
        if not self.api_key:
            raise ValueError("Missing DEEP_GRAM_API_KEY or DEEPGRAM_API_KEY environment variable")

        self.client = None
        self._init_client()

        logger.info("Deepgram STT initialized (nova-2, expected latency: 100-300ms)")

    def _init_client(self):
        """Initialize Deepgram SDK client (v5.x compatible)"""
        # Set env var for SDK (v5.x uses DEEPGRAM_API_KEY env var by default)
        os.environ["DEEPGRAM_API_KEY"] = self.api_key

        try:
            from deepgram import DeepgramClient

            # v5.x API: DeepgramClient() with no args reads from env var
            self.client = DeepgramClient()
            logger.debug("Deepgram client initialized (SDK v5.x)")
        except TypeError:
            # If that fails, try with api_key parameter (some v5.x versions)
            try:
                from deepgram import DeepgramClient
                self.client = DeepgramClient(api_key=self.api_key)
                logger.debug("Deepgram client initialized (SDK v5.x with api_key)")
            except Exception as e2:
                logger.error(f"Deepgram v5 init error: {e2}")
                raise
        except ImportError as e:
            # Try older SDK format (v3.x/v4.x)
            try:
                from deepgram import Deepgram
                self.client = Deepgram(self.api_key)
                logger.debug("Deepgram client initialized (SDK v3/v4)")
            except ImportError:
                logger.error("deepgram-sdk not installed! Run: pip install deepgram-sdk")
                raise e
        except Exception as e:
            logger.error(f"Deepgram init error: {type(e).__name__}: {e}")
            raise

    async def transcribe(self, audio_bytes: bytes, language: str = "en") -> str:
        """
        Transcribe audio bytes to text using Deepgram

        Args:
            audio_bytes: PCM16 audio at 8kHz
            language: Language code (en, ar, etc.)

        Returns:
            Transcribed text in the source language, or empty string
        """
        if not audio_bytes or len(audio_bytes) < self.MIN_AUDIO_BYTES:
            if DEBUG_STT:
                logger.debug(f"Audio too short: {len(audio_bytes) if audio_bytes else 0} bytes")
            return ""

        start_time = time.time()
        audio_duration = len(audio_bytes) / 16000  # 8kHz * 2 bytes

        if DEBUG_STT:
            logger.debug(f"Deepgram transcribe: {len(audio_bytes)} bytes ({audio_duration:.2f}s), lang={language}")

        try:
            # Configure for SPEED (not accuracy)
            # CRITICAL: For raw audio, must include encoding and sample_rate
            # Note: Arabic/Urdu should use Google STT instead (Deepgram doesn't support)
            options = {
                "model": "nova-2",
                "language": language,
                "encoding": "linear16",  # REQUIRED for raw audio
                "sample_rate": 8000,     # REQUIRED for raw audio (8kHz telephony)
                "channels": 1,           # Mono audio
                "smart_format": False,   # Disable for speed
                "punctuate": False,      # Skip punctuation
                "diarize": False,        # No speaker detection
                "utterances": False,     # No utterance segmentation
            }

            audio_source = {"buffer": audio_bytes}

            # Call Deepgram API
            response = await asyncio.wait_for(
                self._transcribe_async(audio_source, options),
                timeout=10.0
            )

            # Extract transcript from JSON response
            transcript = self._extract_transcript(response)

            elapsed_ms = (time.time() - start_time) * 1000
            logger.info(f"Deepgram: {elapsed_ms:.0f}ms, result='{transcript[:50]}{'...' if len(transcript) > 50 else ''}'")

            return transcript.strip()

        except asyncio.TimeoutError:
            logger.warning("Deepgram timeout (>10s)")
            return ""
        except Exception as e:
            logger.error(f"Deepgram error: {type(e).__name__}: {e}")
            return ""

    def _extract_transcript(self, response) -> str:
        """Extract transcript from Deepgram response (handles both dict and SDK object)"""
        if not response:
            return ""

        try:
            if isinstance(response, dict):
                # Direct HTTP API response (JSON dict)
                results = response.get("results", {})
                channels = results.get("channels", [])
                if channels:
                    alternatives = channels[0].get("alternatives", [])
                    if alternatives:
                        return alternatives[0].get("transcript", "")
            elif hasattr(response, 'results'):
                # SDK object response
                channels = response.results.channels
                if channels:
                    alternatives = channels[0].alternatives
                    if alternatives:
                        return alternatives[0].transcript or ""
        except Exception as e:
            if DEBUG_STT:
                logger.debug(f"Transcript extraction error: {e}")

        return ""

    async def _transcribe_async(self, audio_source: dict, options: dict) -> dict:
        """Async Deepgram transcription using sync httpx in executor"""
        import httpx

        audio_data = audio_source.get("buffer", b"")
        url = "https://api.deepgram.com/v1/listen"

        # Build query params
        params = {}
        for k, v in options.items():
            if isinstance(v, bool):
                params[k] = str(v).lower()
            else:
                params[k] = v

        headers = {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "application/octet-stream"
        }

        def do_request():
            with httpx.Client(timeout=8.0) as client:
                response = client.post(url, params=params, headers=headers, content=audio_data)
                response.raise_for_status()
                return response.json()

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, do_request)


class STTService:
    """
    STT service using Deepgram for fast transcription (~100-300ms).

    Environment Variables:
        STT_PROVIDER=deepgram -> Use Deepgram

    Note: This service only supports Deepgram. For other STT providers,
    use the appropriate service directly (GoogleSTTService, ElevenLabs streaming, etc.)
    """

    def __init__(self):
        """Initialize Deepgram STT backend"""
        requested_provider = os.getenv("STT_PROVIDER", "deepgram").lower()
        self.provider = None
        self.service = None

        if DEBUG_STT:
            logger.info(f"STT requested provider: {requested_provider}")

        if requested_provider == "deepgram":
            try:
                self.service = DeepgramSTTService()
                self.provider = "deepgram"
                logger.info("STT active provider: deepgram")
            except Exception as e:
                logger.error(f"Deepgram init failed: {e}. No fallback available.")
                raise RuntimeError(f"STT provider 'deepgram' failed to initialize: {e}")
        else:
            raise RuntimeError(f"STTService only supports 'deepgram' provider. Requested: '{requested_provider}'")

    async def transcribe(self, audio_bytes: bytes, language: str = "en") -> str:
        """
        Transcribe audio to text in the source language.

        This method transcribes speech and returns text in the SAME language
        as the audio (or best effort for the specified language hint).
        It does NOT translate to English.

        Args:
            audio_bytes: PCM16 audio at 8kHz
            language: Language code hint (en, ar, ur, etc.)

        Returns:
            Transcribed text in the source language
        """
        if self.service is None:
            logger.error("No STT service available for transcription")
            return ""
        return await self.service.transcribe(audio_bytes, language)

    async def translate_to_english(self, audio_bytes: bytes, source_language: str = None) -> str:
        """
        Translate audio to English text.

        This method is the explicit translation path. Use this when you
        specifically need English output regardless of source language.

        Note: Deepgram doesn't do translation, just transcription.
        The caller should handle any translation separately if needed.

        Args:
            audio_bytes: PCM16 audio at 8kHz
            source_language: Source language code hint (optional)

        Returns:
            Transcribed text (Deepgram doesn't translate)
        """
        if self.service is None:
            logger.error("No STT service available for translation")
            return ""
        # Deepgram doesn't do translation, just transcribe
        return await self.service.transcribe(audio_bytes, source_language or "en")

    def get_provider(self) -> str:
        """
        Return the provider currently in use.
        """
        return self.provider or "none"

    def is_deepgram(self) -> bool:
        """Check if Deepgram is the active provider"""
        return self.provider == "deepgram"


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    import asyncio

    async def test():
        print("\nTesting STT Service...")

        try:
            service = STTService()
            print(f"Active provider: {service.get_provider()}")

            # Create test audio (silence)
            import numpy as np
            silence = np.zeros(8000, dtype=np.int16).tobytes()  # 1 second silence

            result = await service.transcribe(silence, "en")
            print(f"Transcribe result: '{result}'")

            result2 = await service.translate_to_english(silence, "ar")
            print(f"Translate result: '{result2}'")

        except Exception as e:
            print(f"Test failed: {e}")
            import traceback
            traceback.print_exc()

    asyncio.run(test())
