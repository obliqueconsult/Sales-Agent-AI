# services/call_processor.py - DYNAMIC SCRIPT SUPPORT
"""
Call Processor - Core call processing logic with dynamic script support.

REFACTORED v3.0:
- Configuration correctness: TTS_OUTPUT_LANGUAGE, TTS_OUTPUT_VOICE honored for Google TTS
- STT provider selection: elevenlabs > google_streaming > deepgram
- Debug logging controlled by DEBUG_STT env var (defaults to current verbosity)
- Centralized voice/language configuration helpers
- Safe stage handling (enum or string)
"""

import os
import json
import logging
from typing import Optional, Dict
from datetime import datetime
import asyncio
from services.tts_service import TTSService

# Unified STT service with Deepgram support for faster transcription
try:
    from services.deepgram_service import STTService
    DEEPGRAM_AVAILABLE = True
except ImportError:
    DEEPGRAM_AVAILABLE = False
except Exception:
    DEEPGRAM_AVAILABLE = False

# Google Cloud STT Streaming for ultra-low latency
try:
    from services.google_stt_streaming import GoogleSTTService
    GOOGLE_STT_AVAILABLE = True
except ImportError:
    GOOGLE_STT_AVAILABLE = False

from services.conversation_agent import ConversationAgentFactory, DynamicCallAgent, CallType
from services.call_analytics import CallAnalytics
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("call_processor")

# Debug flag for verbose STT logging (defaults to True for backward compat)
DEBUG_STT = os.getenv("DEBUG_STT", "true").lower() == "true"


