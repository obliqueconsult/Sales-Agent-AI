# call_session.py - HALF-DUPLEX with Human-like Turn-Taking
"""
Call Session Manager for Twilio WebSocket media streams.

REFACTORED v3.0:
- Dynamic latency labels (uses actual STT/LLM provider names)
- Improved close/hangup safety (no double-close)
- Safe stage handling (enum/string)
- Better streaming provider fallback
"""
import base64
import json
import wave
import time
import os
import random
import numpy as np
import logging
import asyncio
from datetime import datetime
from typing import Optional
from fastapi import WebSocket
import asyncio

from utils.audio import mulaw_to_pcm16
from services.call_processor import CallProcessor
from services.groq_llm import GroqLLMService

# Import live transcription manager
try:
    from services.live_transcription import get_live_manager
    LIVE_TRANSCRIPTION_AVAILABLE = True
except ImportError:
    LIVE_TRANSCRIPTION_AVAILABLE = False
    print("[WARN] Live transcription not available")

# Import streaming STT providers
DEEPGRAM_STREAMING_AVAILABLE = False
GOOGLE_STREAMING_AVAILABLE = False
ELEVENLABS_STREAMING_AVAILABLE = False

# Try Deepgram streaming
try:
    from services.deepgram_streaming import DeepgramStreamingSTT
    DEEPGRAM_STREAMING_AVAILABLE = True
    print("[OK] Deepgram Streaming STT available")
except ImportError as e:
    print(f"[WARN] Deepgram Streaming not available: {e}")

# Try Google Cloud streaming
try:
    from services.google_stt_streaming import GoogleStreamingSTT, StreamingSTTSession
    GOOGLE_STREAMING_AVAILABLE = True
    print("[OK] Google Cloud Streaming STT available")
except ImportError as e:
    print(f"[WARN] Google Cloud Streaming not available: {e}")

# Try ElevenLabs streaming
try:
    from services.elevenlabs_streaming import ElevenLabsStreamingSTT
    ELEVENLABS_STREAMING_AVAILABLE = True
    print("[OK] ElevenLabs Streaming STT available")
except ImportError as e:
    print(f"[WARN] ElevenLabs Streaming not available: {e}")

# Summary
print("=" * 60)
print("STREAMING STT STATUS:")
print(f"   Deepgram WebSocket:   {'[OK]' if DEEPGRAM_STREAMING_AVAILABLE else '[X]'}")
print(f"   Google Cloud gRPC:    {'[OK]' if GOOGLE_STREAMING_AVAILABLE else '[X]'}")
print(f"   ElevenLabs WebSocket: {'[OK]' if ELEVENLABS_STREAMING_AVAILABLE else '[X]'}")
print(f"   STT_PROVIDER env:   {os.getenv('STT_PROVIDER', 'NOT SET')}")
print("=" * 60)

logger = logging.getLogger(__name__)


