# services/conversation_agent.py - REFACTORED v2.0
"""
Dynamic Conversation Agent - Loads behavior from JSON scripts
Supports any language (English, Arabic, Urdu, etc.)

CHANGELOG v2.0:
- Unified decision flow: single _UserDecision object for all stage transitions
- Removed all hardcoded domain/industry text (logistics, cargo, tax, etc.)
- Generic cache with universal phrases only (bye, thanks, ok, not interested)
- Language-aware and stage-aware caching
- Closing responses now script-driven or generic
- Removed hardcoded "previous call" handling - now uses script or generic response
- Precedence-based stage transition logic:
  1) wrong_person / do_not_call
  2) explicit rejection
  3) closing signals
  4) questions
  5) qualification answers
  6) commitment (conversion stages only)
  7) fallback keywords
- Fallback path (HELPERS_AVAILABLE=False) now mirrors helper path behavior
- Structured logging via self.log with stdlib fallback
- All external interfaces preserved (class names, method signatures)
"""

import os
import json
import time
import re
import logging
import random
from typing import Dict, List, Optional, Any, Tuple, AsyncGenerator
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
from enum import Enum
from openai import AsyncAzureOpenAI

# =============================================================================
# OPTIONAL IMPORTS - Graceful fallback if not available
# =============================================================================

# Groq LLM for ultra-fast inference
try:
    from services.groq_llm import GroqLLMService
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False
    GroqLLMService = None

# Helper classes (optional)
try:
    from services.call_logger import CallLogger, get_logger, clear_logger
    from services.agent_helpers import (
        IntentClassifier, IntentType, IntentResult,
        ResponseCache, PostProcessor, PromptBuilder, StageManager
    )
    HELPERS_AVAILABLE = True
except ImportError:
    HELPERS_AVAILABLE = False

# =============================================================================
# LLM CLASSIFICATION TOGGLE
# =============================================================================
# Set to "false" to disable LLM-based intent classification (uses keyword matching only)
# This reduces latency but may miss nuanced responses
LLM_CLASSIFICATION_ENABLED = os.getenv("LLM_CLASSIFICATION_ENABLED", "true").lower() == "true"


# =============================================================================
# MULTILINGUAL PHRASES - Used for acknowledgments when returning script content
# =============================================================================
MULTILINGUAL_PHRASES = {
    "en": {
        "great": "Great!",
        "got_it": "Got it.",
        "no_problem": "No problem.",
        "understood": "Understood.",
        "thanks_helpful": "Thanks, that's helpful.",
        "just_to_confirm": "Just to confirm -",
        "is_that_yes": "is that a yes?",
    },
    "ar": {
        "great": "ممتاز!",
        "got_it": "فهمت.",
        "no_problem": "لا مشكلة.",
        "understood": "مفهوم.",
        "thanks_helpful": "شكراً، هذا مفيد.",
        "just_to_confirm": "فقط للتأكيد -",
        "is_that_yes": "هل هذا نعم؟",
    },
    "ur": {
        "great": "بہت اچھا!",
        "got_it": "سمجھ گیا۔",
        "no_problem": "کوئی مسئلہ نہیں۔",
        "understood": "سمجھ گیا۔",
        "thanks_helpful": "شکریہ، یہ مددگار ہے۔",
        "just_to_confirm": "صرف تصدیق کے لیے -",
        "is_that_yes": "کیا یہ ہاں ہے؟",
    }
}


# =============================================================================
# INTERRUPTION ACKNOWLEDGMENT PHRASES - Used when customer interrupts bot
# =============================================================================
INTERRUPTION_ACKNOWLEDGMENTS = {
    "en": ["Yes?", "Go ahead.", "Sure, what is it?", "Yes, tell me."],
    "ar": ["نعم؟", "تفضل.", "نعم، قل لي.", "أخبرني."],
    "ur": ["جی؟", "فرمائیں.", "جی ہاں، بتائیں.", "ہاں جی؟"],
}


# =============================================================================
# FALLBACK IMPLEMENTATIONS (used when helpers not available)
# =============================================================================

class _FallbackLogger:
    """Minimal structured logger when call_logger is not available"""

    def __init__(self, call_id: str = None):
        self.call_id = call_id or "unknown"
        self._logger = logging.getLogger("call_agent")

        # =====================================================================
        # FAST INTENT BYPASS (NEW)
        # =====================================================================
        self.intent_confidence_threshold = 0.85
        self.fast_response_sent = False

        self.intent_response_cache = {
            "CHANGE_LANGUAGE_URDU": "جی ہاں، میں اردو میں بات کر سکتا ہوں۔"
        }

        if not self._logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter(
                '%(asctime)s | %(levelname)s | %(message)s',
                datefmt='%H:%M:%S'
            ))
            self._logger.addHandler(handler)
            self._logger.setLevel(logging.INFO)

    def _fmt(self, event: str, data: Dict = None) -> str:
        msg = {"call_id": self.call_id[:8], "event": event}
        if data:
            msg.update(data)
        return json.dumps(msg, ensure_ascii=False)

    def stage_change(self, old: str, new: str, reason: str = None):
        self._logger.info(self._fmt("stage_change", {"old": old, "new": new, "reason": reason}))

    def intent_classified(self, text: str, intent: str, confidence: float = None):
        self._logger.info(self._fmt("intent", {"text": text[:50], "intent": intent, "conf": confidence}))

    def response_generated(self, source: str, response: str, latency_ms: int = None):
        self._logger.info(self._fmt("response", {"source": source, "text": response[:60]}))

    def cache_hit(self, key: str):
        self._logger.debug(self._fmt("cache_hit", {"key": key}))

    def cache_miss(self, key: str, reason: str = None):
        self._logger.debug(self._fmt("cache_miss", {"key": key, "reason": reason}))

    def error(self, op: str, err: str, details: Dict = None):
        self._logger.error(self._fmt("error", {"op": op, "err": str(err)}))

    def sentiment_change(self, old: str, new: str, score: float):
        self._logger.info(self._fmt("sentiment", {"old": old, "new": new, "score": round(score, 2)}))

    def language_switch(self, from_lang: str, to_lang: str):
        self._logger.info(self._fmt("lang_switch", {"from": from_lang, "to": to_lang}))

    def call_outcome(self, outcome: str, stage: str, answers: int = 0):
        self._logger.info(self._fmt("call_outcome", {"outcome": outcome, "stage": stage, "answers": answers}))

    def debug(self, msg: str, data: Dict = None):
        self._logger.debug(self._fmt("debug", {"msg": msg, **(data or {})}))

    def info(self, msg: str, data: Dict = None):
        self._logger.info(self._fmt("info", {"msg": msg, **(data or {})}))


def _get_fallback_logger(call_id: str = None) -> _FallbackLogger:
    """Factory for fallback logger"""
    return _FallbackLogger(call_id)


# =============================================================================
# UNIFIED DECISION OBJECT
# =============================================================================

@dataclass
class _UserDecision:
    """Normalized decision derived from user input - used for stage transitions"""
    intent: str = "unclear"  # commitment, answer, question, rejection, greeting, unclear
    confidence: float = 0.5
    is_question: bool = False
    is_closing_signal: bool = False
    is_wrong_person: bool = False
    is_do_not_call: bool = False
    is_rejection: bool = False
    is_hard_rejection: bool = False
    is_frustrated: bool = False
    is_commitment: bool = False
    is_positive: bool = False
    is_negative: bool = False
    is_short_response: bool = False
    is_no_challenge: bool = False
    is_identity_question: bool = False  # Customer asking "who are you?" / "what company?"
    objection_type: Optional[str] = None
    raw_text: str = ""

@dataclass
class LLMDecision:
    """
    Structured decision from LLM about how to handle user input.
    This is the PRIMARY decision maker - replaces keyword matching.
    """
    action: str = "continue"  # continue, answer_question, clarify, close_positive, close_negative, handle_objection, switch_language
    intent: str = "unclear"   # affirm, deny, answer, question, rejection, commitment, unclear, language_switch
    is_valid_answer: bool = False  # Whether response is a valid answer to current question
    needs_clarification: bool = False  # Whether we need to ask for more info
    objection_type: Optional[str] = None  # detected objection if any
    target_language: Optional[str] = None  # target language code for switch_language action (ar, en, ur)
    suggested_response: Optional[str] = None  # LLM's suggested response
    reasoning: str = ""  # Why LLM made this decision
    confidence: float = 0.5

# =============================================================================
# GENERIC RESPONSE CACHE (no domain-specific content)
# =============================================================================

class _GenericCache:
    """
    Language-aware, stage-aware cache with universal phrases only.
    No domain/industry specific content.
    """

    # Universal phrases - ONLY terminal responses (rejections, closings, wrong person)
    # DO NOT cache confirmations like "yes/sure" - they need follow-up questions
    UNIVERSAL_RESPONSES = {
        "en": {
            # Rejections (terminal - end conversation)
            "no": "No problem, take care!",
            "nope": "No problem, take care!",
            "not interested": "No problem at all. Take care!",
            "no thanks": "No problem. Have a great day!",
            "no thank you": "No problem. Have a great day!",
            "not now": "No worries, have a great day!",
            "busy": "No problem, take care!",
            "im busy": "No problem, take care!",
            # Wrong person (terminal)
            "wrong number": "Sorry about that! Have a good day.",
            "wrong person": "My apologies. Take care!",
            "not me": "Sorry about that. Take care!",
            # Closing signals (terminal)
            "bye": "Goodbye! Take care!",
            "goodbye": "Goodbye! Take care!",
            "take care": "You too! Goodbye!",
        },
        "ar": {
            # Rejections
            "لا": "لا مشكلة! مع السلامة.",
            "مش مهتم": "تمام، شكراً لوقتك!",
            "مشغول": "لا مشكلة، مع السلامة!",
            # Closing
            "مع السلامة": "مع السلامة!",
        },
        "ur": {
            # Rejections
            "نہیں": "کوئی مسئلہ نہیں! اللہ حافظ۔",
        }
    }

    # Keys that should return full responses (terminal - end conversation)
    TERMINAL_KEYS = {
        "no", "nope", "not interested", "no thanks", "no thank you", "not now",
        "busy", "im busy", "wrong number", "wrong person", "not me",
        "bye", "goodbye", "take care",
        "لا", "مش مهتم", "مشغول", "مع السلامة",
        "نہیں"
    }

    def __init__(self, language_code: str = "en", script_cache: Dict = None):
        self.language = language_code
        self.script_cache = script_cache or {}  # Optional script-provided cache

    def get(self, text: str, stage: str = None) -> Optional[str]:
        """Get cached response if available. Returns None if not cached."""
        import string

        text_clean = text.lower().strip()
        text_clean = text_clean.translate(str.maketrans('', '', string.punctuation))

        # Skip cache for qualification answers (except terminal responses)
        if stage in ["qualification", "needs_discovery"]:
            if text_clean not in self.TERMINAL_KEYS:
                return None

        # Check script-provided cache first
        if self.script_cache:
            script_lang = self.script_cache.get(self.language, {})
            if text_clean in script_lang:
                return script_lang[text_clean]

        # Check universal cache
        lang_cache = self.UNIVERSAL_RESPONSES.get(self.language, self.UNIVERSAL_RESPONSES.get("en", {}))

        # Exact match
        if text_clean in lang_cache:
            return lang_cache[text_clean]

        # Prefix match for short variations
        for key, response in lang_cache.items():
            if text_clean.startswith(key) and len(text_clean) < len(key) + 8:
                return response

        return None

    def update_language(self, lang_code: str):
        self.language = lang_code


# =============================================================================
# GENERIC POST-PROCESSOR
# =============================================================================

class _GenericPostProcessor:
    """Clean and humanize LLM responses - no domain-specific content"""

    REMOVE_PHRASES = [
        "I completely understand.",
        "Thank you for confirming,",
        "Thank you for confirming.",
        "I appreciate your time.",
        "I'm here to assist you.",
        "How can I assist you today?",
        "What's on your mind?",
        "I hear you!",
        "I hear you.",
        "Thank you for sharing that.",
        "I appreciate that.",
    ]

    REPLACEMENTS = {
        "I understand.": "Got it.",
        "I see.": "Got it.",
        "That's great to hear!": "Nice!",
        "That's wonderful!": "Great!",
        "Absolutely!": "Sure!",
        "Certainly!": "Sure!",
        "Of course!": "Sure!",
        "May I ask": "So",
        "Would you mind": "Can you",
        "I would be happy to": "I can",
        "I'd be happy to": "I can",
        "Please feel free to": "You can",
        "Is there anything else I can help you with?": "Anything else?",
    }

    def __init__(self, use_laugh_tags: bool = False):
        self.use_laugh_tags = use_laugh_tags

    def clean(self, text: str) -> str:
        if not text:
            return "No problem, take care!"

        # Handle laughter
        text = self._process_laughter(text)

        # Remove robotic phrases
        for phrase in self.REMOVE_PHRASES:
            text = text.replace(phrase, "")

        # Apply replacements
        for old, new in self.REPLACEMENTS.items():
            text = text.replace(old, new)

        # Clean up whitespace
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'\s+([.,!?])', r'\1', text)
        text = re.sub(r'^[,.\s]+', '', text)
        text = text.strip()

        if len(text) < 5:
            return "No problem, take care!"

        return text

    def _process_laughter(self, text: str) -> str:
        if self.use_laugh_tags:
            patterns = [
                (r'\b[Hh]a[Hh]a[Hh]?a?\b[!,.]?\s*', '[laughs] '),
                (r'\b[Hh]e[Hh]e[Hh]?e?\b[!,.]?\s*', '[laughs] '),
            ]
        else:
            patterns = [
                (r'\b[Hh]a[Hh]a[Hh]?a?\b[!,.]?\s*', 'Oh, '),
                (r'\b[Hh]e[Hh]e[Hh]?e?\b[!,.]?\s*', ''),
            ]

        for pattern, replacement in patterns:
            text = re.sub(pattern, replacement, text)

        return text