class CallProcessor:
    """
    Core call processing logic
    NOW SUPPORTS: Dynamic scripts with voice/language configuration
    """

    def __init__(self, call_type: CallType = CallType.OUTBOUND,
                 agent_config: Dict = None,
                 call_sid: str = None,
                 script_path: str = None,
                 script: Dict = None,
                 customer_name: str = None,
                 customer_phone: str = None):
        """
        Initialize CallProcessor

        Args:
            call_type: OUTBOUND or INBOUND
            agent_config: Old-style config (backwards compatible)
            call_sid: Unique call identifier
            script_path: Path to JSON script file (NEW)
            script: Pre-loaded script dict (NEW)
            customer_name: Customer name (NEW)
            customer_phone: Customer phone (NEW)
        """
        self.call_type = call_type
        self.call_sid = call_sid or f"call_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"

        # Callback for real-time sentiment updates (set from app.py)
        self.on_sentiment_update = None

        # =====================================================================
        # LOAD SCRIPT
        # =====================================================================

        self.scripts_dir = None  # Track scripts directory for language switching
        if script:
            self.script = script
        elif script_path:
            self.script = self._load_script(script_path)
            self.scripts_dir = os.path.dirname(os.path.abspath(script_path))
        elif agent_config:
            self.script = None
        else:
            default_path = os.getenv("DEFAULT_SCRIPT_PATH", "scripts/english_sales.json")
            if os.path.exists(default_path):
                self.script = self._load_script(default_path)
                self.scripts_dir = os.path.dirname(os.path.abspath(default_path))
            else:
                self.script = None

        # =====================================================================
        # CREATE AGENT
        # =====================================================================

        if self.script:
            customer_info = {
                "name": customer_name or agent_config.get("customer_name", "Customer") if agent_config else "Customer",
                "phone": customer_phone or agent_config.get("customer_phone", "") if agent_config else "",
                "call_sid": self.call_sid  # Pass call_sid for structured logging
            }
            self.agent = ConversationAgentFactory.create_from_script(self.script, customer_info, self.scripts_dir)
            logger.info(f"Using dynamic script: {self.script.get('script_id', 'unknown')}")
        else:
            self.agent = ConversationAgentFactory.create_agent(call_type, agent_config)
            logger.info("Using old-style config")

        self.agent_config = agent_config or {}

        # =====================================================================
        # INITIALIZE SERVICES WITH SCRIPT CONFIG
        # =====================================================================

        # Get language config from script or defaults
        self.language = self._get_language()
        self.language_code = self._get_language_code()

        # Initialize STT - Priority: Google Streaming > Deepgram > Whisper
        self._init_stt()

        # Initialize TTS with voice from script
        self.tts = self._init_tts()

        self.audio_format = self.tts.get_format()
        self.conversation_history = []

        # Analytics layer
        self.analytics = CallAnalytics(self.call_sid)

        # Create call in DB
        import asyncio
        asyncio.create_task(
            self.analytics.create_call(
                call_type=call_type.value,
                script_id=self._get_script_id(),
                customer_phone=customer_phone or (agent_config.get("customer_phone") if agent_config else None),
                customer_name=customer_name or (agent_config.get("customer_name") if agent_config else None)
            )
        )

        logger.info(f"CallProcessor initialized: {self.call_sid}")
        logger.info(f"Language: {self.language} ({self.language_code})")
        logger.info(f"STT Provider: {self.stt_provider} (deepgram={self.use_deepgram}, google={self.use_google_streaming}, elevenlabs={self.use_elevenlabs})")
        logger.info(f"Voice ID: {self._get_voice_id()}")

    def _init_stt(self):
        """
        Initialize STT service with proper provider detection.

        Priority: elevenlabs > google_streaming > deepgram

        After initialization, the following attributes reflect the ACTUAL provider:
        - self.stt_provider: string name of active provider
        - self.use_deepgram: True only if Deepgram is actually active
        - self.use_google_streaming: True only if Google Streaming is actually active
        - self.use_elevenlabs: True only if ElevenLabs streaming is active
        """
        requested_provider = os.getenv("STT_PROVIDER", "deepgram").lower()

        # Initialize flags - will be set based on actual provider
        self.use_deepgram = False
        self.use_google_streaming = False
        self.use_elevenlabs = False
        self.stt_provider = None
        self.stt = None

        if DEBUG_STT:
            logger.debug(f"STT requested: {requested_provider}, DEEPGRAM_AVAILABLE={DEEPGRAM_AVAILABLE}, GOOGLE_STT_AVAILABLE={GOOGLE_STT_AVAILABLE}")

        # ElevenLabs STT uses streaming only (handled by call_session.py)
        # No batch fallback needed - streaming handles all transcription
        if requested_provider == "elevenlabs":
            self.use_elevenlabs = True
            self.stt_provider = "elevenlabs"
            self.stt = None  # No batch STT needed - streaming handles it
            logger.info("STT active: ElevenLabs WebSocket streaming (handled by call_session)")
            return

        # Try Google Streaming first (if requested and available)
        if requested_provider == "google_streaming" and GOOGLE_STT_AVAILABLE:
            try:
                self.stt = GoogleSTTService(language=self.language_code)
                self.use_google_streaming = True
                self.stt_provider = "google_streaming"
                logger.info("STT active: Google Cloud Streaming")
                return
            except Exception as e:
                logger.warning(f"Google STT init failed: {e}, trying fallback")

        # Try Deepgram (if requested and available)
        if requested_provider == "deepgram" and DEEPGRAM_AVAILABLE:
            try:
                self.stt = STTService()
                # Check ACTUAL provider after init (STTService may have fallen back to Whisper)
                actual_provider = self.stt.get_provider() if hasattr(self.stt, 'get_provider') else "unknown"

                if actual_provider == "deepgram":
                    self.use_deepgram = True
                    self.stt_provider = "deepgram"
                    logger.info("STT active: Deepgram (ultra-fast)")
                    return
                else:
                    # STTService fell back to Whisper internally
                    self.stt_provider = actual_provider
                    logger.info(f"STT active: {actual_provider} (Deepgram fallback)")
                    return
            except Exception as e:
                logger.warning(f"Deepgram/STTService init failed: {e}")

        # No fallback available - raise error if no provider initialized
        if self.stt is None and not self.use_elevenlabs:
            logger.error(f"STT initialization failed for provider '{requested_provider}'. No fallback available.")
            raise RuntimeError(f"STT provider '{requested_provider}' failed to initialize. Check your configuration.")

    def _load_script(self, script_path: str) -> Dict:
        """Load script from JSON file"""
        try:
            with open(script_path, 'r', encoding='utf-8') as f:
                script = json.load(f)
            logger.info(f"Loaded script: {script_path}")
            return script
        except Exception as e:
            logger.error(f"Failed to load script {script_path}: {e}")
            return None

    def _get_script_id(self) -> str:
        """Get script ID for tracking"""
        if self.script:
            return self.script.get("script_id", "dynamic")
        return self.agent_config.get("agent_name", "unknown") if self.agent_config else "unknown"

    # =========================================================================
    # LANGUAGE CONFIGURATION
    # =========================================================================

    def _get_language(self) -> str:
        """Get language name from script or agent"""
        if hasattr(self.agent, 'get_language_name'):
            return self.agent.get_language_name()
        return "english"

    def _get_language_code(self) -> str:
        """Get language code from script or agent"""
        if hasattr(self.agent, 'get_language_code'):
            return self.agent.get_language_code()
        return "en"

    def get_language_code(self) -> str:
        """Public accessor for language code (used by call_session)"""
        return self.language_code

    # =========================================================================
    # VOICE CONFIGURATION
    # =========================================================================

    def _get_voice_id(self) -> str:
        """Get voice ID from script or default"""
        if hasattr(self.agent, 'get_voice_id'):
            return self.agent.get_voice_id()
        return os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")

    def _get_voice_provider(self) -> str:
        """Get voice provider from script or env"""
        if hasattr(self.agent, 'get_voice_provider'):
            provider = self.agent.get_voice_provider()
            if DEBUG_STT:
                logger.debug(f"TTS Provider from script: {provider}")
            return provider
        provider = os.getenv("TTS_PROVIDER", "deepgram")
        if DEBUG_STT:
            logger.debug(f"TTS Provider from env: {provider}")
        return provider

    def _get_voice_settings(self) -> Dict:
        """Get voice settings from script"""
        if hasattr(self.agent, 'get_voice_settings'):
            return self.agent.get_voice_settings()
        return {"stability": 0.5, "similarity_boost": 0.75}

    def _init_tts(self) -> TTSService:
        """Initialize TTS with script configuration and env var overrides"""
        provider = self._get_voice_provider()

        if provider.lower() == "elevenlabs":
            voice_id = self._get_voice_id()
            voice_settings = self._get_voice_settings()

            model = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

            # eleven_v3 doesn't support ulaw_8000 output
            if model == "eleven_v3":
                logger.warning(f"Model {model} may not support ulaw_8000, using eleven_turbo_v2_5")
                model = "eleven_turbo_v2_5"

            if DEBUG_STT:
                logger.debug(f"ElevenLabs TTS: voice_id={voice_id}, model={model}")

            return TTSService(
                provider="elevenlabs",
                voice_id=voice_id,
                model=model,
                expressive=False,
                stability=voice_settings.get("stability", 0.5),
                similarity_boost=voice_settings.get("similarity_boost", 0.75)
            )
        elif provider.lower() == "deepgram":
            # Deepgram Aura TTS - fast, natural voices
            # Use Deepgram for all languages (it can handle multilingual text)
            voice = os.getenv("DEEPGRAM_TTS_VOICE", "aura-asteria-en")
            if DEBUG_STT:
                logger.debug(f"Deepgram TTS: voice={voice}, language={self.language_code}")

            return TTSService(
                provider="deepgram",
                voice=voice
            )
        else:
            # Google TTS - check env vars first, then use language from script
            env_lang = os.getenv("TTS_OUTPUT_LANGUAGE")
            env_voice = os.getenv("TTS_OUTPUT_VOICE")

            if env_lang and env_voice:
                # Use explicit env var configuration
                lang = env_lang
                voice = env_voice
                if DEBUG_STT:
                    logger.debug(f"Google TTS from env: lang={lang}, voice={voice}")
            else:
                # Fall back to language-based voice map
                lang_code = self.language_code

                voice_map = {
                    "en": ("en-US", "en-US-Chirp3-HD-Charon"),
                    "ar": ("ar-XA", "ar-XA-Chirp3-HD-Charon"),
                    "ur": ("ur-IN", "ur-IN-Chirp3-HD-Charon"),
                }

                lang, voice = voice_map.get(lang_code, ("en-US", "en-US-Chirp3-HD-Charon"))
                if DEBUG_STT:
                    logger.debug(f"Google TTS from map: lang={lang}, voice={voice}")

            return TTSService(
                provider="google",
                lang=lang,
                voice=voice,
                sample_rate=8000
            )

    # =========================================================================
    # TRANSCRIPTION CONFIGURATION
    # =========================================================================

    def _get_transcription_language(self) -> str:
        """Get transcription language hint"""
        if hasattr(self.agent, 'get_transcription_language'):
            return self.agent.get_transcription_language()
        return self.language_code

    # =========================================================================
    # AUDIO PROCESSING
    # =========================================================================

    async def process_audio(self, audio_bytes: bytes, language: str = None) -> str:
        """
        STT: Convert audio to text (transcription in source language).

        This method transcribes audio and returns text in the SAME language
        as the audio. It does NOT translate to English.
        """
        import asyncio

        if language is None:
            language = self._get_transcription_language()

        duration_seconds = len(audio_bytes) / (8000 * 2)  # 8kHz, 16-bit

        # Transcribe based on actual active provider
        if self.use_elevenlabs:
            # ElevenLabs STT is handled via streaming in call_session.py
            # This method should not be called for ElevenLabs
            logger.warning("process_audio called but ElevenLabs STT uses streaming - returning empty")
            return ""
        elif self.use_google_streaming:
            transcript = await self.stt.transcribe_async(audio_bytes, language)
        elif self.use_deepgram:
            # STTService.transcribe() is async
            transcript = await self.stt.transcribe(audio_bytes, language)
        else:
            # No STT provider available
            logger.error("No STT provider available for transcription")
            return ""

        self.analytics.track_whisper_cost(duration_seconds)
        return transcript

    async def translate_audio_to_english(self, audio_bytes: bytes, source_language: str = None) -> str:
        """
        Translate audio to English text.

        This is the explicit translation path - use when you need English output
        regardless of source language.
        """
        import asyncio

        if source_language is None:
            source_language = self._get_transcription_language()

        duration_seconds = len(audio_bytes) / (8000 * 2)

        if self.use_elevenlabs:
            # ElevenLabs STT is handled via streaming in call_session.py
            # This method should not be called for ElevenLabs
            logger.warning("translate_audio_to_english called but ElevenLabs STT uses streaming - returning empty")
            return ""
        elif self.use_google_streaming:
            # Google STT doesn't translate, just transcribe
            english_text = await self.stt.transcribe_async(audio_bytes, source_language)
        elif self.use_deepgram:
            # STTService has translate_to_english
            if hasattr(self.stt, 'translate_to_english'):
                english_text = await self.stt.translate_to_english(audio_bytes, source_language)
            else:
                english_text = await self.stt.transcribe(audio_bytes, source_language)
        else:
            # No STT provider available
            logger.error("No STT provider available for translation")
            return ""

        self.analytics.track_whisper_cost(duration_seconds)
        return english_text

    async def add_to_history(self, role: str, content: str) -> None:
        """Add message to conversation history"""
        self.conversation_history.append({
            "role": role,
            "content": content
        })
        if DEBUG_STT:
            logger.debug(f"History size: {len(self.conversation_history)} messages")

    # services/call_processor.py
    """
    PATCH 3: Modify CallProcessor to start TTS early with streaming

    REPLACE the get_agent_response method (around line 250):
    """

    async def get_agent_response(self, user_text: str) -> str:
        """Get agent response with analytics tracking and EARLY TTS START"""
        # Get current stage before response (handle enum or string safely)
        old_stage = self._get_stage_string()

        # ==================================================================
        # STREAMING LLM: Get response with early chunks
        # ==================================================================
        response = await self.agent.get_response(user_text, self.conversation_history)
        
        # Check if agent has early chunks available (from streaming)
        early_chunks = getattr(self.agent, '_last_early_chunks', None)
        
        # If we have early chunks and TTS supports streaming, start TTS early
        if early_chunks and len(early_chunks) > 0 and self.supports_streaming_tts():
            early_text = "".join(early_chunks)
            
            # Pre-warm TTS with first chunk (don't wait for it)
            # This happens in parallel with LLM finishing
            if len(early_text.strip()) > 10:  # At least 10 chars
                asyncio.create_task(self._prewarm_tts(early_text))
        
        # Clear early chunks after use
        if hasattr(self.agent, '_last_early_chunks'):
            self.agent._last_early_chunks = None

        # Emit sentiment update if callback is set
        if self.on_sentiment_update and hasattr(self.agent, 'get_sentiment_data'):
            sentiment_data = self.agent.get_sentiment_data()
            sentiment_data['call_sid'] = self.call_sid
            sentiment_data['customer_text'] = user_text[:100]
            sentiment_data['stage'] = self._get_stage_string()
            await self.on_sentiment_update(sentiment_data)

        # Get stage after response
        new_stage = self._get_stage_string()

        # Track stage change
        if old_stage and new_stage and old_stage != new_stage:
            await self.analytics.save_stage_change(old_stage, new_stage)

        # Estimate GPT cost
        input_tokens = len(user_text.split()) * 1.3
        output_tokens = len(response.split()) * 1.3
        self.analytics.track_gpt_cost(int(input_tokens), int(output_tokens))

        return response

    async def get_agent_response_streaming(self, user_text: str, interruption_context: dict = None):
        """
        STREAMING VERSION: Get agent response with text chunks yielded as generated.

        This enables parallel LLM → TTS streaming for lower latency.

        Args:
            user_text: The user's input text
            interruption_context: Optional dict with 'text_spoken'/'text_remaining' if customer interrupted

        Yields:
            Text chunks (strings) as they become available from LLM.
            For script-based responses, yields full text immediately.
            For LLM-generated responses, yields tokens as they stream.
        """
        # Get current stage before response
        old_stage = self._get_stage_string()

        # Check if agent supports streaming
        if hasattr(self.agent, 'get_response_streaming'):
            # Use streaming response
            full_response_parts = []

            async for chunk in self.agent.get_response_streaming(user_text, self.conversation_history, interruption_context):
                full_response_parts.append(chunk)
                yield chunk

            full_response = "".join(full_response_parts)
        else:
            # Fallback to non-streaming (yield all at once)
            full_response = await self.agent.get_response(user_text, self.conversation_history)
            yield full_response

        # Emit sentiment update if callback is set
        if self.on_sentiment_update and hasattr(self.agent, 'get_sentiment_data'):
            sentiment_data = self.agent.get_sentiment_data()
            sentiment_data['call_sid'] = self.call_sid
            sentiment_data['customer_text'] = user_text[:100]
            sentiment_data['stage'] = self._get_stage_string()
            await self.on_sentiment_update(sentiment_data)

        # Get stage after response
        new_stage = self._get_stage_string()

        # Track stage change
        if old_stage and new_stage and old_stage != new_stage:
            await self.analytics.save_stage_change(old_stage, new_stage)

        # Estimate GPT cost
        input_tokens = len(user_text.split()) * 1.3
        output_tokens = len(full_response.split()) * 1.3
        self.analytics.track_gpt_cost(int(input_tokens), int(output_tokens))

    def supports_streaming_response(self) -> bool:
        """Check if agent supports streaming response generation"""
        return hasattr(self.agent, 'get_response_streaming')

    async def _prewarm_tts(self, early_text: str):
        """
        Pre-warm TTS engine with early text chunks.
        
        This starts TTS processing while LLM is still generating,
        reducing perceived latency by ~200-500ms.
        """
        try:
            # Check language switch
            self._check_language_switch()
            
            # Start TTS synthesis in background
            # We don't use the result, just warm up the connection
            _ = self.tts.synthesize(early_text)
            
            logger.debug(f"[{self.call_sid}] TTS pre-warmed with: '{early_text[:30]}...'")
            
        except Exception as e:
            # Don't fail if pre-warming fails
            logger.debug(f"[{self.call_sid}] TTS pre-warm skipped: {e}")

    def _get_stage_string(self) -> Optional[str]:
        """Safely get current stage as string (handles enum or string)"""
        if not hasattr(self.agent, 'current_stage'):
            return None
        stage = self.agent.current_stage
        if stage is None:
            return None
        if hasattr(stage, 'value'):
            return stage.value
        return str(stage)

    def _check_language_switch(self):
        """Check if agent language was switched and reinitialize TTS if needed"""
        if hasattr(self.agent, 'language_switched') and self.agent.language_switched:
            new_lang = self.agent.get_language_code()
            old_lang = self.language_code

            if new_lang != old_lang:
                logger.info(f"Language switched {old_lang} -> {new_lang}, reinitializing TTS")
                self.language_code = new_lang
                self.language = self.agent.get_language_name()
                self.tts = self._init_tts()

            self.agent.language_switched = False

    async def synthesize_speech(self, text: str) -> bytes:
        """TTS: Convert text to audio with cost tracking"""
        self._check_language_switch()

        try:
            audio_bytes = self.tts.synthesize(text)
            self.analytics.track_tts_cost(len(text))
            if DEBUG_STT:
                logger.debug(f"Generated {len(audio_bytes)} bytes audio")
            return audio_bytes

        except Exception as e:
            logger.error(f"TTS synthesis error: {e}")
            await self.analytics.save_error("tts_error", str(e))
            raise

    def synthesize_speech_stream(self, text: str):
        """
        TTS STREAMING: Generate audio chunks as they become available

        Yields: audio chunks (bytes) ready for Twilio

        Benefit: First audio chunk in ~150-200ms vs ~600-800ms for full synthesis
        """
        # Check for language switch before streaming (same as non-streaming path)
        self._check_language_switch()

        try:
            self.analytics.track_tts_cost(len(text))

            if hasattr(self.tts, 'synthesize_stream'):
                for chunk in self.tts.synthesize_stream(text):
                    yield chunk
            else:
                yield self.tts.synthesize(text)

        except Exception as e:
            logger.error(f"TTS streaming error: {e}")
            raise

    def supports_streaming_tts(self) -> bool:
        """Check if TTS supports streaming"""
        return hasattr(self.tts, 'supports_streaming') and self.tts.supports_streaming()

    async def save_message(self, role: str, text: str):
        """Save message via analytics layer"""
        stage = self._get_stage_string()
        await self.analytics.save_message(role, text, stage)

    def get_opening_message(self, customer_name: str = None, customer_phone: str = None) -> str:
        """Get agent's opening message"""
        return self.agent.get_opening_message(customer_name, customer_phone)

    def get_call_summary(self) -> Dict:
        """Get call summary from agent"""
        if hasattr(self.agent, 'get_call_summary'):
            return self.agent.get_call_summary()
        return {}

    def close(self, outcome: str = None, interested: Optional[bool] = None) -> None:
        """Clean up and save via analytics"""
        import asyncio

        if outcome is None and hasattr(self.agent, 'call_outcome'):
            outcome = self.agent.call_outcome

        sentiment = None
        sentiment_score = None
        sentiment_history = None
        collected_answers = None
        final_stage = None

        if hasattr(self.agent, 'current_sentiment'):
            sentiment = self.agent.current_sentiment
        if hasattr(self.agent, 'sentiment_score'):
            sentiment_score = self.agent.sentiment_score
        if hasattr(self.agent, 'sentiment_history'):
            # Keep last 20 sentiment entries to avoid huge metadata
            sentiment_history = self.agent.sentiment_history[-20:] if self.agent.sentiment_history else []
        if hasattr(self.agent, 'collected_answers'):
            collected_answers = self.agent.collected_answers
        if hasattr(self.agent, 'current_stage'):
            final_stage = self.agent.current_stage

        asyncio.create_task(
            self.analytics.end_call(
                outcome=outcome,
                interested=interested,
                sentiment=sentiment,
                sentiment_score=sentiment_score,
                sentiment_history=sentiment_history,
                collected_answers=collected_answers,
                final_stage=final_stage
            )
        )

        # Auto-extract actions from call after saving analytics
        asyncio.create_task(self._extract_actions_from_call())

        # Auto-generate AI summary for call
        asyncio.create_task(self._generate_call_summary())

        # Record outcome for A/B testing
        asyncio.create_task(self._record_ab_outcome(outcome, interested, sentiment_score))

        try:
            if hasattr(self.tts, "shutdown"):
                self.tts.shutdown()
        except Exception as e:
            logger.debug(f"TTS shutdown failed: {e}")

        logger.info(f"CallProcessor closed: {self.call_sid}")

    async def _extract_actions_from_call(self):
        """Extract actionable items from this call and create Action Hub entries"""
        try:
            from services.action_hub import get_action_service
            service = get_action_service()
            action_ids = service.process_call(self.call_sid)
            if action_ids:
                logger.info(f"Extracted {len(action_ids)} actions from call {self.call_sid}")
            else:
                logger.debug(f"No actions extracted from call {self.call_sid}")
        except Exception as e:
            logger.error(f"Failed to extract actions from call {self.call_sid}: {e}")

    async def _generate_call_summary(self):
        """Generate AI summary for this call"""
        try:
            from services.call_summary import get_summary_service
            service = get_summary_service()
            summary = service.generate_and_save(self.call_sid)
            if summary:
                logger.info(f"Generated summary for call {self.call_sid}: {summary.interest_level} interest")
            else:
                logger.debug(f"No summary generated for call {self.call_sid}")
        except Exception as e:
            logger.error(f"Failed to generate summary for call {self.call_sid}: {e}")

    async def _record_ab_outcome(self, outcome: str, interested: Optional[bool], sentiment_score: float):
        """Record call outcome for A/B testing experiments"""
        try:
            from services.ab_testing import get_ab_service
            from app.db.db import CallDB

            service = get_ab_service()

            # Get call duration from database
            call = CallDB.get_call(self.call_sid)
            duration = call.get('duration', 0) if call else 0

            # Only record if we have a definitive interested state
            # None means outcome wasn't determined (e.g., voicemail, disconnect)
            if interested is None:
                logger.debug(f"A/B outcome skipped for {self.call_sid}: no definitive interest state")
                return

            # Record the outcome
            service.record_call_outcome(
                call_sid=self.call_sid,
                outcome=outcome or 'unknown',
                interested=interested,
                duration=duration,
                sentiment=sentiment_score
            )
            logger.debug(f"Recorded A/B outcome for call {self.call_sid}: interested={interested}")
        except Exception as e:
            # Don't fail the call if A/B recording fails
            logger.debug(f"A/B outcome recording skipped for {self.call_sid}: {e}")


# ============================================================================
# HELPER FUNCTION: Create processor from script path
# ============================================================================

def create_processor_from_script(
    script_path: str,
    call_sid: str = None,
    customer_name: str = None,
    customer_phone: str = None
) -> CallProcessor:
    """
    Convenience function to create CallProcessor from script path

    Usage:
        processor = create_processor_from_script(
            script_path="scripts/sales.json",
            customer_name="John",
            customer_phone="+1234567890"
        )
    """
    return CallProcessor(
        call_type=CallType.OUTBOUND,
        script_path=script_path,
        call_sid=call_sid,
        customer_name=customer_name,
        customer_phone=customer_phone
    )