class CallSession:
    """
    Twilio Call Session with Half-Duplex Mode
    
    Key Features:
    1. HALF-DUPLEX: Bot doesn't listen while speaking (prevents echo)
    2. SMART SILENCE DETECTION: Waits for natural pause before responding
    3. HUMAN-LIKE TIMING: Natural delays between turns
    """
    
    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, processor: CallProcessor):
        self.ws = ws
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.processor = processor
        self.audio_format = processor.audio_format
        self.buffer = bytearray()
        self.llm = GroqLLMService()
        
        # Audio settings - LOWERED for quiet speakers
        self.min_rms_threshold = 300  # Was 600, lowered for quiet customers
        self.buffer_size_seconds = 1.0

        # Adaptive threshold tracking
        self.noise_floor_samples = []
        self.noise_floor = 200  # Default noise floor estimate
        
        # Turn-taking - HALF DUPLEX with BARGE-IN support
        self.bot_speaking = False
        self.processing = False
        self.interrupted = False  # Flag for barge-in interruption

        # Barge-in settings - allow customer to interrupt bot
        self.barge_in_enabled = True
        # More sensitive barge-in detection for better interruption handling
        # Lower threshold = easier to interrupt, Higher = harder
        # FIXED: Lowered from 500 to 350 - customer speech RMS is often 300-600
        self.barge_in_threshold = int(os.getenv("BARGE_IN_THRESHOLD", "800"))  # Default 800 (was 350 - too sensitive to noise)
        self.barge_in_chunks_required = int(os.getenv("BARGE_IN_CHUNKS", "3"))  # 3 chunks = ~96ms (was 2 - noise spikes triggered it)
        self.barge_in_counter = 0
        # Enable barge-in debug by default for troubleshooting
        self.barge_in_debug = os.getenv("BARGE_IN_DEBUG", "true").lower() == "true"

        # Interruption state tracking for natural conversation flow
        self._interruption_audio_buffer = bytearray()  # Buffer for audio that triggered interruption
        self._interruption_timestamp = None  # When interruption was detected
        self._tts_cancelled = False  # Flag to signal TTS generator to stop

        # Track what bot was saying when interrupted (for context-aware response)
        self._interrupted_text_spoken = ""       # Text that was already spoken before interruption
        self._interrupted_text_remaining = ""    # Text that was not yet spoken
        self._interruption_context = None        # Dict passed to agent for context-aware response
        self._barge_in_monitoring_logged = False # Track if we've logged monitoring started for this speaking period

        # Post-barge-in timeout: If customer doesn't speak after interrupting, prompt them
        self._post_barge_in_timeout = float(os.getenv("POST_BARGE_IN_TIMEOUT", "3.0"))  # 3 seconds default
        self._post_barge_in_prompted = False     # Track if we've already prompted after this barge-in

        print(f"[{call_sid}] Barge-in: enabled={self.barge_in_enabled}, base_threshold={self.barge_in_threshold} (adaptive), chunks={self.barge_in_chunks_required}")

        # Silence detection
        # ElevenLabs VAD uses 400ms silence threshold - local backup should be slightly HIGHER
        # to let VAD fire first (prevents race condition causing timeouts)
        self.speech_detected = False
        self.silence_chunks = 0
        self.required_silence_chunks = 20       # ~640ms silence (backup for VAD which uses 400ms)
        self.max_silence_before_timeout = 250   # ~5 seconds max
        
        self.consecutive_timeouts = 0
        self.max_consecutive_timeouts = 3
        self.ws_connected = True
        
        # Session state
        self._closed = False
        self.is_active = True

        # ============================================================
        # LATENCY TRACKING - Cumulative stats
        # ============================================================
        self.latency_stats = {
            "stt": [],     # STT latencies in ms
            "llm": [],     # LLM latencies in ms
            "tts": [],     # TTS latencies in ms
            "total": [],   # Total latencies in ms
            "turns": 0     # Number of conversation turns
        }

        # ============================================================
        # PROVIDER LABELS - For dynamic latency summary
        # ============================================================
        self.stt_label = self._get_stt_label()
        self.llm_label = self._get_llm_label()
        self.tts_label = self._get_tts_label()

        # ============================================================
        # STREAMING STT MODE - Real-time transcription (~100-300ms)
        # Supports both Deepgram (WebSocket) and Google Cloud (gRPC)
        # ============================================================
        stt_provider = os.getenv("STT_PROVIDER", "").lower()
        dg_streaming = os.getenv("DEEPGRAM_STREAMING", "true").lower()

        # Keepalive tracking for STT (prevents timeout during bot speaking)
        self._last_keepalive_time = 0
        self._keepalive_interval = 3.0  # Send keepalive every 3 seconds (was 5, reduced for reliability)
        self._stt_keepalive_task = None  # Background task for keepalive during bot speaking

        # Determine which streaming provider to use
        # Priority: elevenlabs > google_streaming > deepgram
        self.streaming_provider = None  # "deepgram", "google", or "elevenlabs"

        if stt_provider == "elevenlabs" and ELEVENLABS_STREAMING_AVAILABLE:
            self.streaming_provider = "elevenlabs"
        elif stt_provider == "google_streaming" and GOOGLE_STREAMING_AVAILABLE:
            self.streaming_provider = "google"
        elif stt_provider == "deepgram" and dg_streaming == "true" and DEEPGRAM_STREAMING_AVAILABLE:
            self.streaming_provider = "deepgram"
        # Auto-fallback: if no explicit provider set, prefer Google if available
        elif not stt_provider and GOOGLE_STREAMING_AVAILABLE:
            self.streaming_provider = "google"
        elif not stt_provider and DEEPGRAM_STREAMING_AVAILABLE:
            self.streaming_provider = "deepgram"
        elif not stt_provider and ELEVENLABS_STREAMING_AVAILABLE:
            self.streaming_provider = "elevenlabs"

        self.use_streaming_stt = self.streaming_provider is not None
        self.streaming_stt = None  # DeepgramStreamingSTT or StreamingSTTSession
        self.streaming_speech_start_time = None
        self._speech_end_time = None  # Track when speech ends for accurate latency measurement
        self.stt_language = self.processor.get_language_code() if hasattr(self.processor, 'get_language_code') else "en"  # Track STT language for switching

        # Verbose diagnostic logging
        print(f"[{call_sid}] STREAMING STT CHECK:")
        print(f"    ├─ STT_PROVIDER: '{stt_provider}'")
        print(f"    ├─ DEEPGRAM available: {DEEPGRAM_STREAMING_AVAILABLE}, enabled: {dg_streaming}")
        print(f"    ├─ GOOGLE available: {GOOGLE_STREAMING_AVAILABLE}")
        print(f"    ├─ ELEVENLABS available: {ELEVENLABS_STREAMING_AVAILABLE}")
        print(f"    ├─ Selected provider: {self.streaming_provider or 'NONE (batch mode)'}")
        print(f"    └─ use_streaming_stt: {self.use_streaming_stt}")

        if self.use_streaming_stt:
            if self.streaming_provider == "deepgram":
                print(f"[{call_sid}] STREAMING STT: Deepgram WebSocket (~100-300ms)")
            elif self.streaming_provider == "elevenlabs":
                print(f"[{call_sid}] STREAMING STT: ElevenLabs WebSocket (~100-300ms)")
            else:
                print(f"[{call_sid}] STREAMING STT: Google Cloud gRPC (~100-300ms)")
        else:
            print(f"[{call_sid}] BATCH STT MODE - HTTP API (higher latency)")

        # Recording - with safe initialization
        self.customer_wav = None
        self.bot_wav = None
        self._setup_recording()

        # Audio buffer for packets arriving during STT initialization
        self._stt_init_buffer = []
        self._stt_initializing = False

        print(f"[{call_sid}] Session initialized (Half-Duplex Mode)")
        print(f"[{call_sid}] Adaptive STT: 256ms local silence trigger (min 150ms speech) OR ElevenLabs VAD fallback")

        # Register with live transcription manager
        if LIVE_TRANSCRIPTION_AVAILABLE:
            try:
                live_mgr = get_live_manager()
                # Get customer info from processor if available
                customer_name = None
                customer_phone = None
                script_id = None
                if hasattr(processor, 'agent_config') and processor.agent_config:
                    customer_name = processor.agent_config.get('customer_name')
                    customer_phone = processor.agent_config.get('customer_phone')
                if hasattr(processor, '_get_script_id'):
                    script_id = processor._get_script_id()
                live_mgr.start_call(call_sid, customer_name, customer_phone, script_id)
                print(f"[{call_sid}] Live transcription enabled")
            except Exception as e:
                print(f"[{call_sid}] [WARN] Failed to enable live transcription: {e}")

    def _get_stt_label(self) -> str:
        """Get dynamic STT provider label for latency summary"""
        # Check processor's STT provider
        if hasattr(self.processor, 'stt_provider'):
            provider = self.processor.stt_provider.lower()
            if provider == "deepgram":
                return "Deepgram"
            elif provider == "google_streaming":
                return "Google"
            elif provider == "elevenlabs":
                return "ElevenLabs"
            elif provider == "whisper":
                return "Whisper"
            return provider.title()
        # Fallback to env var
        env_provider = os.getenv("STT_PROVIDER", "whisper").lower()
        if env_provider == "elevenlabs":
            return "ElevenLabs"
        return env_provider.replace("_", " ").title()

    def _get_llm_label(self) -> str:
        """Get dynamic LLM provider label for latency summary"""
        # Check if Groq is being used
        llm_provider = os.getenv("LLM_PROVIDER", "").lower()
        if llm_provider == "groq":
            return "Groq"
        # Check Azure vs OpenAI
        if os.getenv("AZURE_OPENAI_ENDPOINT"):
            return "Azure"
        if os.getenv("OPENAI_API_KEY"):
            return "GPT"
        # Default
        return "LLM"

    def _get_tts_label(self) -> str:
        """Get dynamic TTS provider label for latency summary"""
        # Check processor's TTS provider
        if hasattr(self.processor, 'tts') and hasattr(self.processor.tts, 'provider'):
            provider = self.processor.tts.provider.lower()
            if provider == "elevenlabs":
                return "ElevenLabs"
            elif provider == "google":
                return "Google"
            elif provider == "deepgram":
                return "Deepgram"
            return provider.title()
        # Fallback to env var
        env_provider = os.getenv("TTS_PROVIDER", "deepgram").lower()
        if env_provider == "elevenlabs":
            return "ElevenLabs"
        elif env_provider == "deepgram":
            return "Deepgram"
        return env_provider.title()

    def _setup_recording(self):
        """Setup WAV files for recording with error handling"""
        try:
            ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
            
            self.customer_wav = wave.open(f"rec_{self.call_sid}_{ts}_customer.wav", "wb")
            self.customer_wav.setnchannels(1)
            self.customer_wav.setsampwidth(2)
            self.customer_wav.setframerate(8000)
            
            self.bot_wav = wave.open(f"rec_{self.call_sid}_{ts}_bot.wav", "wb")
            self.bot_wav.setnchannels(1)
            self.bot_wav.setsampwidth(2)
            self.bot_wav.setframerate(8000)
        except Exception as e:
            logger.warning(f"[{self.call_sid}] Could not setup recording: {e}")
            self.customer_wav = None
            self.bot_wav = None

    def _write_customer_audio(self, pcm16: bytes):
        """Safely write customer audio to WAV"""
        if self.customer_wav and not self._closed:
            try:
                self.customer_wav.writeframes(pcm16)
            except Exception as e:
                logger.debug(f"Could not write customer audio: {e}")

    def _write_bot_audio(self, audio_bytes: bytes):
        """Safely write bot audio to WAV"""
        if self.bot_wav and not self._closed:
            try:
                self.bot_wav.writeframes(audio_bytes)
            except Exception as e:
                logger.debug(f"Could not write bot audio: {e}")

    def is_speaking(self):
        """Check if bot is currently speaking"""
        return self.bot_speaking

    def _clear_buffer(self):
        """Clear audio buffer and reset speech detection"""
        self.buffer.clear()
        self.speech_detected = False
        self.silence_chunks = 0
        # Also clear STT init buffer if any
        if hasattr(self, '_stt_init_buffer'):
            self._stt_init_buffer.clear()

    def _update_noise_floor(self, rms: float):
        """Track ambient noise level for adaptive thresholding"""
        # Only track when not speaking (likely ambient noise)
        if not self.speech_detected and rms < 500:
            self.noise_floor_samples.append(rms)
            # Keep last 100 samples (~3 seconds of audio)
            if len(self.noise_floor_samples) > 100:
                self.noise_floor_samples.pop(0)
            # Update noise floor estimate (use 75th percentile)
            if len(self.noise_floor_samples) >= 10:
                sorted_samples = sorted(self.noise_floor_samples)
                self.noise_floor = sorted_samples[int(len(sorted_samples) * 0.75)]

    def _get_adaptive_threshold(self) -> float:
        """Calculate speech threshold based on ambient noise"""
        # Threshold = 2x noise floor, with min 300 and max 600
        # Min 300 (was 200) to avoid false triggers on background noise
        adaptive = self.noise_floor * 2.0
        return max(300, min(adaptive, 600))

    def _get_adaptive_barge_in_threshold(self) -> float:
        """Calculate barge-in threshold based on ambient noise - higher than speech threshold"""
        # Barge-in needs to be much more confident than speech detection
        # Use 4x noise floor with minimum 800 (to avoid noise triggering interrupts)
        # This ensures only clear, loud speech triggers barge-in
        adaptive = self.noise_floor * 4.0
        base_threshold = self.barge_in_threshold  # Default 800
        return max(base_threshold, min(adaptive, 2000))

    async def _init_streaming_stt(self):
        """Initialize streaming STT connection with timeout and fallback"""
        if not self.use_streaming_stt or self.streaming_stt:
            return

        language = self.processor.get_language_code() if hasattr(self.processor, 'get_language_code') else "en"

        # Languages that Deepgram Nova doesn't support - use Google or ElevenLabs instead
        # Arabic, Urdu, Persian, Hebrew (RTL languages not supported by Deepgram Nova)
        google_only_languages = {"ar", "ur", "fa", "he"}

        # For Arabic/Urdu: Use Google STT directly (Deepgram Nova doesn't support these)
        # ElevenLabs supports Arabic, so it can also be used
        if language in google_only_languages:
            if self.streaming_provider == "elevenlabs" and ELEVENLABS_STREAMING_AVAILABLE:
                print(f"[{self.call_sid}] Using ElevenLabs STT for '{language}'")
                if await self._init_elevenlabs_streaming(language):
                    return
            if GOOGLE_STREAMING_AVAILABLE:
                print(f"[{self.call_sid}] Using Google STT for '{language}' (Deepgram doesn't support this language)")
                self.streaming_provider = "google"
                if await self._init_google_streaming(language):
                    return
            # Google failed - fall back to batch
            print(f"[{self.call_sid}] Google STT failed for {language}")

        # Try ElevenLabs if selected
        elif self.streaming_provider == "elevenlabs":
            if await self._init_elevenlabs_streaming(language):
                return

            # ElevenLabs failed - try Google as fallback
            if GOOGLE_STREAMING_AVAILABLE:
                print(f"[{self.call_sid}] Trying Google Cloud streaming as fallback...")
                self.streaming_provider = "google"
                if await self._init_google_streaming(language):
                    return

        # For English and other languages: Use Deepgram (faster)
        elif self.streaming_provider == "deepgram":
            if await self._init_deepgram_streaming(language):
                return

            # Deepgram failed - try Google as fallback
            if GOOGLE_STREAMING_AVAILABLE:
                print(f"[{self.call_sid}] Trying Google Cloud streaming as fallback...")
                self.streaming_provider = "google"
                if await self._init_google_streaming(language):
                    return

        # Try Google Cloud if selected
        elif self.streaming_provider == "google":
            if await self._init_google_streaming(language):
                return

        # All streaming failed - fall back to batch
        print(f"[{self.call_sid}] All streaming failed - using batch HTTP API")
        self.use_streaming_stt = False
        self.streaming_provider = None
        self.streaming_stt = None

    async def _init_deepgram_streaming(self, language: str) -> bool:
        """Initialize Deepgram WebSocket streaming. Returns True on success."""
        print(f"[{self.call_sid}] Initializing Deepgram WebSocket streaming...")

        try:
            self.streaming_stt = DeepgramStreamingSTT()

            # Set callback for real-time transcripts
            async def on_transcript(text: str, is_final: bool):
                if is_final and text.strip():
                    print(f"[{self.call_sid}] DEEPGRAM: '{text}' (final)")

            self.streaming_stt.on_transcript = on_transcript

            # Start the stream with timeout
            try:
                await asyncio.wait_for(
                    self.streaming_stt.start_stream(language=language),
                    timeout=5.0  # 5 second timeout for WebSocket connection
                )
                print(f"[{self.call_sid}] Deepgram streaming CONNECTED (language={language})")
                return True

            except asyncio.TimeoutError:
                print(f"[{self.call_sid}] [WARN] Deepgram connection timeout (>5s)")
                self.streaming_stt = None
                return False

        except Exception as e:
            print(f"[{self.call_sid}] [ERROR] Deepgram init failed: {type(e).__name__}: {e}")
            self.streaming_stt = None
            return False

    async def _init_google_streaming(self, language: str) -> bool:
        """Initialize Google Cloud STT (TRUE STREAMING). Returns True on success."""
        print(f"[{self.call_sid}] Initializing Google Cloud STT (TRUE STREAMING)...")

        try:
            # Google STT now uses TRUE STREAMING via streaming_recognize()
            self.streaming_stt = StreamingSTTSession(language=language)
            await self.streaming_stt.start()
            print(f"[{self.call_sid}] Google Cloud STT READY (language={language})")
            print(f"[{self.call_sid}]    Uses streaming_recognize() API (~100-300ms latency)")
            return True

        except Exception as e:
            print(f"[{self.call_sid}] [ERROR] Google STT init failed: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            self.streaming_stt = None
            return False

    async def _init_elevenlabs_streaming(self, language: str) -> bool:
        """Initialize ElevenLabs WebSocket streaming. Returns True on success."""
        print(f"[{self.call_sid}] Initializing ElevenLabs WebSocket streaming...")

        try:
            self.streaming_stt = ElevenLabsStreamingSTT()

            # Set callback for real-time transcripts - use the ACTUAL processing callback
            # IMPORTANT: This callback must be the real _on_elevenlabs_transcript method
            # that actually processes transcripts, not just a print statement!
            self.streaming_stt.on_transcript = self._on_elevenlabs_transcript

            # Reset the callback flag so handle_media knows the callback is already set
            self._elevenlabs_callback_set = True

            # Start the stream with timeout
            try:
                await asyncio.wait_for(
                    self.streaming_stt.start_stream(language=language),
                    timeout=5.0  # 5 second timeout for WebSocket connection
                )
                print(f"[{self.call_sid}] ElevenLabs streaming CONNECTED (language={language})")
                return True

            except asyncio.TimeoutError:
                print(f"[{self.call_sid}] [WARN] ElevenLabs connection timeout (>5s)")
                self.streaming_stt = None
                return False

        except Exception as e:
            print(f"[{self.call_sid}] [ERROR] ElevenLabs init failed: {type(e).__name__}: {e}")
            self.streaming_stt = None
            return False

    async def _stop_streaming_stt(self):
        """Stop streaming STT connection (supports Deepgram, Google, and ElevenLabs)"""
        if self.streaming_stt:
            try:
                if self.streaming_provider == "deepgram":
                    await self.streaming_stt.stop_stream()
                elif self.streaming_provider == "google":
                    await self.streaming_stt.stop()
                elif self.streaming_provider == "elevenlabs":
                    await self.streaming_stt.stop_stream()
            except Exception as e:
                print(f"[{self.call_sid}] [WARN] Error stopping streaming STT: {e}")
            self.streaming_stt = None

    async def _check_and_reinit_stt_language(self):
        """Check if language changed and reinitialize STT with new language"""
        # Get language directly from agent (not cached processor value)
        new_language = None

        # Debug: trace what we're checking
        has_processor = hasattr(self, 'processor') and self.processor is not None
        has_agent = has_processor and hasattr(self.processor, 'agent') and self.processor.agent is not None
        has_method = has_agent and hasattr(self.processor.agent, 'get_language_code')

        print(f"[{self.call_sid}] STT check: has_processor={has_processor}, has_agent={has_agent}, has_method={has_method}, current_stt_lang={self.stt_language}")

        if has_method:
            new_language = self.processor.agent.get_language_code()
            print(f"[{self.call_sid}] STT check: agent.get_language_code() = '{new_language}'")
        elif hasattr(self.processor, 'get_language_code'):
            new_language = self.processor.get_language_code()
            print(f"[{self.call_sid}] STT check: processor.get_language_code() = '{new_language}'")

        if not new_language:
            print(f"[{self.call_sid}] STT check: No language code found, skipping")
            return

        if new_language == self.stt_language:
            print(f"[{self.call_sid}] STT check: No change (both '{new_language}')")
            return  # No change

        print(f"[{self.call_sid}] STT language change detected: {self.stt_language} -> {new_language}")
        self.stt_language = new_language

        # Stop current STT connection
        await self._stop_streaming_stt()

        # Languages that Deepgram Nova doesn't support - use Google or ElevenLabs instead
        google_only_languages = {"ar", "ur", "fa", "he"}

        # Reinitialize with new language
        if self.use_streaming_stt or new_language in google_only_languages:
            # For Arabic/Urdu: Use ElevenLabs or Google STT (Deepgram doesn't support these)
            if new_language in google_only_languages:
                # Try ElevenLabs first if it was selected
                if self.streaming_provider == "elevenlabs" and ELEVENLABS_STREAMING_AVAILABLE:
                    if await self._init_elevenlabs_streaming(new_language):
                        print(f"[{self.call_sid}] STT reinitialized with ElevenLabs for {new_language}")
                        return
                # Fallback to Google
                if GOOGLE_STREAMING_AVAILABLE:
                    print(f"[{self.call_sid}] Switching to Google STT for '{new_language}'")
                    self.streaming_provider = "google"
                    self.use_streaming_stt = True
                    if await self._init_google_streaming(new_language):
                        print(f"[{self.call_sid}] STT reinitialized with Google for {new_language}")
                        return
            # For ElevenLabs provider
            elif self.streaming_provider == "elevenlabs" and ELEVENLABS_STREAMING_AVAILABLE:
                if await self._init_elevenlabs_streaming(new_language):
                    print(f"[{self.call_sid}] STT reinitialized with ElevenLabs for {new_language}")
                    return
            # For other languages: Use Deepgram if available
            elif self.streaming_provider == "deepgram" or (DEEPGRAM_STREAMING_AVAILABLE and new_language not in google_only_languages):
                self.streaming_provider = "deepgram"
                if await self._init_deepgram_streaming(new_language):
                    print(f"[{self.call_sid}] STT reinitialized with Deepgram for {new_language}")
                    return
            # Fallback to Google
            elif GOOGLE_STREAMING_AVAILABLE:
                self.streaming_provider = "google"
                if await self._init_google_streaming(new_language):
                    print(f"[{self.call_sid}] STT reinitialized with Google for {new_language}")
                    return

            print(f"[{self.call_sid}] [WARN] STT reinit failed for {new_language}")

    async def handle_media(self, payload_b64: str):
        """
        Handle incoming audio from Twilio

        HALF-DUPLEX: Ignores audio while bot is speaking
        """
        if self._closed or not self.is_active:
            return

        # Check if we're in closing stage - don't process more audio
        try:
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = str(self.processor.agent.current_stage).lower()
                if stage == "closing":
                    return  # Skip all audio processing in closing stage
        except:
            pass

        try:
            pcm16 = mulaw_to_pcm16(payload_b64)

            # Always record customer audio
            self._write_customer_audio(pcm16)

            audio_array = np.frombuffer(pcm16, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))

            # DEBUG: Log RMS periodically to verify audio reception
            if not hasattr(self, '_rms_log_counter'):
                self._rms_log_counter = 0
            self._rms_log_counter += 1
            if self._rms_log_counter % 50 == 1:  # Every 50 packets (~1.6 sec)
                threshold = self._get_adaptive_threshold() if hasattr(self, 'noise_floor') else 300
                print(f"[{self.call_sid}] RMS: {rms:.0f} (threshold: {threshold:.0f}), bot_speaking={self.bot_speaking}, processing={self.processing}")

            # === BARGE-IN: Detect if customer is speaking while bot talks ===
            if self.bot_speaking and self.barge_in_enabled:
                # Use adaptive threshold based on noise floor (higher = more resistant to noise)
                adaptive_barge_threshold = self._get_adaptive_barge_in_threshold()

                # One-time log per speaking period to confirm barge-in monitoring is active
                if not self._barge_in_monitoring_logged:
                    print(f"[{self.call_sid}] [BARGE-IN] Monitoring ACTIVE - threshold={adaptive_barge_threshold:.0f} (base={self.barge_in_threshold}, noise_floor={self.noise_floor:.0f}), chunks={self.barge_in_chunks_required}")
                    self._barge_in_monitoring_logged = True

                # Debug logging every 5 chunks when bot is speaking (more frequent for debugging)
                if self.barge_in_debug and self._rms_log_counter % 5 == 0:
                    above_threshold = "✓" if rms >= adaptive_barge_threshold else "✗"
                    print(f"[{self.call_sid}] [BARGE-IN] Check: RMS={rms:.0f} {above_threshold} threshold={adaptive_barge_threshold:.0f}, counter={self.barge_in_counter}/{self.barge_in_chunks_required}")

                if rms >= adaptive_barge_threshold:
                    self.barge_in_counter += 1
                    if self.barge_in_debug:
                        print(f"[{self.call_sid}] [BARGE-IN] Potential: RMS={rms:.0f}, counter={self.barge_in_counter}/{self.barge_in_chunks_required}")

                    if self.barge_in_counter >= self.barge_in_chunks_required:
                        # === INTERRUPTION DETECTED ===
                        self._interruption_timestamp = time.time()
                        self._post_barge_in_prompted = False  # Reset for this new barge-in

                        # Build interruption context for agent (captures what bot was saying)
                        self._interruption_context = {
                            "text_spoken": self._interrupted_text_spoken,
                            "text_remaining": self._interrupted_text_remaining,
                        }
                        print(f"[{self.call_sid}] [BARGE-IN] TRIGGERED! Customer interrupting (RMS: {rms:.0f})")
                        if self._interrupted_text_spoken:
                            print(f"[{self.call_sid}] [BARGE-IN] Was saying: '{self._interrupted_text_spoken[:60]}...'")

                        # 1. Set flags to stop all ongoing operations
                        self.interrupted = True
                        self._tts_cancelled = True  # Signal TTS generator to stop
                        self.barge_in_counter = 0
                        self.processing = False  # CRITICAL: Allow new input to be processed immediately

                        # 2. Send clear to stop audio playback immediately on Twilio
                        asyncio.create_task(self._send_clear())

                        # 3. Preserve the interrupting audio
                        self._interruption_audio_buffer.clear()
                        self._interruption_audio_buffer.extend(pcm16)

                        # 4. Also add to main buffer for processing
                        self.buffer.extend(pcm16)

                        # 5. CRITICAL: Reset speech tracking for new utterance
                        # This ensures streaming_speech_start_time is set for the NEW speech
                        self.speech_detected = True
                        self.silence_chunks = 0
                        self.streaming_speech_start_time = time.time()  # Start timing from barge-in
                        self._speech_end_time = None
                        print(f"[{self.call_sid}] [BARGE-IN] Speech tracking reset, timing started")

                        # 6. Stop bot speaking mode - now listening to customer
                        self._stop_stt_keepalive_loop()
                        self.bot_speaking = False
                        self._barge_in_monitoring_logged = False  # Reset for next speaking period

                        # 7. Feed audio to streaming STT immediately (don't reset, keep listening)
                        if self.streaming_stt:
                            if self.streaming_provider == "google" and hasattr(self.streaming_stt, 'feed_audio'):
                                self.streaming_stt.feed_audio(pcm16)
                            elif self.streaming_provider == "deepgram" and hasattr(self.streaming_stt, 'send_audio'):
                                asyncio.create_task(self.streaming_stt.send_audio(pcm16))
                            elif self.streaming_provider == "elevenlabs" and hasattr(self.streaming_stt, 'send_audio'):
                                asyncio.create_task(self.streaming_stt.send_audio(pcm16))

                        print(f"[{self.call_sid}] [BARGE-IN] Now listening to customer...")
                        return
                else:
                    # Reset counter if RMS drops below threshold
                    if self.barge_in_counter > 0 and self.barge_in_debug:
                        print(f"[{self.call_sid}] [BARGE-IN] Reset: RMS={rms:.0f} < threshold={adaptive_barge_threshold:.0f}")
                    self.barge_in_counter = 0

                # === KEEPALIVE: Send keepalive to prevent STT timeout ===
                # Deepgram WebSocket times out if no audio/keepalive for ~10 seconds
                # Google gRPC times out if no audio for ~30 seconds
                if self.streaming_stt:
                    current_time = time.time()
                    keepalive_interval = self._keepalive_interval if self.streaming_provider == "deepgram" else 5.0
                    if current_time - self._last_keepalive_time >= keepalive_interval:
                        asyncio.create_task(self._send_stt_keepalive())
                        self._last_keepalive_time = current_time

                return  # Still skip normal processing if not barge-in

            # Skip if still processing previous input
            if self.processing:
                return

            # Update noise floor tracking for adaptive threshold
            self._update_noise_floor(rms)

            # Use adaptive threshold (adjusts to ambient noise)
            threshold = self._get_adaptive_threshold()
            is_speech = rms >= threshold

            # ============================================================
            # STREAMING STT MODE - Real-time audio streaming
            # Supports both Deepgram (WebSocket) and Google Cloud (gRPC)
            # ============================================================
            if self.use_streaming_stt:
                # Buffer audio if STT is still initializing (pre-init during opening)
                if self._stt_initializing:
                    self._stt_init_buffer.append(pcm16)
                    if len(self._stt_init_buffer) % 50 == 1:
                        print(f"[{self.call_sid}] Buffering audio during STT init: {len(self._stt_init_buffer)} packets")
                    return  # Don't process yet, wait for init to complete

                # Initialize streaming connection if needed (fallback if not pre-initialized)
                if not self.streaming_stt:
                    print(f"[{self.call_sid}] First audio packet - initializing streaming STT...")
                    self._stt_initializing = True
                    self._stt_init_buffer.append(pcm16)  # Buffer this packet
                    await self._init_streaming_stt()
                    self._stt_initializing = False

                    # Replay buffered audio after connection
                    if self._stt_init_buffer and self.streaming_stt:
                        print(f"[{self.call_sid}] Replaying {len(self._stt_init_buffer)} buffered audio packets")
                        for buffered_pcm in self._stt_init_buffer:
                            if self.streaming_stt and self.streaming_stt.is_connected:
                                await self.streaming_stt.send_audio(buffered_pcm)
                        self._stt_init_buffer.clear()

                # ====== DEEPGRAM STREAMING ======
                if self.streaming_provider == "deepgram" and self.streaming_stt:
                    # Replay any buffered audio from initialization
                    if self._stt_init_buffer and self.streaming_stt.is_connected:
                        print(f"[{self.call_sid}] Replaying {len(self._stt_init_buffer)} buffered audio packets")
                        for buffered_pcm in self._stt_init_buffer:
                            await self.streaming_stt.send_audio(buffered_pcm)
                        self._stt_init_buffer.clear()

                    # Check if connection is alive, try to reconnect if not
                    if not self.streaming_stt.is_connected:
                        print(f"[{self.call_sid}] [WARN] Deepgram disconnected - attempting reconnect...")
                        await self._stop_streaming_stt()
                        self.streaming_stt = None
                        await self._init_streaming_stt()

                    if self.streaming_stt and self.streaming_stt.is_connected:
                        # Stream ALL audio to Deepgram (it handles VAD)
                        await self.streaming_stt.send_audio(pcm16)

                        # Track speech for barge-in detection
                        if is_speech:
                            if not self.speech_detected:
                                print(f"[{self.call_sid}] Speech started (RMS: {rms:.0f}, DEEPGRAM)")
                                self.streaming_speech_start_time = time.time()
                            self.speech_detected = True
                            self.silence_chunks = 0
                        else:
                            if self.speech_detected:
                                self.silence_chunks += 1

                        # Check if Deepgram detected end of speech
                        if self.streaming_stt.speech_final and self.speech_detected:
                            print(f"[{self.call_sid}] Deepgram: Speech ended")

                            if not self.processing:
                                self.processing = True
                                transcript = await self.streaming_stt.get_transcript(timeout=1.0)

                                # For streaming STT, measure total speech-to-transcript time
                                # This is more meaningful than post-speech latency (which is ~0ms for streaming)
                                if self.streaming_speech_start_time:
                                    stt_latency = (time.time() - self.streaming_speech_start_time) * 1000
                                else:
                                    stt_latency = 0

                                await self.streaming_stt.reset()
                                self.speech_detected = False
                                self.silence_chunks = 0
                                self.streaming_speech_start_time = None  # Reset for next utterance

                                if transcript.strip():
                                    print(f"[{self.call_sid}] STT (Deepgram): '{transcript}' in {stt_latency:.0f}ms")
                                    asyncio.create_task(self._process_streaming_transcript(transcript, stt_latency))
                                else:
                                    self.processing = False

                        return  # Skip batch processing

                # ====== GOOGLE CLOUD STT (buffer-based) ======
                elif self.streaming_provider == "google" and self.streaming_stt:
                    # Check if reconnection is needed (async-safe)
                    if hasattr(self.streaming_stt, 'reconnect_if_needed'):
                        if hasattr(self.streaming_stt, '_reconnect_pending') and self.streaming_stt._reconnect_pending:
                            reconnected = await self.streaming_stt.reconnect_if_needed()
                            if not reconnected:
                                # Skip this audio chunk if reconnect failed
                                return

                    # Replay any buffered audio from initialization
                    if self._stt_init_buffer:
                        print(f"[{self.call_sid}] Replaying {len(self._stt_init_buffer)} buffered audio packets to Google STT")
                        for buffered_pcm in self._stt_init_buffer:
                            self.streaming_stt.feed_audio(buffered_pcm)
                        self._stt_init_buffer.clear()

                    # Feed audio to Google Cloud buffer
                    self.streaming_stt.feed_audio(pcm16)

                    # Track speech for silence detection
                    if is_speech:
                        if not self.speech_detected:
                            print(f"[{self.call_sid}] Speech started (RMS: {rms:.0f}, GOOGLE)")
                            self.streaming_speech_start_time = time.time()
                        self.speech_detected = True
                        self.silence_chunks = 0
                    else:
                        if self.speech_detected:
                            self.silence_chunks += 1

                            # Google STT: Transcribe buffer when silence is detected
                            # Use same silence detection as batch mode
                            if self.silence_chunks >= self.required_silence_chunks:
                                print(f"[{self.call_sid}] Google: Silence detected, transcribing...")

                                if not self.processing:
                                    self.processing = True

                                    # Transcribe the buffered audio
                                    transcript = await self.streaming_stt.transcribe_buffer()

                                    # For streaming STT, measure total speech-to-transcript time
                                    if self.streaming_speech_start_time:
                                        stt_latency = (time.time() - self.streaming_speech_start_time) * 1000
                                    else:
                                        stt_latency = 0

                                    self.speech_detected = False
                                    self.silence_chunks = 0
                                    self.streaming_stt.reset()
                                    self.streaming_speech_start_time = None  # Reset for next utterance

                                    if transcript.strip():
                                        print(f"[{self.call_sid}] STT (Google): '{transcript}' in {stt_latency:.0f}ms")
                                        asyncio.create_task(self._process_streaming_transcript(transcript, stt_latency))
                                    else:
                                        self.processing = False

                    return  # Skip batch processing

                # ====== ELEVENLABS STREAMING (CALLBACK-BASED) ======
                elif self.streaming_provider == "elevenlabs" and self.streaming_stt:
                    # Replay any buffered audio from initialization
                    if self._stt_init_buffer and self.streaming_stt.is_connected:
                        print(f"[{self.call_sid}] Replaying {len(self._stt_init_buffer)} buffered audio packets to ElevenLabs")
                        for buffered_pcm in self._stt_init_buffer:
                            await self.streaming_stt.send_audio(buffered_pcm)
                        self._stt_init_buffer.clear()

                    # Set up callback if not already done
                    if not hasattr(self, '_elevenlabs_callback_set') or not self._elevenlabs_callback_set:
                        self._elevenlabs_callback_set = True
                        self.streaming_stt.on_transcript = self._on_elevenlabs_transcript

                    # Check if connection is alive, try to reconnect if not
                    if not self.streaming_stt.is_connected:
                        print(f"[{self.call_sid}] [WARN] ElevenLabs disconnected - attempting reconnect...")
                        await self._stop_streaming_stt()
                        self.streaming_stt = None
                        self._elevenlabs_callback_set = False
                        await self._init_streaming_stt()

                    if self.streaming_stt and self.streaming_stt.is_connected:
                        # Stream audio to ElevenLabs - transcripts arrive via callback
                        await self.streaming_stt.send_audio(pcm16)

                        # Track speech for barge-in detection AND local silence trigger
                        if is_speech:
                            if not self.speech_detected:
                                # New speech segment starting
                                if self.streaming_speech_start_time:
                                    # Already has timing (from barge-in) - keep it
                                    print(f"[{self.call_sid}] Speech started (RMS: {rms:.0f}, ELEVENLABS) - timing already set")
                                else:
                                    # Fresh start - set timing now
                                    self.streaming_speech_start_time = time.time()
                                    print(f"[{self.call_sid}] Speech started (RMS: {rms:.0f}, ELEVENLABS) - timing set")
                                # Track when actual speech ends for better latency measurement
                                self._speech_end_time = None
                            self.speech_detected = True
                            self.silence_chunks = 0
                        else:
                            if self.speech_detected:
                                self.silence_chunks += 1
                                # Track speech end time on first silence after speech
                                if self.silence_chunks == 1:
                                    self._speech_end_time = time.time()
                                    # Calculate how long customer spoke
                                    if self.streaming_speech_start_time:
                                        spoke_duration = self._speech_end_time - self.streaming_speech_start_time
                                        print(f"[{self.call_sid}] Silence detected after {spoke_duration:.2f}s of speech (RMS: {rms:.0f})")

                                # LOCAL SILENCE TRIGGER: Force commit after sufficient silence
                                # Balance: too short = cuts off mid-sentence, too long = slow response
                                # Use 8 chunks (~256ms) - faster response while avoiding mid-word cuts
                                # Only commit if RMS is truly low (user stopped speaking)
                                local_silence_threshold = 8   # ~256ms (was 10/320ms - too slow)
                                min_speech_duration = 0.15    # Minimum 150ms of speech (was 0.3s - blocked valid short responses)

                                if self.silence_chunks == local_silence_threshold:
                                    # Extra checks before force commit:
                                    # 1. Audio must be actually quiet (low RMS)
                                    # 2. User must have spoken for minimum duration (prevents false triggers)
                                    speech_duration = 0
                                    if self.streaming_speech_start_time:
                                        speech_duration = time.time() - self.streaming_speech_start_time
                                    else:
                                        # BUG FIX: If no start time, log it for debugging
                                        print(f"[{self.call_sid}] [WARN] Force commit check but streaming_speech_start_time is None")

                                    if rms < 100 and speech_duration >= min_speech_duration and hasattr(self.streaming_stt, 'force_commit'):
                                        committed = await self.streaming_stt.force_commit()
                                        if committed:
                                            print(f"[{self.call_sid}] ⚡ Local silence trigger: force commit sent (RMS={rms:.0f}, speech={speech_duration:.2f}s)")
                                        else:
                                            print(f"[{self.call_sid}] [WARN] Force commit returned False (RMS={rms:.0f}, speech={speech_duration:.2f}s)")
                                    elif rms < 100 and speech_duration < min_speech_duration:
                                        # Short sound detected - likely noise, let VAD decide
                                        print(f"[{self.call_sid}] [SKIP] Force commit blocked: speech too short ({speech_duration:.2f}s < {min_speech_duration}s)")
                                    elif rms >= 100:
                                        # Still some audio - not truly silent yet
                                        print(f"[{self.call_sid}] [SKIP] Force commit blocked: RMS still high ({rms:.0f} >= 100)")

                        # === POST-BARGE-IN TIMEOUT CHECK ===
                        # If customer interrupted but didn't say anything substantive, prompt them
                        if (self.interrupted and
                            self._interruption_timestamp and
                            not self.processing and
                            not self._post_barge_in_prompted and
                            not self.speech_detected):  # No active speech

                            time_since_barge_in = time.time() - self._interruption_timestamp
                            if time_since_barge_in >= self._post_barge_in_timeout:
                                print(f"[{self.call_sid}] [BARGE-IN] Post-barge-in timeout ({time_since_barge_in:.1f}s) - prompting customer")
                                self._post_barge_in_prompted = True

                                # Generate a prompt response
                                asyncio.create_task(self._handle_post_barge_in_timeout())

                    return  # Skip batch processing

            # ============================================================
            # BATCH STT MODE - Buffer audio and process when speech ends
            # ============================================================
            if is_speech:
                if not self.speech_detected:
                    print(f"[{self.call_sid}] Speech started (RMS: {rms:.0f}, threshold: {threshold:.0f})")
                    self.consecutive_timeouts = 0
                self.speech_detected = True
                self.silence_chunks = 0
                self.buffer.extend(pcm16)
            else:
                if self.speech_detected:
                    self.silence_chunks += 1
                    self.buffer.extend(pcm16)

            buffer_threshold = int(8000 * 2 * self.buffer_size_seconds)

            if self.speech_detected and len(self.buffer) >= buffer_threshold:
                if self.silence_chunks >= self.required_silence_chunks:
                    print(f"[{self.call_sid}] [OK] Customer finished ({self.silence_chunks} silence chunks)")

                    if not self.processing:
                        self.processing = True
                        buffer_copy = bytes(self.buffer)
                        self._clear_buffer()
                        asyncio.create_task(self._process_buffer(buffer_copy))

                elif self.silence_chunks > self.max_silence_before_timeout:
                    self.consecutive_timeouts += 1
                    if self.consecutive_timeouts >= self.max_consecutive_timeouts:
                        self._clear_buffer()
                        self.consecutive_timeouts = 0
                    else:
                        if not self.processing:
                            self.processing = True
                            buffer_copy = bytes(self.buffer)
                            self._clear_buffer()
                            asyncio.create_task(self._process_buffer(buffer_copy))
                        
            elif len(self.buffer) >= buffer_threshold * 4:
                if not self.processing:
                    self.processing = True
                    buffer_copy = bytes(self.buffer)
                    self._clear_buffer()
                    asyncio.create_task(self._process_buffer(buffer_copy))
        
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error in handle_media: {e}")
    
    def _is_hallucination(self, text: str, expected_language: str = "en") -> bool:
        """Check if text is hallucination or wrong language"""
        if not text or not text.strip():
            return True

        import string
        text_clean = text.lower().strip().translate(str.maketrans('', '', string.punctuation))

        if len(text_clean) < 2:
            return True

        # === ARABIC MODE: Be permissive with Arabic text ===
        if expected_language in ("ar", "ar-SA", "arabic"):
            # Check if text contains Arabic characters
            arabic_chars = set('آابتثجحخدذرزسشصضطظعغفقكلمنهويءأإؤئى')
            has_arabic = any(char in arabic_chars for char in text)

            if has_arabic:
                # Valid Arabic text - don't reject
                # Only reject if it's a known noise pattern
                arabic_noise = {"نوم"}  # "sleep" - often misheard
                # Actually, don't reject common words, let the LLM handle it
                return False

            # If no Arabic chars in Arabic mode, might be English (allow code-switching)
            # Don't reject - let it through
            return False

        # === URDU MODE: Similar to Arabic ===
        if expected_language in ("ur", "urdu"):
            urdu_chars = set('آابتثجحخدذرزسشصضطظعغفقکگلمنوہیءأإؤئى')
            has_urdu = any(char in urdu_chars for char in text)
            if has_urdu:
                return False
            return False

        # === ENGLISH MODE: Wrong language detection ===
        if expected_language == "en":
            # Spanish characters (common Whisper hallucination)
            spanish_chars = set('¿¡ñÑáéíóúÁÉÍÓÚü')
            if any(char in spanish_chars for char in text):
                print(f"   [SKIP] Hallucination: Spanish detected in English mode")
                return True

            # Cyrillic (Russian, etc)
            cyrillic = set('абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ')
            if any(char in cyrillic for char in text):
                print(f"   [SKIP] Hallucination: Cyrillic in English mode")
                return True

            # Arabic
            arabic = set('آابتثجحخدذرزسشصضطظعغفقكلمنهوي')
            if any(char in arabic for char in text):
                print(f"   [SKIP] Hallucination: Arabic in English mode")
                return True

            # Hindi/Devanagari
            devanagari = set('।अआइईउऊएऐओऔकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह')
            if any(char in devanagari for char in text):
                print(f"   [SKIP] Hallucination: Devanagari in English mode")
                return True

            # Chinese characters (common range)
            for char in text:
                if '\u4e00' <= char <= '\u9fff':
                    print(f"   [SKIP] Hallucination: Chinese in English mode")
                    return True

            # Japanese Hiragana/Katakana
            for char in text:
                if '\u3040' <= char <= '\u30ff':
                    print(f"   [SKIP] Hallucination: Japanese in English mode")
                    return True

        # Common hallucination patterns (English-specific)
        words = text_clean.split()

        if len(words) >= 3:
            from collections import Counter
            word_counts = Counter(words)
            for word, count in word_counts.items():
                if count / len(words) > 0.5:  # Same word repeated >50%
                    print(f"   [SKIP] Hallucination: Repeated word '{word}'")
                    return True

        # Repeated sentence/phrase patterns (e.g., "It's an excellent article. It's a wonderful article.")
        # Split by sentence-ending punctuation and check for repeated structure
        import re
        sentences = re.split(r'[.!?]+', text.strip())
        sentences = [s.strip().lower() for s in sentences if s.strip()]
        if len(sentences) >= 2:
            # Check for "It's a X. It's a Y." pattern - common ElevenLabs hallucination
            for i in range(len(sentences) - 1):
                s1 = sentences[i].split()
                s2 = sentences[i + 1].split()
                # If sentences start the same way and are similar length
                if len(s1) >= 3 and len(s2) >= 3:
                    # Check first 2 words are the same
                    if s1[:2] == s2[:2]:
                        print(f"   [SKIP] Hallucination: Repeated sentence structure '{' '.join(s1[:3])}...'")
                        return True
            # Check for nearly identical sentences
            for i in range(len(sentences)):
                for j in range(i + 1, len(sentences)):
                    # Simple similarity: check if >70% of words overlap
                    words_i = set(sentences[i].split())
                    words_j = set(sentences[j].split())
                    if words_i and words_j:
                        overlap = len(words_i & words_j) / max(len(words_i), len(words_j))
                        if overlap > 0.7:
                            print(f"   [SKIP] Hallucination: Similar sentences detected")
                            return True

        hallucinations = [
            "music", "song", "thank you for watching",
            "please subscribe", "you", "the", "a", "um", "uh",
            "gracias", "hola", "por favor",  # Spanish
            "merci", "bonjour",  # French
            "danke", "guten tag",  # German
            # ElevenLabs-specific hallucinations
            "its an excellent", "its a wonderful", "its a great",
            "excellent article", "wonderful article",
            # Common noise hallucinations
            "explosion", "background noise", "static", "buzzing",
            "ringing", "beeping", "clicking", "silence",
            "im going to the park",  # Common ElevenLabs hallucination on noise
            "i dont know what to say",
        ]
        if text_clean in hallucinations:
            print(f"   [SKIP] Hallucination: Known pattern '{text_clean}'")
            return True

        # Check for partial matches in hallucination phrases
        for hall in hallucinations:
            if hall in text_clean and len(hall) > 5:  # Avoid matching short phrases accidentally
                print(f"   [SKIP] Hallucination: Contains known pattern '{hall}'")
                return True

        # === ELEVENLABS SPECIFIC: Detect parenthetical noise indicators ===
        # ElevenLabs often outputs things like "(Explosion)", "(Background noise)", "(Music)"
        import re
        parenthetical = re.match(r'^\s*\([^)]+\)\s*$', text.strip())
        if parenthetical:
            print(f"   [SKIP] Hallucination: Parenthetical noise indicator '{text.strip()}'")
            return True

        # Also check for bracketed noise indicators like "[inaudible]", "[noise]"
        bracketed = re.match(r'^\s*\[[^\]]+\]\s*$', text.strip())
        if bracketed:
            print(f"   [SKIP] Hallucination: Bracketed noise indicator '{text.strip()}'")
            return True

        # Single character or very short invalid (English mode only)
        if expected_language == "en":
            valid_short = {"yes", "no", "ok", "hey", "hi", "bye", "why", "sure", "fine", "yeah", "yep", "nope"}
            if len(words) == 1 and len(text_clean) < 4 and text_clean not in valid_short:
                return True

        return False

    async def _process_buffer(self, buffer_data: bytes):
        """Process audio buffer - transcribe, get response, speak"""
        if self._closed or not self.is_active:
            return

        # Check if already in closing stage - don't process more
        try:
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = str(self.processor.agent.current_stage).lower()
                if stage == "closing":
                    print(f"[{self.call_sid}] Already in closing stage - skipping buffer processing")
                    await self._check_closing()  # Trigger hangup
                    return
        except:
            pass

        try:
            print(f"[{self.call_sid}] Processing {len(buffer_data)} bytes")

            if len(buffer_data) < 1000:
                return

            audio_array = np.frombuffer(buffer_data, dtype=np.int16)

            # === AMPLIFY with CONSERVATIVE limits to prevent hallucinations ===
            max_amp = max(abs(audio_array.min()), abs(audio_array.max()))
            original_rms = np.sqrt(np.mean(audio_array.astype(float)**2))

            # Only amplify if there's real speech signal (not just noise)
            # Increased min thresholds to filter out noise
            if max_amp > 200 and max_amp < 10000 and original_rms > 100:
                # REDUCED max gain from 20x to 6x to prevent noise amplification
                gain = min(12000 / max(max_amp, 500), 6.0)
                audio_array = np.clip(audio_array * gain, -32767, 32767).astype(np.int16)
                new_rms = np.sqrt(np.mean(audio_array.astype(float)**2))
                print(f"[{self.call_sid}] Amplified: RMS {original_rms:.0f} -> {new_rms:.0f} (gain: {gain:.1f}x)")
                buffer_data = audio_array.tobytes()
            elif max_amp <= 200 or original_rms <= 100:
                # This is likely noise, not speech - skip entirely
                print(f"[{self.call_sid}] [SKIP] Skipping noise (max_amp: {max_amp:.0f}, RMS: {original_rms:.0f})")
                return

            # NOW check RMS after amplification
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))
            max_amp = max(abs(audio_array.min()), abs(audio_array.max()))

            # Lower threshold after amplification (was 800, now 400)
            if rms < 400:
                print(f"[{self.call_sid}] [SKIP] Too quiet even after amplification (RMS: {rms:.0f})")
                return

            # Lower peak threshold (was 2000, now 500)
            if max_amp < 500:
                print(f"[{self.call_sid}] [SKIP] Peak too low (max_amp: {max_amp})")
                return
        
            # ============================================================
            # LATENCY TRACKING - Start total timer
            # ============================================================
            total_start = time.time()

            # Transcribe with timing
            print(f"[{self.call_sid}] Transcribing...")

            # Get language from agent
            source_lang = "en"
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'get_language_code'):
                source_lang = self.processor.agent.get_language_code()

            stt_start = time.time()
            english_text = await self.processor.translate_audio_to_english(
                audio_array.tobytes(),
                source_language=source_lang
            )
            stt_latency = (time.time() - stt_start) * 1000  # ms

            # Validate transcription
            if not english_text or self._is_hallucination(english_text, expected_language=source_lang):
                print(f"[{self.call_sid}] [SKIP] Invalid transcription: '{english_text}'")
                return

            print(f"[{self.call_sid}] Customer: '{english_text}'")
            await self.processor.save_message("customer", english_text)

            # Emit live transcript for customer message
            if LIVE_TRANSCRIPTION_AVAILABLE:
                try:
                    live_mgr = get_live_manager()
                    await live_mgr.add_transcript(self.call_sid, "customer", english_text)
                except Exception as e:
                    logger.debug(f"Live transcript emit error: {e}")

            # Get response with timing
            print(f"[{self.call_sid}] Getting response...")
            llm_start = time.time()

            # Start LLM + early TTS in parallel
            response = await self.processor.get_agent_response(english_text)
            llm_latency = (time.time() - llm_start) * 1000  # ms

            # Note: TTS may have already started via pre-warming
            print(f"[{self.call_sid}] Bot: '{response[:80]}...' (LLM: {llm_latency:.0f}ms)")

            await self.processor.add_to_history("user", english_text)
            await self.processor.add_to_history("assistant", response)
            await self.processor.save_message("bot", response)

            # Check for language switch and reinit STT if needed
            await self._check_and_reinit_stt_language()

            # Emit live transcript for bot response
            if LIVE_TRANSCRIPTION_AVAILABLE:
                try:
                    live_mgr = get_live_manager()
                    await live_mgr.add_transcript(self.call_sid, "bot", response)
                except Exception as e:
                    logger.debug(f"Live transcript emit error: {e}")

            # === SPEAK with HALF-DUPLEX protection ===
            self.bot_speaking = True
            self._start_stt_keepalive_loop()  # Start keepalive to prevent STT timeout
            self._clear_buffer()  # Clear any buffered audio

            # TTS with timing - USE STREAMING for lower latency
            tts_start = time.time()

            # Check if streaming is supported (ElevenLabs only)
            if self.processor.supports_streaming_tts():
                # STREAMING TTS: First audio chunk in ~150ms instead of ~600ms
                total_bytes, tts_ttfb = await self._send_audio_streaming(response)
                tts_latency = tts_ttfb  # Use TTFB as TTS latency for streaming
                audio_duration = total_bytes / 8000  # ulaw is 8kHz
            else:
                # Fallback to non-streaming
                audio_bytes = await self.processor.synthesize_speech(response)
                tts_latency = (time.time() - tts_start) * 1000  # ms
                self._write_bot_audio(audio_bytes)
                await self._send_audio_chunks(audio_bytes)
                audio_duration = len(audio_bytes) / 16000

            # Calculate total latency (time to first audio)
            total_latency = stt_latency + llm_latency + tts_latency

            # ============================================================
            # LATENCY TRACKING - Store and display
            # ============================================================
            self.latency_stats["stt"].append(stt_latency)
            self.latency_stats["llm"].append(llm_latency)
            self.latency_stats["tts"].append(tts_latency)
            self.latency_stats["total"].append(total_latency)
            self.latency_stats["turns"] += 1
            turn_num = self.latency_stats["turns"]

            streaming_note = " (TTFB)" if self.processor.supports_streaming_tts() else ""
            print(f"\n[{self.call_sid}] LATENCY BREAKDOWN (Turn #{turn_num}):")
            print(f"    ├─ STT:            {stt_latency:>7.0f} ms")
            print(f"    ├─ LLM:            {llm_latency:>7.0f} ms")
            print(f"    ├─ TTS{streaming_note}:    {tts_latency:>7.0f} ms")
            print(f"    └─ TOTAL:          {total_latency:>7.0f} ms ({total_latency/1000:.2f}s)")
            print(f"")

            # Only wait if NOT interrupted by barge-in
            if not self.interrupted:
                await asyncio.sleep(audio_duration + 0.5)
                self._clear_buffer()  # Clear any echo
                self._stop_stt_keepalive_loop()  # Stop keepalive when bot stops speaking
                self.bot_speaking = False
                print(f"[{self.call_sid}] Ready for customer")
                # Check for closing stage
                await self._check_closing()
            else:
                # Barge-in occurred - bot is already set to not speaking
                # Don't clear buffer - it contains customer's speech
                print(f"[{self.call_sid}] Barge-in: Already listening to customer")

        except Exception as e:
            logger.error(f"[{self.call_sid}] Error processing: {e}")
            import traceback
            traceback.print_exc()

        finally:
            self._stop_stt_keepalive_loop()  # Always stop keepalive in finally
            self.bot_speaking = False
            self.processing = False
            self._tts_cancelled = False  # Reset TTS cancellation flag
            # Only clear buffer if NOT interrupted (preserve customer speech on barge-in)
            if not self.interrupted:
                self._clear_buffer()
            self.interrupted = False

    async def _on_elevenlabs_transcript(self, transcript: str, is_final: bool):
        """
        Callback for ElevenLabs streaming STT - fires when transcripts arrive.

        This is called directly by ElevenLabs when it has a transcript,
        no polling needed. Much lower latency than polling approach.
        """
        if self._closed or not self.is_active:
            return

        # Only process FINAL transcripts (committed by VAD)
        if not is_final:
            return  # Ignore partials - VAD will commit when ready

        if not transcript.strip():
            return

        # === NOISE FILTER: Check for very short speech (likely noise) ===
        # If speech duration was less than 150ms, it's probably just a noise burst
        # Note: Must match min_speech_duration in force commit logic (0.15s)
        min_speech_for_transcript = 0.15  # 150ms minimum
        if self.streaming_speech_start_time:
            speech_duration = time.time() - self.streaming_speech_start_time
            if speech_duration < min_speech_for_transcript:
                print(f"[{self.call_sid}] [SKIP] Very short speech ({speech_duration*1000:.0f}ms < {min_speech_for_transcript*1000:.0f}ms) - likely noise: '{transcript}'")
                # Reset for next speech
                self.speech_detected = False
                self.silence_chunks = 0
                self.streaming_speech_start_time = None
                self._speech_end_time = None
                if self.streaming_stt:
                    await self.streaming_stt.reset()
                return

        # Don't process if already processing
        if self.processing:
            print(f"[{self.call_sid}] [SKIP] Already processing, ignoring: '{transcript[:30]}...'")
            return

        # Calculate latency - use speech_end_time for accurate "processing latency"
        # Old: measured from speech start (includes speaking duration)
        # New: measure from speech end (actual STT processing time)
        current_time = time.time()

        # If _speech_end_time not set (VAD fired before local silence detection),
        # estimate it as ~300ms before now (typical VAD delay)
        if not hasattr(self, '_speech_end_time') or not self._speech_end_time:
            if self.streaming_speech_start_time:
                # Estimate: VAD typically fires 300ms after speech ends
                # So speech_end = now - 300ms (VAD delay)
                self._speech_end_time = current_time - 0.3
            else:
                self._speech_end_time = current_time

        # Primary: time from speech end to transcript (true STT latency)
        if self._speech_end_time:
            stt_latency = (current_time - self._speech_end_time) * 1000
            # Ensure non-negative (can happen if estimate was too generous)
            stt_latency = max(0, stt_latency)
        # Fallback: time from speech start (includes speaking duration)
        elif self.streaming_speech_start_time:
            stt_latency = (current_time - self.streaming_speech_start_time) * 1000
        else:
            stt_latency = 0

        print(f"[{self.call_sid}] STT (ElevenLabs/CALLBACK): '{transcript}' in {stt_latency:.0f}ms")

        # Set processing flag BEFORE starting async task
        self.processing = True

        # Reset barge-in state - we got a valid transcript, no longer waiting for customer
        self.interrupted = False
        self._interruption_timestamp = None
        self._post_barge_in_prompted = False

        # Reset speech tracking
        self.speech_detected = False
        self.silence_chunks = 0
        self.streaming_speech_start_time = None
        self._speech_end_time = None  # Reset for next utterance

        # Reset ElevenLabs for next utterance
        if self.streaming_stt:
            await self.streaming_stt.reset()

        # Process the transcript
        asyncio.create_task(self._process_streaming_transcript(transcript, stt_latency))

    async def _handle_post_barge_in_timeout(self):
        """
        Handle the case where customer interrupted but didn't say anything substantive.
        Generate a prompt like "Yes, go ahead?" to encourage them to continue.
        """
        if self._closed or not self.is_active:
            return

        print(f"[{self.call_sid}] [BARGE-IN] Generating prompt after timeout...")

        # Reset interrupted state - we're now responding
        self.interrupted = False
        self._interruption_timestamp = None

        # Generate a simple prompt
        prompt_responses = [
            "Yes, go ahead?",
            "I'm listening.",
            "Go ahead, I'm listening.",
            "Yes?",
        ]
        prompt = random.choice(prompt_responses)

        print(f"[{self.call_sid}] [BARGE-IN] Prompt: '{prompt}'")

        # Speak the prompt
        try:
            self.processing = True
            await self._stream_tts(prompt)
        except Exception as e:
            print(f"[{self.call_sid}] [BARGE-IN] Error speaking prompt: {e}")
        finally:
            self.processing = False
            print(f"[{self.call_sid}] Ready for customer")

    async def _process_streaming_transcript(self, english_text: str, stt_latency: float):
        """
        Process transcript from streaming STT with PARALLEL LLM → TTS streaming.

        OPTIMIZED: Starts TTS as soon as we have enough text from LLM,
        reducing latency by overlapping LLM generation and TTS synthesis.

        Flow:
        1. Stream LLM tokens as they generate
        2. Buffer until sentence boundary (~50 chars or punctuation)
        3. Start TTS on first sentence immediately
        4. Continue LLM + TTS in parallel for subsequent sentences
        """
        if self._closed or not self.is_active:
            self.processing = False
            return

        # Check if already in closing stage
        try:
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = str(self.processor.agent.current_stage).lower()
                if stage == "closing":
                    print(f"[{self.call_sid}] Already in closing stage - skipping")
                    await self._check_closing()
                    self.processing = False
                    return
        except:
            pass

        try:
            # Validate transcription
            source_lang = "en"
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'get_language_code'):
                source_lang = self.processor.agent.get_language_code()

            if self._is_hallucination(english_text, expected_language=source_lang):
                print(f"[{self.call_sid}] [SKIP] Invalid transcription: '{english_text}'")
                self.processing = False
                return

            print(f"[{self.call_sid}] Customer (streaming): '{english_text}'")
            await self.processor.save_message("customer", english_text)

            # Emit live transcript for customer message
            if LIVE_TRANSCRIPTION_AVAILABLE:
                try:
                    live_mgr = get_live_manager()
                    await live_mgr.add_transcript(self.call_sid, "customer", english_text)
                except Exception as e:
                    logger.debug(f"Live transcript emit error: {e}")

            # === STREAMING LLM → TTS PIPELINE ===
            print(f"[{self.call_sid}] Getting response (streaming)...")
            llm_start = time.time()

            # Capture and clear interruption context (pass to agent for context-aware response)
            interruption_context = self._interruption_context
            self._interruption_context = None

            if interruption_context and interruption_context.get("text_spoken"):
                print(f"[{self.call_sid}] [BARGE-IN] Passing context to agent: was saying '{interruption_context['text_spoken'][:50]}...'")

            # Check if streaming is supported
            use_streaming_pipeline = (
                self.processor.supports_streaming_response() and
                self.processor.supports_streaming_tts()
            )

            if use_streaming_pipeline:
                # === PARALLEL STREAMING: LLM → TTS ===
                total_bytes, tts_ttfb, llm_ttfb, response = await self._stream_llm_to_tts(
                    english_text, llm_start, interruption_context
                )
                llm_latency = llm_ttfb  # Time to first LLM chunk
                tts_latency = tts_ttfb  # Time to first audio chunk
                audio_duration = total_bytes / 8000
            else:
                # === FALLBACK: Sequential LLM then TTS ===
                response = await self.processor.get_agent_response(english_text)
                llm_latency = (time.time() - llm_start) * 1000

                print(f"[{self.call_sid}] Bot: '{response[:80]}...' (LLM: {llm_latency:.0f}ms)")

                # === SPEAK with HALF-DUPLEX protection ===
                self.bot_speaking = True
                self._clear_buffer()

                tts_start = time.time()
                if self.processor.supports_streaming_tts():
                    total_bytes, tts_ttfb = await self._send_audio_streaming(response)
                    tts_latency = tts_ttfb
                    audio_duration = total_bytes / 8000
                else:
                    audio_bytes = await self.processor.synthesize_speech(response)
                    tts_latency = (time.time() - tts_start) * 1000
                    self._write_bot_audio(audio_bytes)
                    await self._send_audio_chunks(audio_bytes)
                    audio_duration = len(audio_bytes) / 16000

            print(f"[{self.call_sid}] Bot (streaming): '{response[:80]}...' (LLM: {llm_latency:.0f}ms)")

            await self.processor.add_to_history("user", english_text)
            await self.processor.add_to_history("assistant", response)
            await self.processor.save_message("bot", response)

            # Check for language switch and reinit STT if needed
            await self._check_and_reinit_stt_language()

            # Emit live transcript for bot response
            if LIVE_TRANSCRIPTION_AVAILABLE:
                try:
                    live_mgr = get_live_manager()
                    await live_mgr.add_transcript(self.call_sid, "bot", response)
                except Exception as e:
                    logger.debug(f"Live transcript emit error: {e}")

            # Calculate total latency
            total_latency = stt_latency + llm_latency + tts_latency

            # Track and display latency
            self.latency_stats["stt"].append(stt_latency)
            self.latency_stats["llm"].append(llm_latency)
            self.latency_stats["tts"].append(tts_latency)
            self.latency_stats["total"].append(total_latency)
            self.latency_stats["turns"] += 1
            turn_num = self.latency_stats["turns"]

            mode_note = " [PARALLEL LLM+TTS]" if use_streaming_pipeline else ""
            print(f"\n[{self.call_sid}] LATENCY BREAKDOWN (Turn #{turn_num}) [STREAMING STT]{mode_note}:")
            print(f"    ├─ STT (stream):   {stt_latency:>7.0f} ms")
            print(f"    ├─ LLM (TTFB):     {llm_latency:>7.0f} ms")
            print(f"    ├─ TTS (TTFB):     {tts_latency:>7.0f} ms")
            print(f"    └─ TOTAL:          {total_latency:>7.0f} ms ({total_latency/1000:.2f}s)")
            print(f"")

            # Wait for audio to finish
            if not self.interrupted:
                await asyncio.sleep(audio_duration + 0.5)
                self._clear_buffer()
                self.bot_speaking = False
                print(f"[{self.call_sid}] Ready for customer")
                await self._check_closing()
            else:
                print(f"[{self.call_sid}] Barge-in: Already listening to customer")

        except Exception as e:
            logger.error(f"[{self.call_sid}] Error processing streaming: {e}")
            import traceback
            traceback.print_exc()

        finally:
            self.bot_speaking = False
            self.processing = False
            self._tts_cancelled = False  # Reset TTS cancellation flag
            if not self.interrupted:
                self._clear_buffer()
            self.interrupted = False

    async def _stream_llm_to_tts(
        self,
        english_text: str,
        llm_start: float,
        interruption_context: dict = None
    ) -> tuple:
        """
        PARALLEL STREAMING: Stream LLM output directly to TTS with sentence buffering.

        Flow:
        1. Consume LLM text chunks as they stream
        2. Buffer until we have a complete sentence (punctuation or ~50 chars)
        3. Start TTS on first sentence immediately (parallel with LLM)
        4. Continue streaming more sentences as LLM generates

        Args:
            interruption_context: Optional dict with 'text_spoken'/'text_remaining' if customer interrupted

        Returns:
            (total_audio_bytes, tts_ttfb_ms, llm_ttfb_ms, full_response_text)
        """
        # State for buffering
        text_buffer = ""
        full_response_parts = []
        sentences_to_speak = []

        # Timing
        llm_ttfb = None
        tts_ttfb = None
        tts_start = None

        # Audio tracking
        total_bytes = 0
        first_audio_sent = False

        # Sentence boundary detection
        MIN_SENTENCE_LENGTH = 40  # Min chars before checking for boundary
        SENTENCE_ENDINGS = ".?!,"  # Include comma for natural pauses

        # Track which sentences we've already spoken
        spoken_first = False

        # Reset TTS cancellation flag
        self._tts_cancelled = False

        # Reset interrupted text tracking for this response
        self._interrupted_text_spoken = ""
        self._interrupted_text_remaining = ""

        # === PHASE 1: Collect LLM chunks and buffer sentences ===
        # Pass interruption_context to agent for context-aware response
        async for chunk in self.processor.get_agent_response_streaming(english_text, interruption_context):
            # Check for interruption during LLM streaming
            if self.interrupted or self._tts_cancelled:
                print(f"[{self.call_sid}] [BARGE-IN] LLM streaming interrupted")
                break

            # Track LLM TTFB
            if llm_ttfb is None:
                llm_ttfb = (time.time() - llm_start) * 1000
                print(f"[{self.call_sid}] ⚡ LLM TTFB: {llm_ttfb:.0f}ms")

            full_response_parts.append(chunk)
            text_buffer += chunk

            # Check for sentence boundary
            if len(text_buffer) >= MIN_SENTENCE_LENGTH and not first_audio_sent:
                # Find last sentence boundary
                last_boundary = -1
                for ending in SENTENCE_ENDINGS:
                    pos = text_buffer.rfind(ending)
                    if pos > last_boundary and pos >= MIN_SENTENCE_LENGTH - 10:
                        last_boundary = pos

                if last_boundary > 0:
                    # Extract complete sentence(s)
                    sentence = text_buffer[:last_boundary + 1].strip()
                    text_buffer = text_buffer[last_boundary + 1:].strip()

                    # Track what we're about to speak (for potential future interruption)
                    self._interrupted_text_spoken += sentence + " "

                    if sentence and not first_audio_sent:
                        # Start TTS on first sentence immediately
                        self.bot_speaking = True
                        self._clear_buffer()
                        tts_start = time.time()
                        print(f"[{self.call_sid}] 🚀 Starting TTS (parallel): '{sentence[:50]}...'")

                        bytes_sent, ttfb = await self._send_audio_streaming(sentence)
                        total_bytes += bytes_sent
                        tts_ttfb = ttfb
                        first_audio_sent = True
                        spoken_first = True
                        print(f"[{self.call_sid}] ⚡ TTS TTFB: {tts_ttfb:.0f}ms")

        # === PHASE 2: Handle remaining text ===
        # Add any remaining buffer to be spoken
        if text_buffer.strip():
            sentences_to_speak.append(text_buffer.strip())

        # Track remaining text that hasn't been spoken yet (for potential interruption)
        self._interrupted_text_remaining = " ".join(sentences_to_speak)

        # If we haven't started TTS yet (short response or script response), start now
        if not first_audio_sent and full_response_parts:
            self.bot_speaking = True
            self._clear_buffer()
            tts_start = time.time()

            # For short/script responses, speak the full text
            full_text = "".join(full_response_parts).strip()
            print(f"[{self.call_sid}] 🎤 TTS (full response): '{full_text[:50]}...'")

            bytes_sent, ttfb = await self._send_audio_streaming(full_text)
            # Track full text as spoken (for potential interruption)
            self._interrupted_text_spoken = full_text
            self._interrupted_text_remaining = ""
            total_bytes += bytes_sent
            tts_ttfb = ttfb
            first_audio_sent = True
            # Clear sentences_to_speak since we spoke everything
            sentences_to_speak = []

        # === PHASE 3: Speak remaining sentences (only if we streamed partial earlier) ===
        if spoken_first:
            for sentence in sentences_to_speak:
                if self.interrupted:
                    break
                if sentence.strip():
                    print(f"[{self.call_sid}] 📢 TTS (continuation): '{sentence[:40]}...'")
                    # Track this sentence as spoken
                    self._interrupted_text_spoken += sentence + " "
                    # Update remaining (remove this sentence)
                    remaining_idx = sentences_to_speak.index(sentence)
                    self._interrupted_text_remaining = " ".join(sentences_to_speak[remaining_idx + 1:])
                    bytes_sent, _ = await self._send_audio_streaming(sentence)
                    total_bytes += bytes_sent

        # Build full response
        full_response = "".join(full_response_parts)

        # Ensure we have timing values
        if llm_ttfb is None:
            llm_ttfb = (time.time() - llm_start) * 1000
        if tts_ttfb is None:
            tts_ttfb = 0

        return (total_bytes, tts_ttfb, llm_ttfb, full_response)

    async def _check_closing(self):
        """Check if call should end based on conversation stage"""
        if self._closed:
            return

        try:
            if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'current_stage'):
                stage = self.processor.agent.current_stage

                # Handle both enum and string stages
                if hasattr(stage, 'value'):
                    stage_str = stage.value
                else:
                    stage_str = str(stage)

                if stage_str.lower() == "closing":
                    print(f"[{self.call_sid}] Closing stage detected - ending call NOW")
                    # Set is_active to False to stop processing, but let hangup_call set _closed
                    self.is_active = False
                    await asyncio.sleep(1.5)  # Give time for final audio to play
                    await self.hangup_call()
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error checking closing: {e}")
            import traceback
            traceback.print_exc()
    
    async def _send_clear(self):
        """Send clear message to Twilio to stop audio playback (for barge-in)"""
        try:
            if not self.ws_connected or self._closed:
                return

            clear_msg = {
                "event": "clear",
                "streamSid": self.stream_sid
            }
            await self.ws.send_text(json.dumps(clear_msg))
            print(f"[{self.call_sid}] Sent CLEAR to stop audio playback")

        except Exception as e:
            logger.error(f"[{self.call_sid}] Error sending clear: {e}")

    async def _send_stt_keepalive(self):
        """Send keepalive to STT provider to prevent timeout during bot speaking"""
        try:
            if self.streaming_stt and hasattr(self.streaming_stt, 'send_keepalive'):
                # Try to call send_keepalive - may be sync or async
                keepalive_fn = self.streaming_stt.send_keepalive
                if asyncio.iscoroutinefunction(keepalive_fn):
                    success = await keepalive_fn()
                else:
                    success = keepalive_fn()
                if success and self.barge_in_debug:
                    print(f"[{self.call_sid}] STT keepalive sent ({self.streaming_provider})")
        except Exception as e:
            logger.debug(f"[{self.call_sid}] Keepalive error: {e}")

    async def _stt_keepalive_loop(self):
        """Background loop that sends keepalives while bot is speaking.

        This runs independently to ensure keepalives are sent even when
        no audio packets are being processed (e.g., during long bot responses).
        """
        try:
            while self.bot_speaking and self.is_active and not self._closed:
                await self._send_stt_keepalive()
                await asyncio.sleep(self._keepalive_interval)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"[{self.call_sid}] Keepalive loop error: {e}")

    def _start_stt_keepalive_loop(self):
        """Start background keepalive loop when bot starts speaking."""
        if self._stt_keepalive_task is not None:
            return  # Already running
        if self.streaming_stt and self.use_streaming_stt:
            self._stt_keepalive_task = asyncio.create_task(self._stt_keepalive_loop())

    def _stop_stt_keepalive_loop(self):
        """Stop background keepalive loop when bot stops speaking."""
        if self._stt_keepalive_task is not None:
            self._stt_keepalive_task.cancel()
            self._stt_keepalive_task = None

    async def _send_audio_chunks(self, audio_bytes: bytes):
        """Send audio chunks to Twilio"""
        import audioop
        import asyncio  # Ensure asyncio is available (fixes scoping issue)
        
        try:
            if not self.ws_connected or self._closed:
                print(f"[{self.call_sid}] [WARN] Cannot send audio: ws_connected={self.ws_connected}, closed={self._closed}")
                return

            # Reset interrupted flag at start
            self.interrupted = False

            print(f"[{self.call_sid}] Sending audio: {len(audio_bytes)} bytes, format={self.audio_format}")

            # Convert to ulaw if needed
            if self.audio_format == "ulaw":
                mulaw_audio = audio_bytes
                print(f"[{self.call_sid}] Audio already ulaw, no conversion needed")
            else:
                mulaw_audio = audioop.lin2ulaw(audio_bytes, 2)
                print(f"[{self.call_sid}] Converted PCM16 to ulaw: {len(audio_bytes)} -> {len(mulaw_audio)} bytes")

            # Send in chunks with barge-in check
            chunks_sent = 0
            total_chunks = len(mulaw_audio) // 1280 + 1
            for i in range(0, len(mulaw_audio), 1280):
                # Check for barge-in interruption
                if self.interrupted:
                    print(f"[{self.call_sid}] Audio interrupted by barge-in at chunk {chunks_sent}/{total_chunks}")
                    break

                if not self.ws_connected or self._closed:
                    break

                chunk = mulaw_audio[i:i + 1280]
                if len(chunk) < 160:
                    chunk = chunk + b'\xff' * (160 - len(chunk))

                msg = {
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {"payload": base64.b64encode(chunk).decode("utf-8")}
                }
                try:
                    await self.ws.send_text(json.dumps(msg))
                    chunks_sent += 1
                    # Small yield to allow barge-in detection
                    if chunks_sent % 10 == 0:
                        await asyncio.sleep(0.001)
                except Exception as send_err:
                    print(f"[{self.call_sid}] [ERROR] WebSocket send error: {send_err}")
                    self.ws_connected = False
                    break

            if self.interrupted:
                print(f"[{self.call_sid}] Switching to listen mode after barge-in")
            else:
                print(f"[{self.call_sid}] Sent {chunks_sent}/{total_chunks} audio chunks to Twilio")

        except Exception as e:
            logger.error(f"[{self.call_sid}] Error sending audio: {e}")
            import traceback
            traceback.print_exc()
            self.ws_connected = False

    async def _send_audio_streaming(self, text: str) -> tuple:
        """
        STREAMING TTS: Send audio chunks as they are generated

        This reduces time-to-first-audio from ~600ms to ~150ms by streaming
        audio chunks to Twilio as ElevenLabs generates them.

        UPDATED: Graceful error handling - returns (0, 0) on TTS failure
        instead of crashing the call.

        Returns: (total_bytes, first_chunk_latency_ms)
        """
        import audioop
        import asyncio  # Ensure asyncio is available (fixes scoping issue)

        if not self.ws_connected or self._closed:
            print(f"[{self.call_sid}] [WARN] Cannot stream audio: ws_connected={self.ws_connected}")
            return (0, 0)

        # Reset interruption flags at start of TTS
        self.interrupted = False
        self._tts_cancelled = False

        start_time = time.time()
        first_chunk_time = None
        total_bytes = 0
        chunks_sent = 0

        print(f"[{self.call_sid}] STREAMING TTS: '{text[:50]}...'")

        try:
            # Get streaming chunks from TTS
            for audio_chunk in self.processor.synthesize_speech_stream(text):
                # Check for interruption (barge-in) - stop TTS immediately
                if self.interrupted or self._tts_cancelled or not self.ws_connected or self._closed:
                    print(f"[{self.call_sid}] [BARGE-IN] TTS streaming stopped (interrupted={self.interrupted}, cancelled={self._tts_cancelled})")
                    break

                if not audio_chunk:
                    continue

                # Track first chunk timing
                if first_chunk_time is None:
                    first_chunk_time = time.time()
                    ttfb = (first_chunk_time - start_time) * 1000
                    print(f"[{self.call_sid}] TTS TTFB: {ttfb:.0f}ms (first audio chunk)")

                total_bytes += len(audio_chunk)

                # Convert to ulaw if needed
                if self.audio_format == "ulaw":
                    mulaw_chunk = audio_chunk
                else:
                    mulaw_chunk = audioop.lin2ulaw(audio_chunk, 2)

                # Record for WAV
                self._write_bot_audio(audio_chunk)

                # Send chunk in Twilio-sized pieces (1280 bytes each)
                for i in range(0, len(mulaw_chunk), 1280):
                    # Check for barge-in interruption before each chunk
                    if self.interrupted or self._tts_cancelled:
                        print(f"[{self.call_sid}] [BARGE-IN] Audio chunk send stopped")
                        break

                    chunk = mulaw_chunk[i:i + 1280]
                    if len(chunk) < 160:
                        chunk = chunk + b'\xff' * (160 - len(chunk))

                    msg = {
                        "event": "media",
                        "streamSid": self.stream_sid,
                        "media": {"payload": base64.b64encode(chunk).decode("utf-8")}
                    }

                    try:
                        await self.ws.send_text(json.dumps(msg))
                        chunks_sent += 1

                        # Yield frequently for barge-in detection (every 5 chunks ~160ms)
                        if chunks_sent % 5 == 0:
                            await asyncio.sleep(0.001)
                    except Exception as send_err:
                        print(f"[{self.call_sid}] [ERROR] Stream send error: {send_err}")
                        self.ws_connected = False
                        break

            total_time = (time.time() - start_time) * 1000
            ttfb = (first_chunk_time - start_time) * 1000 if first_chunk_time else 0

            print(f"[{self.call_sid}] Streaming complete: {total_bytes} bytes, {chunks_sent} chunks")
            print(f"[{self.call_sid}] TTFB: {ttfb:.0f}ms, Total: {total_time:.0f}ms")

            return (total_bytes, ttfb)

        except Exception as e:
            # Log error but don't crash the call
            print(f"[{self.call_sid}] [ERROR] TTS streaming failed: {type(e).__name__}: {e}")
            logger.error(f"[{self.call_sid}] TTS streaming error: {e}")
            
            # Attempt to track error for analytics
            try:
                if hasattr(self, 'processor') and hasattr(self.processor, 'analytics'):
                    import asyncio
                    asyncio.create_task(
                        self.processor.analytics.save_error("tts_streaming_error", str(e))
                    )
            except Exception:
                pass  # Don't let analytics tracking crash the call
            
            # Return zeros - call continues without audio for this turn
            print(f"[{self.call_sid}] [WARN] Continuing call without audio for this response")
            return (0, 0)
    
    async def send_opening(self, text: str):
        """Send opening message with barge-in support and streaming TTS"""
        if self._closed:
            return

        try:
            self.processing = True
            self.bot_speaking = True
            self._clear_buffer()

            # PRE-INITIALIZE STREAMING STT while opening plays
            # This ensures STT is ready BEFORE customer starts speaking
            if self.use_streaming_stt and not self.streaming_stt:
                print(f"[{self.call_sid}] Pre-initializing streaming STT during opening...")
                self._stt_initializing = True
                try:
                    await self._init_streaming_stt()
                    print(f"[{self.call_sid}] STT pre-initialized and ready")
                except Exception as e:
                    print(f"[{self.call_sid}] [WARN] STT pre-init failed: {e}")
                finally:
                    self._stt_initializing = False

            # Use streaming TTS if available for faster first audio
            if self.processor.supports_streaming_tts():
                print(f"[{self.call_sid}] Opening with STREAMING TTS")
                total_bytes, ttfb = await self._send_audio_streaming(text)
                audio_duration = total_bytes / 8000  # ulaw is 8kHz
                print(f"[{self.call_sid}] Opening TTFB: {ttfb:.0f}ms")
            else:
                audio_bytes = await self.processor.synthesize_speech(text)
                self._write_bot_audio(audio_bytes)
                await self._send_audio_chunks(audio_bytes)
                audio_duration = len(audio_bytes) / 16000

            await self.processor.save_message("bot", text)
            await self.processor.add_to_history("assistant", text)

            # Emit live transcript for opening message
            if LIVE_TRANSCRIPTION_AVAILABLE:
                try:
                    live_mgr = get_live_manager()
                    await live_mgr.add_transcript(self.call_sid, "bot", text)
                except Exception as e:
                    logger.debug(f"Live transcript emit error: {e}")

            # Only wait if NOT interrupted by barge-in
            if not self.interrupted:
                await asyncio.sleep(audio_duration + 0.5)
                self._clear_buffer()
                self.bot_speaking = False
                self.processing = False
                print(f"[{self.call_sid}] Ready for customer")
            else:
                # Barge-in during opening - customer wants to talk
                self.bot_speaking = False
                self.processing = False
                print(f"[{self.call_sid}] Barge-in during opening: Listening to customer")
        except Exception as e:
            self.bot_speaking = False
            self.processing = False
            self.interrupted = False
            logger.error(f"Opening error: {e}")

    async def hangup_call(self):
        """Hangup the call via Twilio API with safe close handling"""
        if self._closed:
            print(f"[{self.call_sid}] [WARN] hangup_call: Already closed, skipping")
            return

        # Mark as closing to prevent concurrent hangups
        self._closed = True
        self.is_active = False
        self.bot_speaking = False
        self.processing = False
        print(f"[{self.call_sid}] Hanging up call...")

        # Twilio API call to end call
        try:
            from twilio.rest import Client
            sid = os.environ.get("TWILIO_ACCOUNT_SID")
            token = os.environ.get("TWILIO_AUTH_TOKEN")
            if sid and token:
                print(f"[{self.call_sid}] Calling Twilio API to end call...")
                Client(sid, token).calls(self.call_sid).update(status="completed")
                print(f"[{self.call_sid}] Twilio call marked as completed")
            else:
                print(f"[{self.call_sid}] [WARN] Missing Twilio credentials")
        except Exception as e:
            logger.error(f"[{self.call_sid}] Twilio hangup error: {e}")

        # Close WebSocket
        try:
            if self.ws_connected:
                await self.ws.close()
                print(f"[{self.call_sid}] WebSocket closed")
        except Exception as e:
            logger.debug(f"[{self.call_sid}] WebSocket close error: {e}")

        # Clean up resources (skip _closed check since we already set it)
        await self._cleanup_resources()

    async def close(self):
        """Clean up resources - public interface"""
        if self._closed:
            return

        self._closed = True
        self.is_active = False
        self.ws_connected = False
        self.bot_speaking = False
        self.processing = False

        # Notify live transcription manager that call ended
        if LIVE_TRANSCRIPTION_AVAILABLE:
            try:
                live_mgr = get_live_manager()
                outcome = None
                if hasattr(self.processor, 'agent') and hasattr(self.processor.agent, 'call_outcome'):
                    outcome = self.processor.agent.call_outcome
                live_mgr.end_call(self.call_sid, outcome)
            except Exception as e:
                print(f"[{self.call_sid}] [WARN] Failed to end live transcription: {e}")

        await self._cleanup_resources()

    async def _cleanup_resources(self):
        """Internal resource cleanup (called by both close and hangup_call)"""
        
        # Close WAV files safely
        if self.customer_wav:
            try:
                self.customer_wav.close()
            except Exception:
                pass
            self.customer_wav = None
        
        if self.bot_wav:
            try:
                self.bot_wav.close()
            except Exception:
                pass
            self.bot_wav = None
        
        # Close processor
        if hasattr(self.processor, 'close'):
            try:
                self.processor.close()
            except Exception:
                pass

        # Close streaming STT
        if self.streaming_stt:
            try:
                await self._stop_streaming_stt()
            except Exception:
                pass

        # Clear STT init buffer
        if hasattr(self, '_stt_init_buffer'):
            self._stt_init_buffer.clear()

        # Print final latency summary
        self._print_latency_summary()

        print(f"[{self.call_sid}] Session closed")

    def _print_latency_summary(self):
        """Print final latency statistics for the call with dynamic provider labels"""
        stats = self.latency_stats
        if stats["turns"] == 0:
            print(f"[{self.call_sid}] No latency data (no conversation turns)")
            return

        def avg(lst): return sum(lst) / len(lst) if lst else 0
        def min_val(lst): return min(lst) if lst else 0
        def max_val(lst): return max(lst) if lst else 0

        # Build dynamic labels with padding for alignment
        stt_row = f"STT ({self.stt_label})".ljust(15)
        llm_row = f"LLM ({self.llm_label})".ljust(15)
        tts_row = f"TTS ({self.tts_label})".ljust(15)

        print(f"\n{'='*60}")
        print(f"[{self.call_sid}] FINAL LATENCY SUMMARY")
        print(f"{'='*60}")
        print(f"  Total Turns: {stats['turns']}")
        print(f"  Providers: STT={self.stt_label}, LLM={self.llm_label}, TTS={self.tts_label}")
        print(f"")
        print(f"  Component       │    Avg    │    Min    │    Max")
        print(f"  ────────────────┼───────────┼───────────┼───────────")
        print(f"  {stt_row} │ {avg(stats['stt']):>7.0f}ms │ {min_val(stats['stt']):>7.0f}ms │ {max_val(stats['stt']):>7.0f}ms")
        print(f"  {llm_row} │ {avg(stats['llm']):>7.0f}ms │ {min_val(stats['llm']):>7.0f}ms │ {max_val(stats['llm']):>7.0f}ms")
        print(f"  {tts_row} │ {avg(stats['tts']):>7.0f}ms │ {min_val(stats['tts']):>7.0f}ms │ {max_val(stats['tts']):>7.0f}ms")
        print(f"  ────────────────┼───────────┼───────────┼───────────")
        print(f"  TOTAL           │ {avg(stats['total']):>7.0f}ms │ {min_val(stats['total']):>7.0f}ms │ {max_val(stats['total']):>7.0f}ms")
        print(f"                  │  ({avg(stats['total'])/1000:.2f}s) │  ({min_val(stats['total'])/1000:.2f}s) │  ({max_val(stats['total'])/1000:.2f}s)")
        print(f"{'='*60}\n")

    async def _send_audio_with_streaming_llm(self, text: str) -> tuple:
        """
        OPTIMIZED: Send audio with LLM+TTS parallelization.
        
        Starts TTS as soon as first LLM chunks arrive.
        Returns: (total_bytes, first_chunk_latency_ms)
        """
        import audioop

        if not self.ws_connected or self._closed:
            return (0, 0)

        self.interrupted = False

        start_time = time.time()
        first_chunk_time = None
        total_bytes = 0
        chunks_sent = 0

        print(f"[{self.call_sid}] STREAMING (LLM+TTS): '{text[:50]}...'")

        try:
            # If processor has TTS streaming, use it
            if self.processor.supports_streaming_tts():
                for audio_chunk in self.processor.synthesize_speech_stream(text):
                    if self.interrupted or not self.ws_connected or self._closed:
                        break

                    if not audio_chunk:
                        continue

                    if first_chunk_time is None:
                        first_chunk_time = time.time()
                        ttfb = (first_chunk_time - start_time) * 1000
                        print(f"[{self.call_sid}] TTS TTFB: {ttfb:.0f}ms (first audio)")

                    total_bytes += len(audio_chunk)

                    # Convert and send
                    if self.audio_format == "ulaw":
                        mulaw_chunk = audio_chunk
                    else:
                        mulaw_chunk = audioop.lin2ulaw(audio_chunk, 2)

                    self._write_bot_audio(audio_chunk)

                    for i in range(0, len(mulaw_chunk), 1280):
                        if self.interrupted:
                            break

                        chunk = mulaw_chunk[i:i + 1280]
                        if len(chunk) < 160:
                            chunk = chunk + b'\xff' * (160 - len(chunk))

                        msg = {
                            "event": "media",
                            "streamSid": self.stream_sid,
                            "media": {"payload": base64.b64encode(chunk).decode("utf-8")}
                        }

                        await self.ws.send_text(json.dumps(msg))
                        chunks_sent += 1

                        if chunks_sent % 10 == 0:
                            await asyncio.sleep(0.001)

                ttfb = (first_chunk_time - start_time) * 1000 if first_chunk_time else 0
                return (total_bytes, ttfb)
            
            else:
                # Fallback to regular synthesis
                audio_bytes = await self.processor.synthesize_speech(text)
                self._write_bot_audio(audio_bytes)
                await self._send_audio_chunks(audio_bytes)
                return (len(audio_bytes), 0)

        except Exception as e:
            logger.error(f"[{self.call_sid}] Streaming audio error: {e}")
            return (0, 0)


class SessionManager:
    """Manage multiple concurrent call sessions"""
    
    def __init__(self):
        self._sessions = {}
    
    def add(self, session: CallSession):
        """Add a session"""
        self._sessions[session.stream_sid] = session
    
    def remove(self, stream_sid: str):
        """Remove a session by stream_sid"""
        if stream_sid in self._sessions:
            self._sessions.pop(stream_sid)
    
    def get(self, stream_sid: str) -> Optional[CallSession]:
        """Get a session by stream_sid"""
        return self._sessions.get(stream_sid)
    
    def count(self) -> int:
        """Get number of active sessions"""
        return len(self._sessions)
    
    def get_all(self) -> list:
        """Get all active sessions"""
        return list(self._sessions.values())
    
    async def close_all(self):
        """Close all sessions"""
        for session in list(self._sessions.values()):
            try:
                await session.close()
            except Exception:
                pass
        self._sessions.clear()