# =============================================================================
# ENUMS AND BASE CLASSES
# =============================================================================

class CallType(Enum):
    OUTBOUND = "outbound"
    INBOUND = "inbound"


class ConversationStage(Enum):
    """Stage enum for backwards compatibility"""
    AWAITING_IDENTITY = "AWAITING_IDENTITY"
    IDENTITY_CONFIRMED = "IDENTITY_CONFIRMED"
    AWAITING_PERMISSION = "AWAITING_PERMISSION"
    QUALIFICATION = "QUALIFICATION"
    CONVERSION = "CONVERSION"
    CLOSING = "CLOSING"


class ConversationAgent(ABC):
    @abstractmethod
    async def get_response(self, user_text: str, conversation_history: List[Dict]) -> str:
        pass


# =============================================================================
# MAIN AGENT CLASS
# =============================================================================

class DynamicCallAgent(ConversationAgent):
    """
    Fully dynamic agent that loads behavior from JSON script.
    No hardcoded messages - everything from script or generic defaults.
    Supports any language.
    """

    def __init__(self, script: Dict, customer_info: Dict = None, scripts_dir: str = None):
        """
        Initialize with a script dictionary.

        Args:
            script: The full script JSON (already loaded)
            customer_info: {"name": "...", "phone": "..."}
            scripts_dir: Directory path where script files are located (for language switching)
        """
        self.script = script
        self.customer_info = customer_info or {}
        self.scripts_dir = scripts_dir or os.path.join(os.path.dirname(__file__), "..", "scripts")

        # Extract key sections
        lang_raw = script.get("language", {"primary": "english", "code": "en"})
        if isinstance(lang_raw, str):
            self.language_config = {
                "primary": lang_raw,
                "code": {"english": "en", "arabic": "ar", "urdu": "ur"}.get(lang_raw.lower(), "en")
            }
        else:
            self.language_config = lang_raw

        self.voice_config = script.get("voice", {})
        self.transcription_config = script.get("transcription", {})
        self.agent_config = script.get("agent", {})
        self.knowledge_base = script.get("knowledge_base", {})
        self.flow = script.get("flow", {})
        self.objection_handling = script.get("objection_handling", {})
        self.general_responses = script.get("general_responses", {})
        self.llm_settings = script.get("llm_settings", {})

        # State
        self.stages = self.flow.get("stages", ["identity", "permission", "qualification", "conversion", "closing"])
        self.current_stage_index = 0
        self.current_stage = self.stages[0] if self.stages else "identity"
        self.current_question_index = 0
        self.collected_answers = {}
        self.call_outcome = None

        # Sentiment tracking
        self.current_sentiment = "neutral"
        self.sentiment_score = 0.5
        self.sentiment_history = []

        # Clarification loop prevention
        self.clarification_count = 0
        self.max_clarifications = 2  # After 2 clarifications, accept any substantive answer

        # Language switching state
        self.language_switched = False
        self.language_switch_from = None
        self.language_switch_to = None

        # Get questions from qualification or needs_discovery stage
        qual_stage = self.flow.get("qualification") or self.flow.get("needs_discovery") or {}
        self.questions = qual_stage.get("questions", [])

        # Initialize logger (with fallback) - prefer call_sid over phone
        call_id = (customer_info.get("call_sid") or
                   customer_info.get("phone") or "unknown") if customer_info else "unknown"
        if HELPERS_AVAILABLE:
            self.log = get_logger(call_id)
        else:
            self.log = _get_fallback_logger(call_id)

        # Initialize cache (with fallback)
        script_cache = script.get("response_cache", {})
        if HELPERS_AVAILABLE:
            try:
                self.response_cache = ResponseCache(
                    language_code=self.get_language_code(),
                    script_id=script.get("script_id")
                )
            except Exception:
                self.response_cache = _GenericCache(self.get_language_code(), script_cache)
        else:
            self.response_cache = _GenericCache(self.get_language_code(), script_cache)

        # Initialize post-processor (with fallback)
        use_laugh = os.getenv("TTS_USE_LAUGH_TAGS", "false").lower() == "true"
        if HELPERS_AVAILABLE:
            try:
                self.post_processor = PostProcessor(use_laugh_tags=use_laugh)
            except Exception:
                self.post_processor = _GenericPostProcessor(use_laugh_tags=use_laugh)
        else:
            self.post_processor = _GenericPostProcessor(use_laugh_tags=use_laugh)

        # Groq service cache
        self._groq_service = None

        self.log.info("Agent initialized", {
            "language": self.language_config.get('primary', 'english'),
            "stages": len(self.stages),
            "questions": len(self.questions),
            "helpers": HELPERS_AVAILABLE,
            "llm_classification": LLM_CLASSIFICATION_ENABLED
        })

        # Diagnostic: Check Groq configuration
        llm_provider = os.getenv("LLM_PROVIDER", "groq").lower()
        if llm_provider == "groq":
            groq_api_key = os.getenv("GROQ_API_KEY", "")
            groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
            print(f"🚀 Groq LLM Configuration:")
            print(f"   Provider: {llm_provider}")
            print(f"   Model: {groq_model}")
            print(f"   API Key: {'SET' if groq_api_key else 'MISSING'}")
            print(f"   Groq Available: {GROQ_AVAILABLE}")
            if not GROQ_AVAILABLE:
                print(f"   ⚠️ WARNING: Groq service not available! Check groq_llm.py import")

    # =========================================================================
    # LLM CLIENT
    # =========================================================================

    def _get_llm_client(self):
        """Get LLM client - Groq (fast) or Azure OpenAI"""
        llm_provider = os.getenv("LLM_PROVIDER", "groq").lower()

        if llm_provider == "groq":
            if not GROQ_AVAILABLE:
                self.log.error("groq_init", "GROQ_AVAILABLE=False, check imports", {"fallback": "openai"})
                print("❌ Groq requested but not available - falling back to Azure OpenAI")
            elif GroqLLMService is None:
                self.log.error("groq_init", "GroqLLMService is None", {"fallback": "openai"})
                print("❌ GroqLLMService is None - falling back to Azure OpenAI")
            else:
                # Try to initialize Groq
                if self._groq_service is None:
                    try:
                        print("🚀 Initializing Groq LLM service...")
                        self._groq_service = GroqLLMService()
                        print(f"✅ Groq LLM initialized: {self._groq_service.model}")
                    except Exception as e:
                        self.log.error("groq_init", str(e), {"fallback": "openai"})
                        print(f"❌ Groq initialization failed: {e}")
                        print("   Falling back to Azure OpenAI")
                        self._groq_service = None

                if self._groq_service:
                    return self._groq_service

        # Fallback to Azure OpenAI
        azure_key = os.getenv("AZURE_OPENAI_KEY")
        azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        
        if not azure_key or not azure_endpoint:
            print("⚠️ Azure OpenAI credentials missing!")
        
        return AsyncAzureOpenAI(
            api_key=azure_key,
            azure_endpoint=azure_endpoint,
            api_version="2025-01-01-preview"
        )

    def _is_using_groq(self) -> bool:
        """Check if currently using Groq"""
        llm_provider = os.getenv("LLM_PROVIDER", "groq").lower()
        return (llm_provider == "groq" and GROQ_AVAILABLE and
                self._groq_service is not None)

    # =========================================================================
    # LANGUAGE HELPERS
    # =========================================================================

    def get_language_code(self) -> str:
        """Get language code for TTS/STT"""
        return self.language_config.get("code", "en")

    def get_language_name(self) -> str:
        """Get language name"""
        return self.language_config.get("primary", "english")

    def _get_ack(self, key: str) -> str:
        """Get language-appropriate acknowledgment phrase"""
        lang_code = self.get_language_code()
        phrases = MULTILINGUAL_PHRASES.get(lang_code, MULTILINGUAL_PHRASES.get("en", {}))
        return phrases.get(key, MULTILINGUAL_PHRASES["en"].get(key, ""))

    # =========================================================================
    # LANGUAGE SWITCHING
    # =========================================================================

    def detect_language_switch_request(self, text: str) -> Optional[str]:
        """
        Detect if customer EXPLICITLY requests to switch language.
        Returns the requested language code or None.
        """
        text_lower = text.lower().strip()

        arabic_triggers = [
            "speak arabic", "speak in arabic", "talk arabic", "talk in arabic",
            "switch to arabic", "change to arabic", "arabic please",
            "can you switch to arabic", "could you switch to arabic",
            "تكلم عربي", "اتكلم عربي", "تحدث بالعربي", "عربي من فضلك",
            "هل يمكنك التحول إلى اللغة العربية", "التحول إلى العربية",
            "تحدث معي بالعربي", "كلمني بالعربي", "بالعربي لو سمحت"
        ]

        english_triggers = [
            "speak english", "speak in english", "talk english", "talk in english",
            "switch to english", "change to english", "english please",
            "تكلم انجليزي", "تحدث بالانجليزي"
        ]

        urdu_triggers = [
            "speak urdu", "speak in urdu", "talk urdu", "talk in urdu",
            "switch to urdu", "change to urdu", "urdu please",
            "اردو میں بات کرو", "اردو بولو"
        ]

        if any(t in text_lower for t in arabic_triggers) and self.get_language_code() != "ar":
            return "ar"
        if any(t in text_lower for t in english_triggers) and self.get_language_code() != "en":
            return "en"
        if any(t in text_lower for t in urdu_triggers) and self.get_language_code() != "ur":
            return "ur"

        return None

    def _find_script_for_language(self, target_lang_code: str) -> Optional[str]:
        """
        Find a script file for the target language.

        Tries multiple naming conventions:
        - {lang}.json (e.g., arabic.json)
        - {base}_{lang}.json (e.g., oblique_sales_arabic.json)
        """
        code_to_name = {"en": "english", "ar": "arabic", "ur": "urdu"}
        target_lang_name = code_to_name.get(target_lang_code, target_lang_code)

        if not os.path.isdir(self.scripts_dir):
            self.log.error("script_search", f"Scripts dir not found: {self.scripts_dir}")
            return None

        # Try direct language file: {language}.json
        direct_path = os.path.join(self.scripts_dir, f"{target_lang_name}.json")
        if os.path.exists(direct_path):
            return direct_path

        # Try to find script with matching base name
        current_script_id = self.script.get("script_id", "")
        if current_script_id:
            # Extract base name by removing language suffix
            for lang in ["english", "arabic", "urdu", "en", "ar", "ur"]:
                if current_script_id.endswith(f"_{lang}"):
                    base_name = current_script_id[:-len(f"_{lang}")]
                    candidate = os.path.join(self.scripts_dir, f"{base_name}_{target_lang_name}.json")
                    if os.path.exists(candidate):
                        return candidate
                    break

        # Fallback: scan directory for matching patterns
        try:
            for filename in os.listdir(self.scripts_dir):
                if filename.endswith(f"_{target_lang_name}.json") or filename == f"{target_lang_name}.json":
                    return os.path.join(self.scripts_dir, filename)
        except Exception as e:
            self.log.error("script_search", str(e))

        return None

    def _reload_script(self, new_script: Dict) -> None:
        """
        Reload agent with a new script while preserving conversation state.

        Preserves: current_stage, current_question_index, collected_answers,
                   sentiment data, call_outcome
        """
        # Preserve state
        preserved_stage = self.current_stage
        preserved_stage_index = self.current_stage_index
        preserved_question_index = self.current_question_index
        preserved_answers = self.collected_answers.copy()
        preserved_outcome = self.call_outcome
        preserved_sentiment = self.current_sentiment
        preserved_sentiment_score = self.sentiment_score
        preserved_sentiment_history = self.sentiment_history.copy() if self.sentiment_history else []

        # Update script-derived fields
        self.script = new_script

        lang_raw = new_script.get("language", {"primary": "english", "code": "en"})
        if isinstance(lang_raw, str):
            self.language_config = {
                "primary": lang_raw,
                "code": {"english": "en", "arabic": "ar", "urdu": "ur"}.get(lang_raw.lower(), "en")
            }
        else:
            self.language_config = lang_raw

        self.voice_config = new_script.get("voice", {})
        self.transcription_config = new_script.get("transcription", {})
        self.agent_config = new_script.get("agent", {})
        self.knowledge_base = new_script.get("knowledge_base", {})
        self.flow = new_script.get("flow", {})
        self.objection_handling = new_script.get("objection_handling", {})
        self.general_responses = new_script.get("general_responses", {})
        self.llm_settings = new_script.get("llm_settings", {})

        # Reload questions from new script
        qual_stage = self.flow.get("qualification") or self.flow.get("needs_discovery") or {}
        self.questions = qual_stage.get("questions", [])

        # Restore state (adjust question index if new script has fewer questions)
        self.current_stage = preserved_stage
        self.current_stage_index = preserved_stage_index
        self.current_question_index = min(preserved_question_index, len(self.questions))
        self.collected_answers = preserved_answers
        self.call_outcome = preserved_outcome
        self.current_sentiment = preserved_sentiment
        self.sentiment_score = preserved_sentiment_score
        self.sentiment_history = preserved_sentiment_history

        # Update cache language
        if hasattr(self.response_cache, 'update_language'):
            self.response_cache.update_language(self.get_language_code())

        self.log.info("script_reloaded", {
            "new_script_id": new_script.get("script_id", "unknown"),
            "language": self.get_language_name(),
            "preserved_stage": preserved_stage,
            "preserved_question_idx": preserved_question_index
        })

    def switch_language(self, new_language_code: str) -> bool:
        """Switch to a new language. Returns True if successful."""
        supported = self.language_config.get("supported", ["english"])
        code_to_name = {"en": "english", "ar": "arabic", "ur": "urdu"}

        new_language_name = code_to_name.get(new_language_code, new_language_code)

        if new_language_name not in [s.lower() for s in supported]:
            self.log.error("language_switch", f"'{new_language_name}' not supported")
            return False

        old_language = self.get_language_name()

        # Try to find and reload script for the new language
        new_script_path = self._find_script_for_language(new_language_code)
        if new_script_path:
            try:
                with open(new_script_path, 'r', encoding='utf-8') as f:
                    new_script = json.load(f)
                self._reload_script(new_script)
                self.log.info("language_script_loaded", {"path": new_script_path})
            except Exception as e:
                self.log.error("language_script_load", str(e))
                # Fall back to just updating language config
                self.language_config["primary"] = new_language_name
                self.language_config["code"] = new_language_code
                self.transcription_config["language"] = new_language_code
        else:
            # No script found, just update language config
            self.language_config["primary"] = new_language_name
            self.language_config["code"] = new_language_code
            self.transcription_config["language"] = new_language_code
            self.log.info("language_switch_no_script", {"lang": new_language_name})

        # Update cache language
        if hasattr(self.response_cache, 'update_language'):
            self.response_cache.update_language(new_language_code)

        self.language_switched = True
        self.language_switch_from = old_language
        self.language_switch_to = new_language_name

        self.log.language_switch(old_language, new_language_name)

        # Debug: confirm language_config was updated
        print(f"[DEBUG] switch_language completed: language_config['code'] = '{self.language_config.get('code')}', get_language_code() = '{self.get_language_code()}'")
        return True

    def get_language_switch_response(self, new_language: str) -> str:
        """Get appropriate response when switching languages"""
        # Check script for custom switch responses
        switch_responses = self.general_responses.get("language_switch", {})
        if new_language in switch_responses:
            return switch_responses[new_language]

        # Generic defaults
        defaults = {
            "ar": "حسناً، سأتحدث معك بالعربي.",
            "en": "Sure, I'll speak in English.",
            "ur": "جی ہاں، میں اردو میں بات کروں گا۔"
        }
        return defaults.get(new_language, defaults["en"])

    # =========================================================================
    # SENTIMENT TRACKING
    # =========================================================================

    def analyze_sentiment(self, text: str) -> Dict:
        """Analyze customer sentiment from their response"""
        text_lower = text.lower().strip()

        positive_words = [
            "yes", "sure", "okay", "great", "good", "thank", "thanks", "perfect",
            "wonderful", "excellent", "amazing", "love", "interested", "sounds good",
            "absolutely", "definitely", "please", "happy", "glad", "yeah", "yep", "cool",
            "i have", "i am", "i do"
        ]

        # Emotional negative words (not just informational "no")
        emotional_negative_words = [
            "hate", "bad", "terrible", "awful", "stop", "busy", "not interested",
            "annoying", "frustrated", "angry", "upset", "waste"
         ]
        
        # Informational negatives - these are NEUTRAL, not emotionally negative
        informational_negatives = ["no", "not", "don't", "won't", "can't", "never", "nope", "later"]

        frustrated_words = [
            "listen", "already told", "how many times", "stop calling", "remove me",
            "harassment", "annoying", "frustrated", "angry", "upset", "waste of time",
            "leave me alone", "do not call", "take me off", "enough"
        ]

        engaged_words = [
            "tell me more", "how does", "what is", "can you explain", "interesting",
            "really", "wow", "I see", "go on", "continue", "more details"
        ]

        positive_count = sum(1 for w in positive_words if w in text_lower)
        emotional_negative_count = sum(1 for w in emotional_negative_words if w in text_lower)
        informational_negative_count = sum(1 for w in informational_negatives if w in text_lower)
        frustrated_count = sum(1 for w in frustrated_words if w in text_lower)
        engaged_count = sum(1 for w in engaged_words if w in text_lower)

        old_sentiment = self.current_sentiment

        if frustrated_count > 0:
            self.current_sentiment = "frustrated"
            self.sentiment_score = max(0.0, self.sentiment_score - 0.3)
        elif emotional_negative_count > positive_count:
            # Only emotionally negative words affect sentiment
            self.current_sentiment = "negative"
            self.sentiment_score = max(0.1, self.sentiment_score - 0.15)
        elif informational_negative_count > 0 and emotional_negative_count == 0:
            # Informational negatives (no, not) are NEUTRAL, not emotionally negative
            self.current_sentiment = "neutral"
            # Small decay toward neutral, but don't penalize
            if self.sentiment_score > 0.5:
                self.sentiment_score -= 0.02

        # elif positive_count > negative_count or engaged_count > 0:
        #      self.current_sentiment = "positive"
        #      self.sentiment_score = min(1.0, self.sentiment_score + 0.1)

        else:
            self.current_sentiment = "neutral"
            if self.sentiment_score > 0.5:
                self.sentiment_score -= 0.02
            elif self.sentiment_score < 0.5:
                self.sentiment_score += 0.02

        from datetime import datetime
        self.sentiment_history.append({
            "text": text[:50],
            "sentiment": self.current_sentiment,
            "score": round(self.sentiment_score, 2),
            "timestamp": datetime.now().isoformat()
        })

        if old_sentiment != self.current_sentiment:
            self.log.sentiment_change(old_sentiment, self.current_sentiment, self.sentiment_score)

        return self.get_sentiment_data()

    def get_sentiment_data(self) -> Dict:
        """Get current sentiment data"""
        labels = {
            "positive": "Customer is engaged",
            "neutral": "Customer is listening",
            "negative": "Customer seems hesitant",
            "frustrated": "Customer is frustrated"
        }
        emojis = {"positive": "😊", "neutral": "😐", "negative": "😕", "frustrated": "😤"}

        # Fix: Label should match score, not just last sentiment word detected
        if self.sentiment_score < 0.4:
            display_sentiment = "negative"
        elif self.sentiment_score < 0.6:
            display_sentiment = "neutral"
        elif self.sentiment_score >= 0.6:
            display_sentiment = "positive"
        else:
            display_sentiment = self.current_sentiment

        return {
            "sentiment": display_sentiment,
            "score": round(self.sentiment_score, 2),
            "label": labels.get(display_sentiment, "Unknown"),
            "emoji": emojis.get(display_sentiment, "❓"),
            "history_count": len(self.sentiment_history)
        }

    # =========================================================================
    # VOICE CONFIGURATION
    # =========================================================================

    def get_voice_config(self) -> Dict:
        return self.voice_config

    def get_voice_id(self) -> str:
        return self.voice_config.get("voice_id", "21m00Tcm4TlvDq8ikWAM")

    def get_voice_provider(self) -> str:
        script_provider = self.voice_config.get("provider")
        if script_provider:
            return script_provider
        return os.getenv("TTS_PROVIDER", "deepgram")

    def get_voice_settings(self) -> Dict:
        return self.voice_config.get("settings", {"stability": 0.5, "similarity_boost": 0.75})

    def get_fallback_voice_id(self) -> str:
        return self.voice_config.get("fallback_voice_id", "21m00Tcm4TlvDq8ikWAM")

    # =========================================================================
    # TRANSCRIPTION CONFIGURATION
    # =========================================================================

    def get_transcription_config(self) -> Dict:
        return self.transcription_config

    def get_transcription_language(self) -> str:
        return self.transcription_config.get("language", self.get_language_code())

    def get_transcription_provider(self) -> str:
        return self.transcription_config.get("provider", "azure_whisper")

    def get_whisper_deployment(self) -> str:
        return self.transcription_config.get("deployment", "gpt-4o-transcribe")

    # =========================================================================
    # PLACEHOLDER REPLACEMENT
    # =========================================================================

    def _replace_placeholders(self, text: str) -> str:
        """Replace {placeholders} in text with actual values"""
        if not text:
            return text

        replacements = {
            "{customer_name}": self.customer_info.get("name", "Customer"),
            "{customer_phone}": self.customer_info.get("phone", ""),
            "{agent_name}": self.agent_config.get("name", "Assistant"),
            "{company}": self.agent_config.get("company", "Our Company"),
            "{role}": self.agent_config.get("role", "Assistant"),
        }

        for placeholder, value in replacements.items():
            text = text.replace(placeholder, str(value))

        return text

    def get_opening_message(self, customer_name: str = None, customer_phone: str = None) -> str:
        """Get opening message from script"""
        if customer_name:
            self.customer_info["name"] = customer_name
        if customer_phone:
            self.customer_info["phone"] = customer_phone

        identity_stage = self.flow.get("identity", {})
        opening = identity_stage.get("message", "Hello, am I speaking with {customer_name}?")

        return self._replace_placeholders(opening)

    # =========================================================================
    # STAGE HELPERS
    # =========================================================================

    def _get_current_stage_config(self) -> Dict:
        return self.flow.get(self.current_stage, {})

    def _get_current_question(self) -> Optional[Dict]:
        if self.current_stage in ["qualification", "needs_discovery"] and self.current_question_index < len(self.questions):
            return self.questions[self.current_question_index]
        return None

    def _get_next_stage(self) -> str:
        if self.current_stage_index < len(self.stages) - 1:
            return self.stages[self.current_stage_index + 1]
        return "closing"

    def _move_to_stage(self, new_stage: str, reason: str = None):
        """Move to a new stage with logging"""
        old_stage = self.current_stage

        if new_stage in self.stages:
            self.current_stage = new_stage
            self.current_stage_index = self.stages.index(new_stage)
            self.log.stage_change(old_stage, new_stage, reason)
        else:
            next_stage = self._get_next_stage()
            if next_stage != self.current_stage:
                self.current_stage = next_stage
                self.current_stage_index = self.stages.index(next_stage)
                self.log.stage_change(old_stage, next_stage, f"fallback:{new_stage}")

    # =========================================================================
    # OBJECTION DETECTION
    # =========================================================================

    def _detect_objection(self, text: str) -> Optional[str]:
        """Detect if customer is raising an objection"""
        text_lower = text.lower()

        # Use script-defined objection keywords if available
        if self.objection_handling:
            for obj_type, obj_data in self.objection_handling.items():
                triggers = obj_data.get("triggers", [])
                if any(t.lower() in text_lower for t in triggers):
                    return obj_type

        # Fallback generic objection detection
        generic_objections = {
            "not_interested": ["not interested", "don't want", "no thanks"],
            "busy": ["busy", "no time", "later", "call back"],
            "already_have": ["already have", "using another", "have someone"],
            "too_expensive": ["expensive", "cost", "price", "budget"],
            "send_info": ["send email", "email me", "send info", "send information"]
        }

        for obj_type, keywords in generic_objections.items():
            if any(kw in text_lower for kw in keywords):
                return obj_type

        return None
    
    # =========================================================================
    # LLM-BASED DECISION MAKING (replaces keyword matching)
    # =========================================================================

    async def _get_llm_decision(self, user_text: str, conversation_history: List[Dict] = None) -> LLMDecision:
        """
        Ask LLM to make the decision about how to handle user input.
        This is the CORE decision maker - no keyword matching.
        
        Returns structured decision with action, intent, and suggested response.
        """
        try:
            client = self._get_llm_client()
            
            # Build rich context for LLM
            stage_config = self._get_current_stage_config()
            current_question = self._get_current_question()

            # Check if we've asked for clarification too many times
            force_accept = self.clarification_count >= self.max_clarifications

            # Get last question for fragment completion
            last_question_text = ""
            if current_question:
                last_question_text = current_question.get('question', '')
            elif conversation_history:
                # Find last agent message that was a question
                for msg in reversed(conversation_history):
                    if msg.get('role') == 'assistant' and '?' in msg.get('content', ''):
                        last_question_text = msg.get('content', '')
                        break
            
            # Format conversation history
            history_text = ""
            if conversation_history:
                recent = conversation_history[-4:]
                history_text = "\n".join([
                    f"{'Agent' if m.get('role') == 'assistant' else 'Customer'}: {m.get('content', '')[:100]}"
                    for m in recent
                ])
            
            # Format current question context
            question_context = ""
            if current_question:
                question_context = f"""
CURRENT QUESTION BEING ASKED: "{current_question.get('question', '')}"
Question type: {"Yes/No question" if self._is_yes_no_question_llm(current_question.get('question', '')) else "Open-ended question (needs descriptive answer)"}
"""
            # Build collected answers context for conversion reflection
            answers_summary = ""
            if self.collected_answers:
                summaries = []
                for key, value in self.collected_answers.items():
                    # Clean key name for display
                    display_key = key.replace("_", " ").replace("q", "question ")
                    summaries.append(f"{display_key}: {value[:50]}")
                answers_summary = "Already collected info: " + ", ".join(summaries)

            # Format collected answers
            answers_text = ""
            if self.collected_answers:
                answers_text = "Already collected: " + ", ".join([f"{k}={v[:30]}" for k, v in self.collected_answers.items()])
            
            # Fragment completion context
            fragment_completion_instruction = ""
            if last_question_text and len(user_text.split()) <= 5:
                fragment_completion_instruction = f"""
CRITICAL - FRAGMENT COMPLETION:
The user's response "{user_text}" appears to be a FRAGMENT or ELLIPTICAL answer.
The LAST QUESTION was: "{last_question_text}"

In spoken dialogue, users often respond with fragments that assume context. Examples:
- Q: "Who handles decisions?" A: "is also involved" → means "My team is also involved"
- Q: "Is someone else involved?" A: "is higher" → means "Yes, someone higher up is involved"
- Q: "Are you registered for VAT?" A: "not" → means "No, not registered"

RECONSTRUCT the full meaning by combining the question context with the fragment.
Treat the reconstructed meaning as the user's actual answer.
"""

            # Get language for response generation
            response_language = self.get_language_name()  # e.g., "arabic", "english"
            response_lang_code = self.get_language_code()  # e.g., "ar", "en"

            # Build the decision prompt
            decision_prompt = f"""You are analyzing a customer's response in a phone conversation. Make a decision about how to proceed.

## CRITICAL: RESPONSE LANGUAGE
The conversation is in {response_language.upper()}.
{"ALL your suggested_response text MUST be in ARABIC (العربية). Do NOT respond in English." if response_lang_code == "ar" else ""}
{"ALL your suggested_response text MUST be in URDU (اردو). Do NOT respond in English." if response_lang_code == "ur" else ""}
{"Respond in English." if response_lang_code == "en" else ""}

## CONTEXT
- Current Stage: {self.current_stage}
- Stage Goal: {stage_config.get('goal', 'Continue conversation')}
- Conversation Language: {response_language}
{question_context}
{fragment_completion_instruction}
{answers_text}

## RECENT CONVERSATION
{history_text}

## CUSTOMER JUST SAID
"{user_text}"

## CLARIFICATION COUNT: {self.clarification_count} (max: {self.max_clarifications})
{"⚠️ STOP ASKING FOR CLARIFICATION - Accept this answer!" if force_accept else ""}

## YOUR TASK
Analyze what the customer said and decide the appropriate action. Return a JSON object.

## DECISION RULES
{"IMPORTANT: You have already asked for clarification " + str(self.clarification_count) + " times. DO NOT ask again. Accept ANY substantive response as valid." if force_accept else ""}

STAGE-SPECIFIC RULES (current stage: {self.current_stage}):
{"QUALIFICATION STAGE: Be PERMISSIVE. If intent is answer, affirm, or deny - ACCEPT IT and proceed. Only clarify if intent is truly unclear AND you cannot reconstruct meaning from context. Partial/fuzzy answers are acceptable." if self.current_stage in ["qualification", "needs_discovery"] else ""}
{"CONVERSION STAGE: Customer is being offered a consultation/service. Classify their response CAREFULLY:\n- If customer ASKS A QUESTION about services, pricing, or wants explanation (e.g., 'what services?', 'explain that', 'you provide X right?', 'tell me more') → action: 'answer_question', is_valid_answer: false\n- If customer ASKS ABOUT TIME/SCHEDULING (e.g., 'when?', 'what time?', 'when would the call be?', 'when can we schedule?') → action: 'answer_question', is_valid_answer: false. Respond with: 'We have availability tomorrow or later this week. What works best for you - morning or afternoon?'\n- If customer gives ACCEPTANCE + TIME QUESTION (e.g., 'yes, when would it be?', 'sounds good, what time?') → action: 'answer_question', is_valid_answer: false. Ask about their preferred time slot.\n- If customer PROVIDES A TIME PREFERENCE (e.g., 'tomorrow morning', 'afternoon works', 'Monday at 2pm', 'anytime this week') → action: 'close_positive', intent: 'affirm'. Confirm the time in your response.\n- If customer gives SIMPLE ACCEPTANCE without time discussion ('yes', 'sure', 'okay') → action: 'answer_question', is_valid_answer: false. Ask: 'Great! What time works best for you - morning or afternoon?'\n- If customer gives CLEAR DECLINE ('no', 'not now', 'maybe later', 'not interested', 'no thanks') → action: 'close_negative', intent: 'deny'\n- If customer gives META-RESPONSE that doesn't answer the offer ('I just said', 'what?', 'huh?', unclear) → action: 'clarify', is_valid_answer: false\n- CRITICAL: A question mark or request for information is NOT acceptance. Questions MUST return action='answer_question'.\n- CRITICAL: Do NOT close_positive until customer has provided a time preference. Always confirm the scheduling time before closing." if self.current_stage in ["conversion", "service_presentation"] else ""}

FRAGMENT HANDLING:
If the response is short (1-4 words) and could be a fragment continuation of the last question, RECONSTRUCT the full meaning and treat as valid answer. Examples: "is also involved" → "My team is also involved", "is higher" → "Someone higher up is involved", "not" → "No".

CRITICAL - META-AFFIRMATIONS: These are ALL valid affirmations (treat as affirm with high confidence):
- "yes yes", "yeah yeah", "i said yes", "i already said yes"
- "i said yes i have", "yes i have", "yes i did"
- "i think so", "i think that i did", "i think yes", "i believe so"
- Any response with "yes" + additional words confirming
These are NORMAL HUMAN SPEECH PATTERNS. Do NOT ask for clarification on these!

0. If customer says "I need a human", "talk to a person", "real person", "human agent" → action: "handle_objection", objection_type: "human_handoff"
1. If customer requests to SWITCH LANGUAGE (e.g., "speak arabic", "switch to arabic", "can you speak in urdu", "talk in english please", "change language") → action: "switch_language", target_language: "ar" or "en" or "ur"
2. If customer indicates WRONG PERSON (wrong number, not me, who is this) → action: "close_negative", objection_type: "wrong_person"
3. If customer requests DO NOT CALL (remove me, stop calling, take me off list) → action: "close_negative", objection_type: "do_not_call"
4. CRITICAL - CUSTOMER QUESTIONS: If customer is asking ANY question (contains "?" or interrogative words like "what", "why", "how", "who", "when", "where"), ANSWER IT FIRST before any stage transition:
   - "What do you need?" / "What do you want?" / "What is this about?" → action: "answer_question" (explain purpose of call)
   - "Why are you calling?" / "What are you selling?" → action: "answer_question" (explain purpose)
   - "How does it work?" / "Tell me more" / "Explain" → action: "answer_question" (provide info)
   - "Who is this?" / "What company?" → action: "answer_question" (identify yourself)
   - ANY question from customer = action: "answer_question", is_valid_answer: false
   - NEVER skip a customer's question to advance the stage. Answer questions FIRST.
5. If customer gave a VALID answer or META-AFFIRMATION to the current question:
   - For Yes/No questions: "yes", "no", "sure", "okay", "not yet" etc. are valid
   - META-AFFIRMATIONS like "i said yes", "yes yes", "i think so" are VALID affirm responses
   - For open questions like "What type of business?": Accept ANY noun/industry/category as valid (e.g., "software", "retail", "consulting", "tech", "finance")
   - IMPORTANT: Single-word industry answers like "software", "retail", "healthcare" ARE VALID - do not ask for more detail
   → action: "continue", is_valid_answer: true
6. If customer gave NON-SUBSTANTIVE response to open question (ONLY "um", "uh", silence, gibberish):
   → action: "clarify", needs_clarification: true, suggested_response should be a GUIDED CHOICE like "Just to confirm - is that a yes?"
7. If customer expresses frustration or asks to be heard → action: "handle_objection", objection_type: "frustrated"
8. If customer says "not interested", "no thanks" → action: "close_negative", objection_type: "not_interested"
9. If customer commits ("let's do it", "schedule a call", shows strong interest) → action: "close_positive"
10. If customer says bye/thanks at end → action: "close_positive" or "close_negative" based on sentiment

CLARIFICATION RULE: If you must clarify, NEVER quote the user's exact words back. Instead use guided choices like "Just to confirm - would you like to proceed with the call?" or "Is that a yes for the consultation?"

## RESPONSE FORMAT (JSON only)
{{
  "action": "continue|answer_question|clarify|close_positive|close_negative|handle_objection|switch_language",
  "intent": "affirm|deny|answer|question|rejection|commitment|unclear|language_switch",
  "is_valid_answer": true/false,
  "needs_clarification": true/false,
  "objection_type": null or "wrong_person|do_not_call|frustrated|busy|not_interested|explain_more|human_handoff",
  "target_language": null or "ar|en|ur" (only when action is switch_language),
  "suggested_response": "Your response IN {response_language.upper()} - MUST match conversation language!",
  "reasoning": "Brief explanation"
}}

⚠️ LANGUAGE REMINDER: suggested_response MUST be in {response_language.upper()}{"(العربية)" if response_lang_code == "ar" else ""}{"(اردو)" if response_lang_code == "ur" else ""}. Never respond in English when conversation is in another language.

Return ONLY the JSON object, no other text."""

            messages = [
                {"role": "system", "content": "You are a conversation analyst. Return only valid JSON."},
                {"role": "user", "content": decision_prompt}
            ]
            
            # Call LLM
            if GROQ_AVAILABLE and self._groq_service:
                raw_response = await self._groq_service.get_response(messages, max_tokens=200, temperature=0.1)
            else:
                response = await client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=200,
                    temperature=0.1
                )
                raw_response = response.choices[0].message.content.strip()
            
            # Parse JSON response
            decision = self._parse_llm_decision(raw_response)
            
            self.log.debug("llm_decision", {
                "action": decision.action,
                "intent": decision.intent,
                "valid_answer": decision.is_valid_answer,
                "clarify": decision.needs_clarification
            })
            
            return decision
            
        except Exception as e:
            self.log.error("llm_decision", str(e))
            # Fallback to basic decision
            return LLMDecision(action="continue", intent="unclear", reasoning=f"Error: {e}")

    def _parse_llm_decision(self, raw: str) -> LLMDecision:
        """Parse LLM JSON response into LLMDecision object"""
        try:
            # Clean up response
            raw = raw.strip()
            if "```" in raw:
                match = re.search(r'```(?:json)?\s*(.*?)\s*```', raw, re.DOTALL)
                if match:
                    raw = match.group(1)
            
            # Find JSON object
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if json_match:
                raw = json_match.group()
            
            data = json.loads(raw)
            
            return LLMDecision(
                action=data.get("action", "continue"),
                intent=data.get("intent", "unclear"),
                is_valid_answer=data.get("is_valid_answer", False),
                needs_clarification=data.get("needs_clarification", False),
                objection_type=data.get("objection_type"),
                target_language=data.get("target_language"),
                suggested_response=data.get("suggested_response"),
                reasoning=data.get("reasoning", ""),
                confidence=data.get("confidence", 0.7)
            )
        except (json.JSONDecodeError, KeyError) as e:
            self.log.error("parse_llm_decision", str(e), {"raw": raw[:100]})
            return LLMDecision(action="continue", intent="unclear", reasoning=f"Parse error: {e}")

    def _is_yes_no_question_llm(self, question_text: str) -> bool:
        """Simple check if question expects yes/no answer"""
        if not question_text:
            return False
        q_lower = question_text.lower()
        return any(q_lower.startswith(s) for s in [
            "are you", "do you", "is there", "have you", "can you",
            "would you", "will you", "did you", "does your", "is your"
        ])

    # =========================================================================
    # UNIFIED DECISION BUILDER
    # =========================================================================

    async def _build_decision(self, user_text: str, stage_config: Dict) -> _UserDecision:
        """
        Build a unified decision object from user input.
        NOTE: This is now a FALLBACK - primary decision making is via _get_llm_decision()
        """
        text_lower = user_text.lower().strip()
        decision = _UserDecision(raw_text=user_text)

        # Basic checks
        decision.is_short_response = len(text_lower.split()) <= 5
        decision.is_question = "?" in user_text or any(
            w in text_lower for w in ["what", "how", "why", "who", "where", "when", "which"]
        )

        # Wrong person / Do not call (highest priority)
        # NOTE: "who is this" / "who are you" are NOT wrong person - they're identity questions!
        wrong_person_phrases = ["wrong number", "wrong person", "not me", "this is not", "i'm not"]
        decision.is_wrong_person = any(p in text_lower for p in wrong_person_phrases)

        # Identity questions - customer asking who is calling (should be answered, not treated as wrong person)
        identity_phrases = ["who is this", "who are you", "who am i speaking", "who's calling", "who is calling",
                           "what company", "what is this about", "why are you calling", "what do you want"]
        decision.is_identity_question = any(p in text_lower for p in identity_phrases)

        do_not_call_phrases = ["remove me", "take me off", "do not call", "don't call", "stop calling",
                               "unsubscribe", "harassment", "leave me alone"]
        decision.is_do_not_call = any(p in text_lower for p in do_not_call_phrases)

        # Frustration detection
        frustrated_phrases = ["listen", "already told", "how many times", "annoying",
                             "frustrated", "angry", "upset", "waste of time", "enough"]
        decision.is_frustrated = any(p in text_lower for p in frustrated_phrases)

        # Closing signals - context-aware detection
        # Explicit farewell phrases (always closing)
        explicit_farewell = ["bye", "goodbye", "take care", "have a good day",
                            "that's all", "nothing else", "talk later", "gotta go"]
        # Polite phrases that might be closing OR just acknowledgment
        polite_phrases = ["thank you", "thanks", "all good", "okay thanks"]

        # Check for explicit farewell first
        has_explicit_farewell = any(p in text_lower for p in explicit_farewell)

        # Check for polite phrases (only closing if short OR in late stages)
        has_polite_phrase = any(p in text_lower for p in polite_phrases)
        is_late_stage = self.current_stage in ["conversion", "service_presentation", "closing"]
        is_short_polite = has_polite_phrase and len(text_lower.split()) <= 4

        # "thank you that's good" mid-conversation = acknowledgment, not closing
        # "thanks bye" = closing
        # "thank you" alone in late stage = closing
        decision.is_closing_signal = (
            (has_explicit_farewell or (is_short_polite and is_late_stage))
            and not decision.is_question
        )

        # Hard rejection
        hard_rejection_phrases = ["not interested", "no thanks", "no thank you", "don't want",
                                  "don't need", "stop", "no need"]
        decision.is_hard_rejection = any(p in text_lower for p in hard_rejection_phrases)

        # Soft rejection (simple no)
        decision.is_rejection = decision.is_hard_rejection or text_lower in ["no", "nope", "nah"]

        # No challenge (for qualification)
        no_challenge_phrases = ["no challenge", "no problem", "everything fine", "don't have any",
                               "not facing", "no issues", "all good"]
        decision.is_no_challenge = any(p in text_lower for p in no_challenge_phrases)

        # Objection detection
        decision.objection_type = self._detect_objection(user_text)

        # All keywords come from stage config in script file
        commitment_phrases = stage_config.get("commitment_keywords", [])
        confirm_keywords = stage_config.get("confirm_keywords", [])
        deny_keywords = stage_config.get("deny_keywords", [])
        identity_phrases = stage_config.get("identity_keywords", [])

        # =================================================================
        # STABLE KEYWORD MATCHING (longer patterns win, context-aware)
        # =================================================================
        # Sort by length descending - longer/more specific patterns first
        sorted_confirm = sorted(confirm_keywords, key=len, reverse=True)
        sorted_deny = sorted(deny_keywords, key=len, reverse=True)
        sorted_commit = sorted(commitment_phrases, key=len, reverse=True)

        # For very short responses (1-3 words), use keyword matching
        word_count = len(text_lower.split())
        is_very_short = word_count <= 3

        if is_very_short:
            # Check commitment first (highest priority)
            for phrase in sorted_commit:
                if phrase.lower() in text_lower:
                    decision.is_commitment = True
                    decision.is_positive = True
                    break

            # Check confirm keywords
            if not decision.is_positive:
                for kw in sorted_confirm:
                    kw_lower = kw.lower()
                    # Exact match or phrase match (not startswith for short keywords)
                    if text_lower == kw_lower or kw_lower in text_lower:
                        decision.is_positive = True
                        break

            # Check deny keywords (only if not already positive)
            if not decision.is_positive:
                for kw in sorted_deny:
                    kw_lower = kw.lower()
                    if text_lower == kw_lower or kw_lower in text_lower:
                        decision.is_negative = True
                        break
        else:
            # Longer responses - use LLM if enabled
            if LLM_CLASSIFICATION_ENABLED:
                context = f"Stage: {self.current_stage}. Agent asked: '{stage_config.get('message', '')[:80]}'"
                decision.intent = await self._classify_intent(user_text, context)

                if decision.intent == "commitment":
                    decision.is_commitment = True
                    decision.is_positive = True
                elif decision.intent == "rejection":
                    decision.is_negative = True
                    decision.is_rejection = True
                elif decision.intent == "greeting":
                    decision.is_positive = True
                elif decision.intent == "question":
                    decision.is_question = True
            else:
                # Fallback: check for longer phrases in text
                # Commitment phrases (highest priority)
                for phrase in sorted_commit:
                    if phrase.lower() in text_lower:
                        decision.is_commitment = True
                        decision.is_positive = True
                        break

                # Confirm phrases
                if not decision.is_positive:
                    for kw in sorted_confirm:
                        if len(kw) >= 3 and kw.lower() in text_lower:
                            decision.is_positive = True
                            break

                # Deny phrases (only multi-word patterns for longer text)
                if not decision.is_positive and not decision.is_commitment:
                    for kw in sorted_deny:
                        # Only match deny if it's a multi-word pattern or exact phrase
                        if len(kw.split()) >= 2 and kw.lower() in text_lower:
                            decision.is_negative = True
                            break

        # Identity confirmation
        if identity_phrases and any(p.lower() in text_lower for p in identity_phrases):
            decision.is_positive = True

        return decision

    async def _classify_intent(self, user_text: str, context: str = "") -> str:
        """Classify intent using LLM. Returns: commitment, answer, question, rejection, greeting, unclear"""
        start_time = time.time()

        # Use helper IntentClassifier if available
        if HELPERS_AVAILABLE:
            try:
                classifier = IntentClassifier(self._get_llm_client(), self.log)
                result = await classifier.classify(user_text, context)
                return result.intent.value
            except Exception as e:
                self.log.error("intent_helper", str(e))

        # Fallback to direct LLM call
        try:
            client = self._get_llm_client()

            prompt = f"""Classify customer response intent. Return JSON only.

Context: {context[:150]}
Customer: "{user_text[:200]}"

Intent categories:
- commitment: Customer wants to proceed, needs help, requests callback/meeting, expresses interest
  Examples: "yes", "sure", "I need help", "set up a call", "I'm interested", "no I need help with this"
- answer: Neutral response providing information without clear positive/negative intent
- question: Customer asking for information
- rejection: ONLY clear refusals like "not interested", "no thanks", "don't need it", "stop calling"
  IMPORTANT: "no" followed by a request (e.g., "no I need help") is NOT rejection, it's commitment
- greeting: Hello, hi, etc.
- unclear: Cannot determine intent

Return: {{"intent": "category", "confidence": 0.0-1.0}}"""

            messages = [
                {"role": "system", "content": "Classify intents. Return JSON only."},
                {"role": "user", "content": prompt}
            ]

            if GROQ_AVAILABLE and isinstance(client, GroqLLMService):
                result = await client.get_response(messages, max_tokens=30, temperature=0)
            else:
                response = await client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=30,
                    temperature=0
                )
                result = response.choices[0].message.content.strip()

            # Parse JSON response
            try:
                if "{" in result:
                    json_match = re.search(r'\{.*\}', result)
                    if json_match:
                        data = json.loads(json_match.group())
                        intent = data.get("intent", "unclear").lower()
                    else:
                        intent = "unclear"
                else:
                    intent = result.lower().strip()
            except (json.JSONDecodeError, AttributeError):
                intent = result.lower().strip() if result else "unclear"

            valid_intents = ["commitment", "answer", "question", "rejection", "greeting", "unclear"]
            if intent not in valid_intents:
                for valid in valid_intents:
                    if valid in intent:
                        intent = valid
                        break
                else:
                    intent = "unclear"

            latency = int((time.time() - start_time) * 1000)
            self.log.intent_classified(user_text, intent, latency)
            return intent

        except Exception as e:
            self.log.error("intent_classification", str(e))
            return "unclear"

    # =========================================================================
    # STAGE TRANSITION (using unified decision)
    # =========================================================================

    async def _update_stage(self, user_text: str, llm_decision: LLMDecision = None):
        """
        Update stage based on LLM decision.

        LLM action field is the PRIMARY driver:
        - close_positive: Customer interested → closing
        - close_negative: Customer not interested → closing
        - continue: Advance to next stage (context-dependent)
        - clarify/handle_objection/answer_question: Stay in current stage
        """
        stage_config = self._get_current_stage_config()
        next_on_confirm = stage_config.get("on_confirm", self._get_next_stage())
        next_on_deny = stage_config.get("on_deny", "closing")

        action = llm_decision.action if llm_decision else "continue"

        self.log.debug("update_stage", {
            "text": user_text[:50],
            "stage": self.current_stage,
            "action": action
        })

        # =====================================================================
        # LLM ACTION-DRIVEN TRANSITIONS (trust the LLM's decision)
        # =====================================================================

        # Terminal: Customer interested
        if action == "close_positive":
            self.call_outcome = "interested"
            self._move_to_stage("closing", "positive_close")
            return

        # Terminal: Customer not interested / wrong person / do not call
        if action == "close_negative":
            if llm_decision and llm_decision.objection_type == "wrong_person":
                self.call_outcome = "wrong_person"
                self._move_to_stage("closing", "wrong_person")
            elif llm_decision and llm_decision.objection_type == "do_not_call":
                self.call_outcome = "do_not_call"
                self._move_to_stage("closing", "do_not_call")
            else:
                self.call_outcome = "not_interested"
                self._move_to_stage("closing", "not_interested")
            return

        # Stay in stage: clarification, objection handling, answering questions
        if action in ["clarify", "handle_objection", "answer_question"]:
            return

        # =====================================================================
        # CONTINUE ACTION: Advance based on current stage
        # =====================================================================

        if action == "continue":
            if self.current_stage == "identity":
                # LLM said continue = identity confirmed
                self._move_to_stage(next_on_confirm, "identity_confirmed")

            elif self.current_stage in ["permission", "introduction"]:
                # LLM said continue = permission granted
                self._move_to_stage(next_on_confirm, "permission_granted")

            elif self.current_stage in ["qualification", "needs_discovery"]:
                # Collect answer and advance question
                if llm_decision and llm_decision.is_valid_answer:
                    current_q = self._get_current_question()
                    if current_q:
                        key = current_q.get("key", f"q{self.current_question_index}")
                        self.collected_answers[key] = user_text
                        self.log.debug("answer_collected", {"key": key, "answer": user_text[:50]})

                    self.current_question_index += 1

                    if self.current_question_index >= len(self.questions):
                        self._move_to_stage(next_on_confirm, "questions_complete")

            elif self.current_stage in ["conversion", "service_presentation"]:
                # In conversion stage, ONLY move to closing on EXPLICIT close actions
                # Do NOT auto-advance on action="continue" - this caused false transitions
                # when customers asked questions or gave meta-responses like "I just said"
                # The LLM must explicitly return close_positive or close_negative to end
                # Action "continue", "clarify", "answer_question" all stay in conversion
                pass  # No auto-transition - only close_positive/close_negative trigger moves

    # =========================================================================
    # CACHING
    # =========================================================================

    def _check_cached_response(self, user_text: str, stage: str = None) -> Optional[str]:
        """DISABLED - All responses generated by LLM"""
        # Cache disabled for full LLM-based processing
        return None
    
    # =========================================================================
    # CLOSING RESPONSES (generic, script-driven)
    # =========================================================================

    async def _get_closing_response(self, user_text: str, closing_type: str,
                                     conversation_history: List[Dict] = None) -> str:
        """Generate a closing message - script-driven or generic"""

        current_lang = self.get_language_code()

        # Check script for closing variations
        closing_config = self.flow.get("closing", {})
        variations = closing_config.get("variations", {})

        if closing_type in variations:
            response = variations[closing_type]
            if isinstance(response, list):
                response = random.choice(response)
            return self._replace_placeholders(response)

        # Generic closing responses (no domain-specific content)
        generic_closings = {
            "en": {
                "interested": [
                    "Great! Someone will be in touch soon. Thank you!",
                    "Perfect! You'll hear from us shortly. Have a great day!",
                    "Wonderful! We'll follow up soon. Thanks for your time!",
                ],
                "not_interested": [
                    "No problem at all, take care!",
                    "Totally understand. Have a good one!",
                    "No worries! Take care.",
                ],
                "wrong_person": [
                    "Sorry about that! Have a good day.",
                    "My apologies. Take care!",
                ],
                "do_not_call": [
                    "Understood, we'll remove you from our list. Take care.",
                    "No problem, you won't hear from us again. Goodbye.",
                ],
                "human_handoff": [
                    "I completely understand. I'll have one of our advisors call you back shortly. Thank you!",
                    "Of course! A member of our team will reach out to you soon. Have a great day!",
                ],
                "default": [
                    "Thanks for your time! Take care.",
                    "Alright, have a good one!",
                ]
            },
            "ar": {
                "interested": [
                    "ممتاز! سيتواصل معك أحد قريباً. شكراً!",
                    "رائع! ستسمع منا قريباً. يوم سعيد!",
                ],
                "not_interested": [
                    "لا مشكلة! مع السلامة.",
                    "مفهوم تماماً. يوم سعيد!",
                ],
                "wrong_person": [
                    "آسف على الخطأ! يوم سعيد.",
                ],
                "do_not_call": [
                    "مفهوم، لن نتصل مرة أخرى. مع السلامة.",
                ],
                "human_handoff": [
                    "أفهم تماماً. سيتصل بك أحد مستشارينا قريباً. شكراً لوقتك!",
                ],
                "default": [
                    "شكراً لوقتك! مع السلامة.",
                ]
            },
            "ur": {
                "interested": [
                    "بہت اچھا! جلد رابطہ ہوگا۔ شکریہ!",
                ],
                "not_interested": [
                    "کوئی مسئلہ نہیں! اللہ حافظ۔",
                ],
                "wrong_person": [
                    "معذرت۔ اللہ حافظ!",
                ],
                "do_not_call": [
                    "سمجھ گیا، دوبارہ کال نہیں کریں گے۔ اللہ حافظ۔",
                ],
                "human_handoff": [
                    "میں سمجھتا ہوں۔ ہمارے مشیر جلد آپ سے رابطہ کریں گے۔ شکریہ!",
                ],
                "default": [
                    "شکریہ! اللہ حافظ۔",
                ]
            }
        }

        lang_closings = generic_closings.get(current_lang, generic_closings["en"])
        options = lang_closings.get(closing_type, lang_closings["default"])

        return random.choice(options)

    # =========================================================================
    # MAIN RESPONSE GENERATION
    # =========================================================================

    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        """
        Get response using LLM-driven decision making.
        
        Flow:
        1. Get LLM decision about what to do
        2. Update stage based on decision
        3. Generate appropriate response based on decision
        """
        self.log.debug("processing", {"text": user_text[:50], "stage": self.current_stage})
        
        previous_stage = self.current_stage
        text_lower = user_text.lower().strip()
        
        # =====================================================================
        # FAST PATH: Human handoff detection (before LLM)
        # =====================================================================
        human_phrases = [
            "i need a human", "need a human", "talk to a human", "speak to a human",
            "real person", "talk to a person", "speak to a person", "human agent",
            "not ai", "not a robot", "real agent", "actual person", "live person",
            "transfer me", "connect me to someone"
        ]
        if any(phrase in text_lower for phrase in human_phrases):
            self.call_outcome = "human_handoff_requested"
            self._move_to_stage("closing", "human_handoff")
            return self._get_human_handoff_response()
        
        
        # =====================================================================
        # MAIN PATH: LLM Decision Making
        # =====================================================================

        # Get LLM decision about what to do
        llm_decision = await self._get_llm_decision(user_text, conversation_history)

        # Language switch detection via LLM
        if llm_decision.action == "switch_language" and llm_decision.target_language:
            target_lang = llm_decision.target_language
            self.log.info("language_switch_request", {"target": target_lang, "source": "llm"})
            if self.switch_language(target_lang):
                return self.get_language_switch_response(target_lang)
            else:
                # Language switch failed (no script available)
                return llm_decision.suggested_response or f"I'm sorry, I can only assist in {self.get_language_name()}."

        # Update stage based on LLM decision
        await self._update_stage(user_text, llm_decision)
        
        # Analyze sentiment
        self.analyze_sentiment(user_text)
        
        # Check stage transitions
        moving_to_closing = (self.current_stage == "closing" and previous_stage != "closing")
        moving_to_qualification = (
            self.current_stage in ["qualification", "needs_discovery"] and
            previous_stage not in ["qualification", "needs_discovery"]
        )
        
        # Track clarification count
        if llm_decision.needs_clarification or llm_decision.action == "clarify":
            self.clarification_count += 1
        elif llm_decision.is_valid_answer:
            self.clarification_count = 0  # Reset on valid answer

        # =====================================================================
        # RESPONSE GENERATION BASED ON LLM DECISION
        # =====================================================================
        
        # 1. Closing stage
        if moving_to_closing:
            closing_type = self.call_outcome or "default"
            response = await self._get_closing_response(user_text, closing_type, conversation_history)
            self.log.response_generated("closing", response[:60])
            return response
        
        # Qualification stage: accept answer/affirm/deny intents even if is_valid_answer=false
        if self.current_stage in ["qualification", "needs_discovery"]:
            if llm_decision and llm_decision.intent in ["answer", "affirm", "deny"]:
                # Force accept - these are valid intents for qualification
                if not llm_decision.is_valid_answer:
                    self.log.debug("qualification_tolerance", {
                        "intent": llm_decision.intent,
                        "forcing_valid": True
                    })
                    llm_decision.is_valid_answer = True

        # 2a. Just entered permission - use EXACT script message
        if self.current_stage == "permission" and previous_stage == "identity":
            permission_config = self.flow.get("permission", {})
            permission_message = permission_config.get("message", "")
            if permission_message:
                response = self._replace_placeholders(permission_message)
                self.log.response_generated("permission_script", response[:60])
                return response
            
        # 2c. Just entered conversion - use EXACT script message (no reflection)
        if self.current_stage in ["conversion", "service_presentation"] and previous_stage in ["qualification", "needs_discovery"]:
            conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
            conversion_message = conversion_config.get("message", "")
            if conversion_message:
                response = self._replace_placeholders(conversion_message)
                self.log.response_generated("conversion_script", response[:60])
                return response
        
        # 2d. In conversion stage and customer responded - use script confirm/deny responses
        if self.current_stage == "closing" and previous_stage in ["conversion", "service_presentation"]:
            conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
            if self.call_outcome == "interested":
                response = conversion_config.get("confirm_response", "")
                if response:
                    self.log.response_generated("conversion_confirm", response[:60])
                    return response
            elif self.call_outcome == "not_interested":
                response = conversion_config.get("deny_response", "")
                if response:
                    self.log.response_generated("conversion_deny", response[:60])
                    return response
        
        # 2b. Just entered qualification - ask first question
        if moving_to_qualification and self.questions and self.current_question_index == 0:
            first_question = self.questions[0].get("question", "")
            if first_question:
                response = f"{self._get_ack('great')} {first_question}"
                self.log.response_generated("first_question", response)
                return response
        
        # 2c. Skip non-required questions if LLM detects frustration
        if self.current_stage in ["qualification", "needs_discovery"]:
            current_q = self._get_current_question()
            # Only skip if: LLM says frustrated AND question is not required
            if current_q and not current_q.get("required", True) and llm_decision.objection_type == "frustrated":
                self.log.debug("skipping_non_required", {
                    "question": current_q.get("key", "unknown"),
                    "reason": "llm_detected_frustrated"
                })
                self.current_question_index += 1
                self.clarification_count = 0

                # Check if more questions or move to conversion
                next_q = self._get_current_question()
                if next_q:
                    response = f"{self._get_ack('no_problem')} {next_q.get('question', '')}"
                else:
                    # All questions done, move to conversion
                    stage_config = self._get_current_stage_config()
                    next_stage = stage_config.get("on_confirm", self._get_next_stage())
                    self._move_to_stage(next_stage, "questions_complete")
                    conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
                    response = conversion_config.get("message", "Based on what you've shared, I think we can help.")
                    response = self._replace_placeholders(response)
                self.log.response_generated("skip_to_next", response[:60])
                return response

        # 3. LLM says clarification needed
        # BUT respect max clarification limit
        if (llm_decision.needs_clarification or llm_decision.action == "clarify") and self.clarification_count <= self.max_clarifications:
            if llm_decision.suggested_response:
                response = llm_decision.suggested_response
            else:
                current_q = self._get_current_question()
                if current_q:
                    # Use guided choice instead of generic clarification
                    response = f"{self._get_ack('just_to_confirm')} {current_q.get('question', '')}"
                else:
                    response = f"{self._get_ack('just_to_confirm')} {self._get_ack('is_that_yes')}"
            self.log.response_generated("clarification", response[:60])
            return response
        
        # 3b. Max clarifications reached - force accept and move on
        if self.clarification_count > self.max_clarifications:
            current_q = self._get_current_question()
            if current_q:
                key = current_q.get("key", f"q{self.current_question_index}")
                self.collected_answers[key] = user_text  # Accept whatever they said
                self.current_question_index += 1
                self.clarification_count = 0  # Reset
                self.log.debug("force_accepted", {"key": key, "answer": user_text[:50]})
                # Fall through to next question logic below
        
        # 4. LLM says answer a question / handle objection
        if llm_decision.action in ["answer_question", "handle_objection"]:
            if llm_decision.suggested_response:
                # Use LLM's suggested response
                response = self._humanize_response(llm_decision.suggested_response)
            else:
                # Generate response via full LLM call
                response = await self._get_llm_response(user_text, conversation_history)
            self.log.response_generated(llm_decision.action, response[:60])
            return response
        
        # 5. Valid answer collected - ask next question or continue
        if llm_decision.is_valid_answer and self.current_stage in ["qualification", "needs_discovery"]:
            current_q = self._get_current_question()
            if current_q:
                # Acknowledge with variety and ask next question (language-aware)
                ack_keys = ["got_it", "thanks_helpful", "understood"]
                import random
                ack = self._get_ack(random.choice(ack_keys))
                response = f"{ack} {current_q.get('question', '')}"
                self.log.response_generated("next_question", response[:60])
                return response
            else:
                # All questions done, move to conversion pitch
                stage_config = self._get_current_stage_config()
                response = stage_config.get("message", "Based on what you've shared, I think we can help.")
                self.log.response_generated("stage_message", response[:60])
                return response
            
        # 5b. In conversion stage - don't generate free-form, use script pitch
        if self.current_stage in ["conversion", "service_presentation"]:
            conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
            response = conversion_config.get("message", "Based on what you've shared, I think we can help. Would you like to learn more?")
            response = self._replace_placeholders(response)
            self.log.response_generated("conversion_repitch", response[:60])
            return response
        
        # 6. Default: Generate LLM response
        response = await self._get_llm_response(user_text, conversation_history)
        self.log.response_generated("llm", response[:60])
        return response
    
    def _get_human_handoff_response(self) -> str:
        """Get response when customer requests human agent"""
        current_lang = self.get_language_code()
        
        # Check script for custom response
        closing_config = self.flow.get("closing", {})
        variations = closing_config.get("variations", {})
        if "human_handoff" in variations:
            return self._replace_placeholders(variations["human_handoff"])
        
        # Generic responses
        responses = {
            "en": "I completely understand. I'll have one of our advisors call you back shortly. Thank you for your time!",
            "ar": "أفهم تماماً. سيتصل بك أحد مستشارينا قريباً. شكراً لوقتك!",
            "ur": "میں سمجھتا ہوں۔ ہمارے مشیر جلد آپ سے رابطہ کریں گے۔ آپ کے وقت کا شکریہ!"
        }
        return responses.get(current_lang, responses["en"])

    def _is_rejection(self, text_lower: str) -> bool:
        """Check if text is a rejection"""
        rejection_phrases = [
            "not interested", "no thanks", "no thank you", "don't need",
            "dont need", "no need", "don't want", "dont want", "not now",
            "i'm busy", "im busy", "no time", "maybe later", "call back later"
        ]

        if any(phrase in text_lower for phrase in rejection_phrases):
            return True

        if text_lower in ["no", "nope", "nah"]:
            return True

        return False

    # =========================================================================
    # LLM RESPONSE GENERATION
    # =========================================================================

    async def _get_llm_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        """Generate response using LLM with script context"""
        try:
            client = self._get_llm_client()

            # Build context from script
            language = self.get_language_name()
            language_code = self.get_language_code()
            agent_name = self.agent_config.get("name", "Assistant")
            company = self.agent_config.get("company", "Company")
            customer_name = self.customer_info.get("name", "Customer")

            # Check for custom system prompt in script
            custom_system_prompt = self.script.get("system_prompt", "")

            # Knowledge base
            kb_text = ""
            if self.knowledge_base:
                kb_text = "\n\nKNOWLEDGE BASE:\n"
                for key, value in list(self.knowledge_base.items())[:5]:
                    kb_text += f"- {key}: {value[:100]}\n"

            # Current stage info
            stage_config = self._get_current_stage_config()
            stage_goal = stage_config.get("goal", "Continue the conversation")

            # Questions for qualification
            questions_text = ""
            if self.current_stage in ["qualification", "needs_discovery"] and self.questions:
                questions_text = "\n\nQUESTIONS TO ASK:\n"
                for i, q in enumerate(self.questions):
                    if i == self.current_question_index:
                        questions_text += f"→ ASK NOW: {q.get('question', '')}\n"
                    elif i < self.current_question_index:
                        questions_text += f"✓ DONE: {q.get('question', '')}\n"

            # Objection handling from script
            objection_text = ""
            if self.objection_handling:
                objection_text = "\n\nIF CUSTOMER OBJECTS:\n"
                for obj_type, obj_data in list(self.objection_handling.items())[:3]:
                    responses = obj_data.get('responses', [obj_data.get('response', '')])
                    if responses:
                        objection_text += f"- {obj_type}: {responses[0][:80]}\n"

            # Recent conversation history
            history_text = ""
            if conversation_history:
                history_text = "\n\nRECENT CONVERSATION:\n"
                for msg in conversation_history[-6:]:
                    role = "You" if msg.get("role") == "assistant" else "Customer"
                    history_text += f"{role}: {msg.get('content', '')[:60]}\n"

            # LLM settings
            max_words = self.llm_settings.get("max_response_words", 35)

            # Detect context for priority instructions
            user_lower = user_text.lower()
            is_question = "?" in user_text or any(w in user_lower for w in ["what", "how", "why", "who", "where"])
            is_frustrated = any(w in user_lower for w in ["listen", "annoying", "stop", "frustrated"])
            is_rejection = self._is_rejection(user_lower)

            priority_instruction = ""
            if is_frustrated:
                priority_instruction = "\n\n⚠️ CUSTOMER FRUSTRATED - Listen, don't push. Don't ask questions."
            elif is_rejection:
                priority_instruction = "\n\n⚠️ CUSTOMER SAID NO - Say 'No problem, take care!' and end."
            elif is_question:
                priority_instruction = "\n\n⚠️ CUSTOMER ASKED A QUESTION - Answer their question first! Use knowledge base if relevant."

            # Question instruction for qualification (skip if customer asked a question)
            question_instruction = ""
            if self.current_stage in ["qualification", "needs_discovery"] and not is_question:
                current_q = self._get_current_question()
                if current_q:
                    question_instruction = f'\n\n🎯 AFTER RESPONDING, ASK: "{current_q.get("question", "")}"'

            # Language instruction
            language_prefix = ""
            language_suffix = ""
            if language_code != "en":
                language_prefix = f"🚨 RESPOND IN {language.upper()} ONLY! 🚨\n\n"
                language_suffix = f"\n\n⚠️ USE {language.upper()} ONLY!"

            # Build system prompt
            if custom_system_prompt:
                system_prompt = f"""{language_prefix}{custom_system_prompt}

CONTEXT:
- Customer: {customer_name}
- Stage: {self.current_stage} | Goal: {stage_goal}
{kb_text}{history_text}{questions_text}{objection_text}{priority_instruction}{question_instruction}{language_suffix}

Max {max_words} words. Sound natural."""
            else:
                system_prompt = f"""{language_prefix}You're {agent_name} from {company}, talking to {customer_name}.

STAGE: {self.current_stage} | GOAL: {stage_goal}
{priority_instruction}{question_instruction}

RULES:
- Max {max_words} words, 1-2 sentences
- If NO/NOT INTERESTED → "No problem, take care!"
- Sound natural, not robotic
- Never say: "How can I assist", "Thank you for confirming", "I completely understand"
{kb_text}{history_text}{questions_text}{objection_text}{language_suffix}"""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ]

            max_tokens = self.llm_settings.get("max_tokens", 100)
            temperature = self.llm_settings.get("temperature", 0.7)

            if GROQ_AVAILABLE and isinstance(client, GroqLLMService):
                raw_response = await client.get_response(messages, max_tokens, temperature)
            else:
                response = await client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature
                )
                raw_response = response.choices[0].message.content.strip()

            # Post-process to humanize
            return self._humanize_response(raw_response)

        except Exception as e:
            self.log.error("llm_response", str(e))
            fallback = self.general_responses.get("fallback", "Got it. How can I help?")
            return self._replace_placeholders(fallback)

    async def _get_llm_response_streaming(
        self, 
        user_text: str, 
        conversation_history: List[Dict] = None
    ) -> tuple[str, List[str]]:
        """
        Generate response using LLM with STREAMING support.
        
        Returns early chunks for TTS to start before full response.
        Returns: (full_response, early_chunks_for_tts)
        """
        try:
            client = self._get_llm_client()

            # Build context (same as _get_llm_response)
            language = self.get_language_name()
            language_code = self.get_language_code()
            agent_name = self.agent_config.get("name", "Assistant")
            company = self.agent_config.get("company", "Company")
            customer_name = self.customer_info.get("name", "Customer")

            custom_system_prompt = self.script.get("system_prompt", "")
            
            kb_text = ""
            if self.knowledge_base:
                kb_text = "\n\nKNOWLEDGE BASE:\n"
                for key, value in list(self.knowledge_base.items())[:5]:
                    kb_text += f"- {key}: {value[:100]}\n"

            stage_config = self._get_current_stage_config()
            stage_goal = stage_config.get("goal", "Continue the conversation")

            questions_text = ""
            if self.current_stage in ["qualification", "needs_discovery"] and self.questions:
                questions_text = "\n\nQUESTIONS TO ASK:\n"
                for i, q in enumerate(self.questions):
                    if i == self.current_question_index:
                        questions_text += f"→ ASK NOW: {q.get('question', '')}\n"

            objection_text = ""
            if self.objection_handling:
                objection_text = "\n\nIF CUSTOMER OBJECTS:\n"
                for obj_type, obj_data in list(self.objection_handling.items())[:3]:
                    responses = obj_data.get('responses', [obj_data.get('response', '')])
                    if responses:
                        objection_text += f"- {obj_type}: {responses[0][:80]}\n"

            history_text = ""
            if conversation_history:
                history_text = "\n\nRECENT CONVERSATION:\n"
                for msg in conversation_history[-4:]:  # Reduced for speed
                    role = "You" if msg.get("role") == "assistant" else "Customer"
                    history_text += f"{role}: {msg.get('content', '')[:40]}\n"

            max_words = self.llm_settings.get("max_response_words", 25)  # Reduced default

            user_lower = user_text.lower()
            is_question = "?" in user_text or any(w in user_lower for w in ["what", "how", "why"])
            is_frustrated = any(w in user_lower for w in ["listen", "annoying", "stop"])
            is_rejection = self._is_rejection(user_lower)

            priority_instruction = ""
            if is_frustrated:
                priority_instruction = "\n\n⚠️ CUSTOMER FRUSTRATED - Listen, don't push."
            elif is_rejection:
                priority_instruction = "\n\n⚠️ CUSTOMER SAID NO - Say 'No problem, take care!'"
            elif is_question:
                priority_instruction = "\n\n⚠️ CUSTOMER ASKED A QUESTION - Answer it!"

            question_instruction = ""
            if self.current_stage in ["qualification", "needs_discovery"] and not is_question:
                current_q = self._get_current_question()
                if current_q:
                    question_instruction = f'\n\n🎯 AFTER RESPONDING, ASK: "{current_q.get("question", "")}"'

            language_prefix = ""
            language_suffix = ""
            if language_code != "en":
                language_prefix = f"🚨 RESPOND IN {language.upper()} ONLY! 🚨\n\n"
                language_suffix = f"\n\n⚠️ USE {language.upper()} ONLY!"

            if custom_system_prompt:
                system_prompt = f"""{language_prefix}{custom_system_prompt}

    CONTEXT:
    - Customer: {customer_name}
    - Stage: {self.current_stage} | Goal: {stage_goal}
    {kb_text}{history_text}{questions_text}{objection_text}{priority_instruction}{question_instruction}{language_suffix}

    Max {max_words} words. Sound natural."""
            else:
                system_prompt = f"""{language_prefix}You're {agent_name} from {company}, talking to {customer_name}.

    STAGE: {self.current_stage} | GOAL: {stage_goal}
    {priority_instruction}{question_instruction}

    RULES:
    - Max {max_words} words, 1-2 sentences
    - If NO/NOT INTERESTED → "No problem, take care!"
    - Sound natural, not robotic
    {kb_text}{history_text}{questions_text}{objection_text}{language_suffix}"""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ]

            max_tokens = self.llm_settings.get("max_tokens", 80)  # Reduced default
            temperature = self.llm_settings.get("temperature", 0.7)

            # ==================================================================
            # STREAMING LOGIC
            # ==================================================================
            if GROQ_AVAILABLE and isinstance(client, GroqLLMService):
                # Use Groq streaming - correct method name!
                chunks = []
                early_chunks = []
                word_count = 0
                first_chunk_time = None
                start_time = time.time()
                
                async for chunk_text in client.get_response_streaming(messages, max_tokens, temperature):
                    if first_chunk_time is None:
                        first_chunk_time = time.time()
                        ttfb = (first_chunk_time - start_time) * 1000
                        self.log.debug("groq_ttfb", {"ttfb_ms": int(ttfb)})
                    
                    chunks.append(chunk_text)
                    
                    # Collect first ~15 words for early TTS start
                    if word_count < 15:
                        early_chunks.append(chunk_text)
                        word_count += len(chunk_text.split())
                
                full_response = "".join(chunks)
                total_time = (time.time() - start_time) * 1000
                self.log.debug("groq_streaming_complete", {
                    "ttfb_ms": int((first_chunk_time - start_time) * 1000) if first_chunk_time else 0,
                    "total_ms": int(total_time),
                    "chunks": len(chunks)
                })
                return (self._humanize_response(full_response), early_chunks)
                
            else:
                # Fallback to non-streaming (Azure OpenAI doesn't support streaming well)
                response = await client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature
                )
                full_response = response.choices[0].message.content.strip()
                return (self._humanize_response(full_response), [full_response])

        except Exception as e:
            self.log.error("llm_streaming", str(e))
            fallback = self.general_responses.get("fallback", "Got it. How can I help?")
            fallback_clean = self._replace_placeholders(fallback)
            return (fallback_clean, [fallback_clean])

    async def get_response_streaming(
        self,
        user_text: str,
        conversation_history: List[Dict] = None,
        interruption_context: dict = None
    ) -> AsyncGenerator[str, None]:
        """
        STREAMING VERSION: Get response with text chunks yielded as they're generated.

        This enables parallel LLM → TTS streaming for lower latency.

        Flow:
        1. Get LLM decision (same as get_response) - this is needed for routing
        2. Yield response text in chunks:
           - Script-based responses: yield full text immediately
           - LLM-generated responses: yield tokens as they arrive

        Args:
            interruption_context: Optional dict with 'text_spoken'/'text_remaining' if customer interrupted

        Yields:
            Text chunks (strings) as they become available
        """
        self.log.debug("processing_streaming", {"text": user_text[:50], "stage": self.current_stage})

        previous_stage = self.current_stage
        text_lower = user_text.lower().strip()

        # === INTERRUPTION HANDLING: Log and prepare for context-aware response ===
        is_interruption = interruption_context and interruption_context.get("text_spoken")
        if is_interruption:
            self.log.info("interruption_detected", {
                "spoken": interruption_context.get("text_spoken", "")[:50],
                "customer_said": user_text[:50]
            })

        # === FAST PATH: Human handoff detection (before LLM) ===
        human_phrases = [
            "i need a human", "need a human", "talk to a human", "speak to a human",
            "real person", "talk to a person", "speak to a person", "human agent"
        ]
        if any(phrase in text_lower for phrase in human_phrases):
            self.call_outcome = "human_handoff_requested"
            self._move_to_stage("closing", "human_handoff")
            response = self._get_human_handoff_response()
            yield response
            return

        # === FAST PATH: Identity questions ("who are you?", "what company?") ===
        identity_phrases = ["who is this", "who are you", "who am i speaking", "who's calling",
                          "who is calling", "what company", "why are you calling"]
        if any(phrase in text_lower for phrase in identity_phrases):
            agent_name = self.agent_config.get("name", "Assistant")
            company = self.agent_config.get("company", "our company")
            # Get purpose from script if available
            purpose = self.script.get("call_purpose", "to discuss how we can help you")

            # Generate a natural identity response
            identity_responses = [
                f"I'm {agent_name} calling from {company}. {purpose}.",
                f"This is {agent_name} from {company}. I'm calling {purpose}.",
                f"My name is {agent_name}, I'm with {company}. I'm reaching out {purpose}.",
            ]
            response = random.choice(identity_responses)
            self.log.response_generated("identity_answer", response[:60])
            yield response
            return

        # === GET LLM DECISION (needed for routing) ===
        llm_decision = await self._get_llm_decision(user_text, conversation_history)

        # === CRITICAL: ANSWER QUESTIONS BEFORE ANY STAGE TRANSITION ===
        # If customer asked a question, answer it FIRST - never skip questions to advance stages
        if llm_decision.action in ["answer_question", "handle_objection"]:
            self.log.info("question_detected", {
                "action": llm_decision.action,
                "text": user_text[:50],
                "stage": self.current_stage
            })
            if llm_decision.suggested_response:
                response = self._humanize_response(llm_decision.suggested_response)
                self.log.response_generated("question_answer", response[:60])
                yield response
            else:
                # Stream LLM response for the question
                client = self._get_llm_client()
                if GROQ_AVAILABLE and isinstance(client, GroqLLMService):
                    full_text = []
                    async for chunk in self._stream_llm_response_chunks(user_text, conversation_history, interruption_context):
                        full_text.append(chunk)
                        yield chunk
                    self.log.response_generated("question_answer_stream", "".join(full_text)[:60])
                else:
                    response = await self._get_llm_response(user_text, conversation_history)
                    self.log.response_generated("question_answer_llm", response[:60])
                    yield response
            return  # IMPORTANT: Return after answering question, don't update stage

        # Language switch detection via LLM
        if llm_decision.action == "switch_language" and llm_decision.target_language:
            target_lang = llm_decision.target_language
            self.log.info("language_switch_request", {"target": target_lang, "source": "llm"})
            if self.switch_language(target_lang):
                response = self.get_language_switch_response(target_lang)
                yield response
                return
            else:
                # Language switch failed (no script available)
                response = llm_decision.suggested_response or f"I'm sorry, I can only assist in {self.get_language_name()}."
                yield response
                return

        # Update stage based on LLM decision
        await self._update_stage(user_text, llm_decision)

        # Analyze sentiment
        self.analyze_sentiment(user_text)

        # Check stage transitions
        moving_to_closing = (self.current_stage == "closing" and previous_stage != "closing")
        moving_to_qualification = (
            self.current_stage in ["qualification", "needs_discovery"] and
            previous_stage not in ["qualification", "needs_discovery"]
        )

        # Track clarification count
        if llm_decision.needs_clarification or llm_decision.action == "clarify":
            self.clarification_count += 1
        elif llm_decision.is_valid_answer:
            self.clarification_count = 0

        # =====================================================================
        # RESPONSE GENERATION (with streaming where possible)
        # =====================================================================

        # 1. Closing stage
        if moving_to_closing:
            closing_type = self.call_outcome or "default"
            response = await self._get_closing_response(user_text, closing_type, conversation_history)
            self.log.response_generated("closing", response[:60])
            yield response
            return

        # Qualification tolerance
        if self.current_stage in ["qualification", "needs_discovery"]:
            if llm_decision and llm_decision.intent in ["answer", "affirm", "deny"]:
                if not llm_decision.is_valid_answer:
                    llm_decision.is_valid_answer = True

        # 2a. Just entered permission - use EXACT script message
        if self.current_stage == "permission" and previous_stage == "identity":
            permission_config = self.flow.get("permission", {})
            permission_message = permission_config.get("message", "")
            if permission_message:
                response = self._replace_placeholders(permission_message)
                self.log.response_generated("permission_script", response[:60])
                yield response
                return

        # 2c. Just entered conversion - use EXACT script message
        if self.current_stage in ["conversion", "service_presentation"] and previous_stage in ["qualification", "needs_discovery"]:
            conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
            conversion_message = conversion_config.get("message", "")
            if conversion_message:
                response = self._replace_placeholders(conversion_message)
                self.log.response_generated("conversion_script", response[:60])
                yield response
                return

        # 2d. In conversion stage and customer responded
        if self.current_stage == "closing" and previous_stage in ["conversion", "service_presentation"]:
            conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
            if self.call_outcome == "interested":
                response = conversion_config.get("confirm_response", "")
                if response:
                    self.log.response_generated("conversion_confirm", response[:60])
                    yield response
                    return
            elif self.call_outcome == "not_interested":
                response = conversion_config.get("deny_response", "")
                if response:
                    self.log.response_generated("conversion_deny", response[:60])
                    yield response
                    return

        # 2b. Just entered qualification - ask first question
        if moving_to_qualification and self.questions and self.current_question_index == 0:
            first_question = self.questions[0].get("question", "")
            if first_question:
                response = f"{self._get_ack('great')} {first_question}"
                self.log.response_generated("first_question", response)
                yield response
                return

        # 3. LLM says clarification needed
        if (llm_decision.needs_clarification or llm_decision.action == "clarify") and self.clarification_count <= self.max_clarifications:
            if llm_decision.suggested_response:
                response = llm_decision.suggested_response
            else:
                current_q = self._get_current_question()
                if current_q:
                    response = f"{self._get_ack('just_to_confirm')} {current_q.get('question', '')}"
                else:
                    response = f"{self._get_ack('just_to_confirm')} {self._get_ack('is_that_yes')}"
            self.log.response_generated("clarification", response[:60])
            yield response
            return

        # 3b. Max clarifications reached - force accept
        if self.clarification_count > self.max_clarifications:
            current_q = self._get_current_question()
            if current_q:
                key = current_q.get("key", f"q{self.current_question_index}")
                self.collected_answers[key] = user_text
                self.current_question_index += 1
                self.clarification_count = 0

        # 4. Valid answer collected - ask next question
        if llm_decision.is_valid_answer and self.current_stage in ["qualification", "needs_discovery"]:
            current_q = self._get_current_question()
            if current_q:
                key = current_q.get("key", f"q{self.current_question_index}")
                self.collected_answers[key] = user_text
                self.current_question_index += 1
                self.clarification_count = 0

                next_q = self._get_current_question()
                if next_q:
                    # Use random acknowledgment (language-aware)
                    ack_keys = ["got_it", "thanks_helpful", "understood"]
                    ack = self._get_ack(random.choice(ack_keys))
                    response = f"{ack} {next_q.get('question', '')}"
                    self.log.response_generated("next_question", response[:60])
                    yield response
                    return
                else:
                    stage_config = self._get_current_stage_config()
                    next_stage = stage_config.get("on_confirm", self._get_next_stage())
                    self._move_to_stage(next_stage, "questions_complete")
                    conversion_config = self.flow.get("conversion") or self.flow.get("service_presentation", {})
                    response = conversion_config.get("message", "Based on what you've shared, I think we can help.")
                    response = self._replace_placeholders(response)
                    self.log.response_generated("conversion_script", response[:60])
                    yield response
                    return

        # 6. Default: Generate LLM response with STREAMING (pass interruption context)
        client = self._get_llm_client()
        if GROQ_AVAILABLE and isinstance(client, GroqLLMService):
            full_text = []
            async for chunk in self._stream_llm_response_chunks(user_text, conversation_history, interruption_context):
                full_text.append(chunk)
                yield chunk
            self.log.response_generated("llm_streaming", "".join(full_text)[:60])
        else:
            response = await self._get_llm_response(user_text, conversation_history)
            self.log.response_generated("llm_default", response[:60])
            yield response

    async def _stream_llm_response_chunks(
        self,
        user_text: str,
        conversation_history: List[Dict] = None,
        interruption_context: dict = None
    ) -> AsyncGenerator[str, None]:
        """
        Internal: Stream LLM response tokens.
        Used by get_response_streaming() for LLM-generated responses.

        Args:
            interruption_context: Optional dict with 'text_spoken'/'text_remaining' if customer interrupted
        """
        try:
            client = self._get_llm_client()

            # Build context (minimal for speed)
            language = self.get_language_name()
            agent_name = self.agent_config.get("name", "Assistant")
            company = self.agent_config.get("company", "Company")
            customer_name = self.customer_info.get("name", "Customer")

            kb_text = ""
            if self.knowledge_base:
                kb_text = "\nKNOWLEDGE: " + ", ".join([f"{k}: {v[:50]}" for k, v in list(self.knowledge_base.items())[:3]])

            max_words = self.llm_settings.get("max_response_words", 25)

            # Build interruption context for prompt (when customer interrupted)
            interruption_note = ""
            if interruption_context and interruption_context.get("text_spoken"):
                spoken = interruption_context.get("text_spoken", "")[:100]
                interruption_note = f"""
IMPORTANT: The customer just INTERRUPTED you while you were saying: "{spoken}"
Acknowledge their interruption naturally and answer their question/concern FIRST.
Do NOT continue your previous message unless they ask you to."""

            system_prompt = f"""You're {agent_name} from {company}, talking to {customer_name}.
Stage: {self.current_stage}
{kb_text}{interruption_note}

Max {max_words} words. Natural, conversational."""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ]

            max_tokens = self.llm_settings.get("max_tokens", 80)
            temperature = self.llm_settings.get("temperature", 0.7)

            # Stream from Groq
            async for chunk in client.get_response_streaming(messages, max_tokens, temperature):
                yield chunk

        except Exception as e:
            self.log.error("stream_llm_chunks", str(e))
            fallback = self.general_responses.get("fallback", "Got it. How can I help?")
            yield self._replace_placeholders(fallback)

    def _humanize_response(self, text: str) -> str:
        """Remove robotic phrases and humanize response"""
        if hasattr(self.post_processor, 'clean'):
            return self.post_processor.clean(text)

        # Fallback humanization
        if not text:
            return "No problem, take care!"

        # Remove robotic phrases
        remove_phrases = [
            "I completely understand.", "Thank you for confirming,", "Thank you for confirming.",
            "I appreciate your time.", "I'm here to assist you.", "How can I assist you today?",
            "What's on your mind?", "I hear you!", "I hear you."
        ]

        for phrase in remove_phrases:
            text = text.replace(phrase, "")

        # Replacements
        replacements = {
            "I understand.": "Got it.",
            "I see.": "Got it.",
            "Absolutely!": "Sure!",
            "Certainly!": "Sure!",
            "Of course!": "Sure!",
        }

        for old, new in replacements.items():
            text = text.replace(old, new)

        # Clean whitespace
        text = re.sub(r'\s+', ' ', text).strip()

        if len(text) < 5:
            return "No problem, take care!"

        return text

    # =========================================================================
    # CALL SUMMARY
    # =========================================================================

    def get_call_summary(self) -> Dict:
        """Get summary of the call"""
        summary = {
            "outcome": self.call_outcome,
            "final_stage": self.current_stage,
            "questions_answered": self.current_question_index,
            "collected_answers": self.collected_answers,
            "language": self.get_language_name(),
            "sentiment": self.get_sentiment_data()
        }

        self.log.call_outcome(
            self.call_outcome or "unknown",
            self.current_stage,
            self.current_question_index
        )

        return summary


# =============================================================================
# BACKWARDS COMPATIBILITY - OutboundCallAgent wraps DynamicCallAgent
# =============================================================================

class OutboundCallAgent(DynamicCallAgent):
    """Alias for backwards compatibility with old config format"""

    def __init__(self, config: Dict = None):
        script = self._convert_old_config(config or {})
        customer_info = {
            "name": config.get("customer_name", "Customer") if config else "Customer",
            "phone": config.get("customer_phone", "") if config else ""
        }
        super().__init__(script, customer_info)

    def _convert_old_config(self, config: Dict) -> Dict:
        """Convert old config format to new script format"""
        lang = config.get("language", "english")
        return {
            "language": {
                "primary": lang,
                "code": "en" if lang.lower() == "english" else ("ar" if lang.lower() == "arabic" else "ur")
            },
            "agent": {
                "name": config.get("agent_name", "Assistant"),
                "company": config.get("company", "Company"),
                "role": "Assistant"
            },
            "knowledge_base": config.get("knowledge_base", {}),
            "flow": {
                "stages": ["identity", "permission", "qualification", "conversion", "closing"],
                "identity": {
                    "goal": "Confirm identity",
                    "message": config.get("opening_message", "Hello, am I speaking with {customer_name}?"),
                    "confirm_keywords": ["yes", "yeah", "speaking", "this is", "correct"],
                    "deny_keywords": ["no", "wrong", "not me"]
                },
                "permission": {
                    "goal": "Get permission",
                    "message": config.get("reason_for_call_message", "May I ask you a few questions?"),
                    "confirm_keywords": ["yes", "sure", "okay", "go ahead"],
                    "deny_keywords": ["no", "busy", "later"]
                },
                "qualification": {
                    "goal": "Ask questions",
                    "questions": config.get("qualification_questions", [])
                },
                "conversion": {
                    "goal": "Offer consultation",
                    "message": config.get("consultation_offer", "Would you like to learn more?")
                },
                "closing": {
                    "goal": "End call",
                    "message": config.get("final_closing", "Thank you for your time!")
                }
            },
            "objection_handling": config.get("objection_handling", {}),
            "general_responses": config.get("general_responses", {}),
            "llm_settings": config.get("llm_classification", {})
        }


class InboundCallAgent(ConversationAgent):
    """Simple inbound call handler"""

    def __init__(self, config: Dict = None):
        self.config = config or {}

    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        return "Thank you for your call. How can I help you today?"


# =============================================================================
# FACTORY
# =============================================================================

class ConversationAgentFactory:
    @staticmethod
    def create_agent(call_type: CallType, config: Dict = None) -> ConversationAgent:
        """Create agent from old-style config"""
        if call_type == CallType.OUTBOUND:
            return OutboundCallAgent(config)
        return InboundCallAgent(config)

    @staticmethod
    def create_from_script(script: Dict, customer_info: Dict = None, scripts_dir: str = None) -> DynamicCallAgent:
        """Create agent directly from script JSON"""
        return DynamicCallAgent(script, customer_info, scripts_dir)

    @staticmethod
    def load_script(script_path: str) -> Dict:
        """Load script from JSON file"""
        with open(script_path, 'r', encoding='utf-8') as f:
            return json.load(f)
