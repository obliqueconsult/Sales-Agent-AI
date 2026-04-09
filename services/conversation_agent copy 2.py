# services/conversation_agent.py - REFACTORED with helpers
"""
Dynamic Conversation Agent - Loads behavior from JSON scripts
Supports any language (English, Arabic, Urdu, etc.)
"""

import os
import json
import time
from typing import Dict, List, Optional
from abc import ABC, abstractmethod
from enum import Enum
from openai import AsyncAzureOpenAI

# Groq LLM for ultra-fast inference (~300-500ms vs ~2000ms for OpenAI)
try:
    from services.groq_llm import GroqLLMService
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False

# Import helper classes
try:
    from services.call_logger import CallLogger, get_logger
    from services.agent_helpers import (
        IntentClassifier, IntentType, IntentResult,
        ResponseCache, PostProcessor, PromptBuilder, StageManager
    )
    HELPERS_AVAILABLE = True
except ImportError:
    HELPERS_AVAILABLE = False
    # Fallback - create minimal stubs
    class CallLogger:
        def __init__(self, *args, **kwargs): pass
        def __getattr__(self, name): return lambda *a, **kw: None
    def get_logger(*args): return CallLogger()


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


class DynamicCallAgent(ConversationAgent):
    """
    Fully dynamic agent that loads behavior from JSON script.
    No hardcoded messages - everything from script.
    Supports any language.
    """
    
    def __init__(self, script: Dict, customer_info: Dict = None):
        """
        Initialize with a script dictionary.
        
        Args:
            script: The full script JSON (already loaded)
            customer_info: {"name": "...", "phone": "..."}
        """
        self.script = script
        self.customer_info = customer_info or {}
        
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
        self.current_sentiment = "neutral"  # positive, neutral, negative, frustrated
        self.sentiment_score = 0.5  # 0.0 (very negative) to 1.0 (very positive)
        self.sentiment_history = []  # Track sentiment changes over time

        # Language switching state
        self.language_switched = False
        self.language_switch_from = None
        self.language_switch_to = None
        
        # Get questions from qualification or needs_discovery stage
        qual_stage = self.flow.get("qualification") or self.flow.get("needs_discovery") or {}
        self.questions = qual_stage.get("questions", [])
        
        # Initialize helpers if available
        self.log = get_logger(customer_info.get("phone", "unknown") if customer_info else "unknown")

        if HELPERS_AVAILABLE:
            self.response_cache = ResponseCache(
                language_code=self.get_language_code(),
                script_id=script.get("script_id")
            )
            self.post_processor = PostProcessor(
                use_laugh_tags=os.getenv("TTS_USE_LAUGH_TAGS", "false").lower() == "true"
            )
            self.prompt_builder = PromptBuilder(
                agent_config=self.agent_config,
                knowledge_base=self.knowledge_base,
                llm_settings=self.llm_settings
            )
        else:
            self.response_cache = None
            self.post_processor = None
            self.prompt_builder = None

        self.log.info("Agent initialized", {
            "language": self.language_config.get('primary', 'english'),
            "stages": len(self.stages),
            "questions": len(self.questions)
        })
    
    def _get_llm_client(self):
        """Get LLM client - Groq (fast) or Azure OpenAI"""
        llm_provider = os.getenv("LLM_PROVIDER", "groq").lower()

        if llm_provider == "groq" and GROQ_AVAILABLE:
            # Return Groq service for ultra-fast inference
            if not hasattr(self, '_groq_service') or self._groq_service is None:
                try:
                    self._groq_service = GroqLLMService()
                except Exception as e:
                    self.log.error("groq_init", str(e), {"fallback": "openai"})
                    self._groq_service = None

            if self._groq_service:
                return self._groq_service

        # Fallback to Azure OpenAI
        return AsyncAzureOpenAI(
            api_key=os.getenv("AZURE_OPENAI_KEY"),
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_version="2025-01-01-preview"
        )

    def _is_using_groq(self) -> bool:
        """Check if currently using Groq"""
        llm_provider = os.getenv("LLM_PROVIDER", "groq").lower()
        return llm_provider == "groq" and GROQ_AVAILABLE and hasattr(self, '_groq_service') and self._groq_service is not None

    async def _classify_intent(self, user_text: str, context: str = "") -> str:
        """
        Use LLM to classify the intent of user's response with structured JSON output.
        Returns: "commitment", "answer", "question", "rejection", "greeting", "unclear"
        """
        start_time = time.time()

        # Use IntentClassifier if available
        if HELPERS_AVAILABLE:
            try:
                classifier = IntentClassifier(self._get_llm_client(), self.log)
                result = await classifier.classify(user_text, context)
                return result.intent.value
            except Exception as e:
                self.log.error("intent_classification", str(e))
                return "unclear"

        # Fallback to original implementation
        try:
            client = self._get_llm_client()

            # Compact JSON prompt
            prompt = f"""Classify customer response. Return JSON.
Context: {context[:150]}
Customer: "{user_text[:200]}"

Categories: commitment, answer, question, rejection, greeting, unclear
Return: {{"intent": "category", "confidence": 0.0-1.0}}"""

            messages = [
                {"role": "system", "content": "Classify intents. Return JSON only."},
                {"role": "user", "content": prompt}
            ]

            if isinstance(client, GroqLLMService):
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
                import re
                # Extract JSON if wrapped
                if "{" in result:
                    json_match = re.search(r'\{.*\}', result)
                    if json_match:
                        data = json.loads(json_match.group())
                        intent = data.get("intent", "unclear").lower()
                    else:
                        intent = "unclear"
                else:
                    intent = result.lower().strip()
            except:
                intent = result.lower().strip()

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

    def get_language_code(self) -> str:
        """Get language code for TTS/STT"""
        return self.language_config.get("code", "en")
    
    def get_language_name(self) -> str:
        """Get language name"""
        return self.language_config.get("primary", "english")

    # =========================================================================
    # LANGUAGE SWITCHING
    # =========================================================================

    def detect_language_switch_request(self, text: str) -> Optional[str]:
        """
        Detect if customer EXPLICITLY requests to switch language.
        Only triggers on clear requests, not mentions of a language.
        Returns the requested language code or None.
        """
        text_lower = text.lower().strip()

        # Arabic switch requests - EXPLICIT requests only
        arabic_triggers = [
            "speak arabic", "speak in arabic", "speak to me in arabic",
            "talk arabic", "talk in arabic", "talk to me in arabic",
            "can you speak arabic", "could you speak arabic",
            "switch to arabic", "change to arabic",
            "let's speak arabic", "let's talk arabic",
            "arabic please", "in arabic please",
            # Arabic script: "speak to me in Arabic", "I want Arabic"
            "تكلم عربي", "اتكلم عربي", "تحدث بالعربي", "اريد عربي", "عربي من فضلك"
        ]

        # English switch requests - EXPLICIT requests only
        english_triggers = [
            "speak english", "speak in english", "speak to me in english",
            "talk english", "talk in english", "talk to me in english",
            "can you speak english", "could you speak english",
            "switch to english", "change to english",
            "let's speak english", "let's talk english",
            "english please", "in english please",
            # Arabic script: "speak English", "I want English"
            "تكلم انجليزي", "اتكلم انجليزي", "تحدث بالانجليزي", "اريد انجليزي"
        ]

        # Urdu switch requests - EXPLICIT requests only
        urdu_triggers = [
            "speak urdu", "speak in urdu", "speak to me in urdu",
            "talk urdu", "talk in urdu", "talk to me in urdu",
            "can you speak urdu", "could you speak urdu",
            "switch to urdu", "change to urdu",
            "let's speak urdu", "let's talk urdu",
            "urdu please", "in urdu please",
            # Urdu script: "speak Urdu"
            "اردو میں بات کرو", "اردو بولو"
        ]

        # Check for Arabic switch (must be explicit request)
        if any(trigger in text_lower for trigger in arabic_triggers):
            if self.get_language_code() != "ar":
                self.log.info("language_trigger", {"detected": "arabic", "from": self.get_language_code()})
                return "ar"

        # Check for English switch (must be explicit request)
        if any(trigger in text_lower for trigger in english_triggers):
            if self.get_language_code() != "en":
                self.log.info("language_trigger", {"detected": "english", "from": self.get_language_code()})
                return "en"

        # Check for Urdu switch (must be explicit request)
        if any(trigger in text_lower for trigger in urdu_triggers):
            if self.get_language_code() != "ur":
                self.log.info("language_trigger", {"detected": "urdu", "from": self.get_language_code()})
                return "ur"

        return None

    def switch_language(self, new_language_code: str) -> bool:
        """
        Switch to a new language.
        Returns True if switch was successful.
        """
        # Check if language switching is allowed
        supported = self.language_config.get("supported", ["english"])

        # Map codes to names
        code_to_name = {"en": "english", "ar": "arabic", "ur": "urdu"}
        name_to_code = {"english": "en", "arabic": "ar", "urdu": "ur"}

        new_language_name = code_to_name.get(new_language_code, new_language_code)

        # Check if new language is supported
        if new_language_name not in [s.lower() for s in supported]:
            self.log.error("language_switch", f"Language '{new_language_name}' not supported", {"supported": supported})
            return False

        old_language = self.get_language_name()

        # Update language config
        self.language_config["primary"] = new_language_name
        self.language_config["code"] = new_language_code

        # Update transcription config
        self.transcription_config["language"] = new_language_code

        # Flag that language was switched (for TTS/STT to pick up)
        self.language_switched = True
        self.language_switch_from = old_language
        self.language_switch_to = new_language_name

        self.log.language_switch(old_language, new_language_name)

        return True

    def get_language_switch_response(self, new_language: str) -> str:
        """Get appropriate response when switching languages"""
        responses = {
            "ar": "حسناً، سأتحدث معك بالعربي. كيف يمكنني مساعدتك؟",
            "en": "Sure, I'll speak in English. How can I help you?",
            "ur": "جی ہاں، میں اردو میں بات کروں گا۔ میں آپ کی کیسے مدد کر سکتا ہوں؟"
        }
        return responses.get(new_language, responses["en"])

    # =========================================================================
    # SENTIMENT TRACKING
    # =========================================================================

    def analyze_sentiment(self, text: str) -> Dict:
        """Analyze customer sentiment from their response"""
        text_lower = text.lower().strip()

        # Positive indicators
        positive_words = [
            "yes", "sure", "okay", "great", "good", "thank", "thanks", "perfect",
            "wonderful", "excellent", "amazing", "love", "interested", "sounds good",
            "absolutely", "definitely", "of course", "please", "happy", "glad",
            "yeah", "yep", "fine", "alright", "cool"
        ]

        # Negative indicators
        negative_words = [
            "no", "not", "don't", "won't", "can't", "never", "hate", "bad",
            "terrible", "awful", "annoying", "stop", "busy", "later", "maybe not",
            "not interested", "no thanks", "nope", "nah"
        ]

        # Frustrated indicators
        frustrated_words = [
            "listen", "already told", "how many times", "stop calling", "remove me",
            "harassment", "annoying", "frustrated", "angry", "upset", "waste of time",
            "leave me alone", "do not call", "take me off", "enough"
        ]

        # Engaged/curious indicators
        engaged_words = [
            "tell me more", "how does", "what is", "can you explain", "interesting",
            "really", "wow", "oh", "I see", "go on", "continue", "more details"
        ]

        # Count matches
        positive_count = sum(1 for w in positive_words if w in text_lower)
        negative_count = sum(1 for w in negative_words if w in text_lower)
        frustrated_count = sum(1 for w in frustrated_words if w in text_lower)
        engaged_count = sum(1 for w in engaged_words if w in text_lower)

        # Determine sentiment
        old_sentiment = self.current_sentiment
        old_score = self.sentiment_score

        if frustrated_count > 0:
            self.current_sentiment = "frustrated"
            self.sentiment_score = max(0.0, self.sentiment_score - 0.3)
        elif negative_count > positive_count:
            self.current_sentiment = "negative"
            self.sentiment_score = max(0.1, self.sentiment_score - 0.15)
        elif positive_count > negative_count or engaged_count > 0:
            self.current_sentiment = "positive"
            self.sentiment_score = min(1.0, self.sentiment_score + 0.1)
        else:
            self.current_sentiment = "neutral"
            # Slight drift toward neutral
            if self.sentiment_score > 0.5:
                self.sentiment_score -= 0.02
            elif self.sentiment_score < 0.5:
                self.sentiment_score += 0.02

        # Record in history
        sentiment_entry = {
            "text": text[:50],
            "sentiment": self.current_sentiment,
            "score": round(self.sentiment_score, 2),
            "timestamp": __import__('datetime').datetime.now().isoformat()
        }
        self.sentiment_history.append(sentiment_entry)

        # Log if sentiment changed
        if old_sentiment != self.current_sentiment:
            self.log.sentiment_change(old_sentiment, self.current_sentiment, self.sentiment_score)

        return self.get_sentiment_data()

    def get_sentiment_data(self) -> Dict:
        """Get current sentiment data for frontend"""
        return {
            "sentiment": self.current_sentiment,
            "score": round(self.sentiment_score, 2),
            "label": self._get_sentiment_label(),
            "emoji": self._get_sentiment_emoji(),
            "history_count": len(self.sentiment_history)
        }

    def _get_sentiment_label(self) -> str:
        """Get human-readable sentiment label"""
        labels = {
            "positive": "Customer is engaged",
            "neutral": "Customer is listening",
            "negative": "Customer seems hesitant",
            "frustrated": "Customer is frustrated"
        }
        return labels.get(self.current_sentiment, "Unknown")

    def _get_sentiment_emoji(self) -> str:
        """Get emoji for sentiment"""
        emojis = {
            "positive": "😊",
            "neutral": "😐",
            "negative": "😕",
            "frustrated": "😤"
        }
        return emojis.get(self.current_sentiment, "❓")

    # =========================================================================
    # VOICE CONFIGURATION
    # =========================================================================
    
    def get_voice_config(self) -> Dict:
        """Get full voice configuration"""
        return self.voice_config
    
    def get_voice_id(self) -> str:
        """Get TTS voice ID"""
        return self.voice_config.get("voice_id", "21m00Tcm4TlvDq8ikWAM")
    
    def get_voice_provider(self) -> str:
        """Get TTS provider (elevenlabs, google, etc.)

        Priority: script config > environment variable > default (elevenlabs)
        """
        import os
        # First check script config
        script_provider = self.voice_config.get("provider")
        if script_provider:
            return script_provider
        # Then check environment variable
        return os.getenv("TTS_PROVIDER", "elevenlabs")
    
    def get_voice_settings(self) -> Dict:
        """Get voice settings (stability, similarity, etc.)"""
        return self.voice_config.get("settings", {
            "stability": 0.5,
            "similarity_boost": 0.75
        })
    
    def get_fallback_voice_id(self) -> str:
        """Get fallback voice ID if primary fails"""
        return self.voice_config.get("fallback_voice_id", "21m00Tcm4TlvDq8ikWAM")
    
    # =========================================================================
    # TRANSCRIPTION CONFIGURATION
    # =========================================================================
    
    def get_transcription_config(self) -> Dict:
        """Get full transcription configuration"""
        return self.transcription_config
    
    def get_transcription_language(self) -> str:
        """Get language hint for Whisper"""
        return self.transcription_config.get("language", self.get_language_code())
    
    def get_transcription_provider(self) -> str:
        """Get transcription provider"""
        return self.transcription_config.get("provider", "azure_whisper")
    
    def get_whisper_deployment(self) -> str:
        """Get Whisper deployment name"""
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
        # Update customer info if provided
        if customer_name:
            self.customer_info["name"] = customer_name
        if customer_phone:
            self.customer_info["phone"] = customer_phone
        
        # Get identity stage message
        identity_stage = self.flow.get("identity", {})
        opening = identity_stage.get("message", "Hello, am I speaking with {customer_name}?")
        
        return self._replace_placeholders(opening)
    
    # =========================================================================
    # STAGE HELPERS
    # =========================================================================
    
    def _get_current_stage_config(self) -> Dict:
        """Get configuration for current stage"""
        return self.flow.get(self.current_stage, {})
    
    def _get_current_question(self) -> Optional[Dict]:
        """Get current question in qualification stage"""
        if self.current_stage == "qualification" and self.current_question_index < len(self.questions):
            return self.questions[self.current_question_index]
        return None
    
    def _check_keywords(self, text: str, keywords: List[str]) -> bool:
        """Check if text contains any of the keywords"""
        text_lower = text.lower()
        return any(kw.lower() in text_lower for kw in keywords)
    
    def _detect_objection(self, text: str) -> Optional[str]:
        """Detect if customer is raising an objection"""
        text_lower = text.lower()
        
        objection_keywords = {
            "not_interested": ["not interested", "don't want", "no thanks", "مش مهتم", "لا شكرا"],
            "busy": ["busy", "no time", "later", "مشغول", "وقت ثاني", "لاحقا"],
            "already_have_provider": ["already have", "using another", "have accountant", "عندي محاسب", "عندنا"],
            "too_expensive": ["expensive", "cost", "price", "غالي", "السعر"],
            "send_email": ["send email", "email me", "ارسل ايميل", "بريد"]
        }
        
        for objection_type, keywords in objection_keywords.items():
            if any(kw in text_lower for kw in keywords):
                return objection_type
        
        return None
    
    # =========================================================================
    # STAGE TRANSITION - FIXED INDENTATION!
    # =========================================================================
    
    def _move_to_stage(self, new_stage: str, reason: str = None):
        """Move to a new stage with structured logging"""
        old_stage = self.current_stage

        if new_stage in self.stages:
            self.current_stage = new_stage
            self.current_stage_index = self.stages.index(new_stage)
            self.log.stage_change(old_stage, new_stage, reason)
        else:
            # Try next stage if unknown
            next_stage = self._get_next_stage()
            if next_stage and next_stage != self.current_stage:
                self.current_stage = next_stage
                self.current_stage_index = self.stages.index(next_stage)
                self.log.stage_change(old_stage, next_stage, f"fallback:{new_stage}")

    def _get_next_stage(self) -> str:
        """Get the next stage in sequence"""
        if self.current_stage_index < len(self.stages) - 1:
            return self.stages[self.current_stage_index + 1]
        return "closing"
    
    async def _update_stage(self, user_text: str):
        """Update stage based on customer response - LLM-POWERED VERSION"""
        stage_config = self._get_current_stage_config()

        confirm_keywords = stage_config.get("confirm_keywords", ["yes", "yeah", "sure", "okay"])
        deny_keywords = stage_config.get("deny_keywords", ["no", "nope", "not interested"])

        text_lower = user_text.lower().strip()

        # Structured logging
        self.log.debug("update_stage", {"text": text_lower[:50], "stage": self.current_stage})

        # Detect customer mood (basic checks - fast)
        is_short_response = len(text_lower.split()) <= 5
        is_question = "?" in user_text or any(w in text_lower for w in ["what", "how", "why", "who", "where"])
        is_frustrated = any(w in text_lower for w in ["listen", "don't feel", "not happy", "annoying", "stop calling"])
        is_hard_rejection = any(w in text_lower for w in ["not interested", "no thanks", "don't want", "stop", "remove me"])
        is_soft_no = text_lower in ["no", "nope", "nah"] and is_short_response
        is_no_challenge = any(w in text_lower for w in ["no challenge", "no problem", "everything fine", "don't have any", "not facing"])

        # NEW: Detect closing signals - "thank you", "thanks", "bye" etc.
        is_closing_signal = any(w in text_lower for w in [
            "thank you", "thanks", "bye", "goodbye", "take care", "have a good day",
            "that's all", "that is all", "nothing else", "i'm good", "all good"
        ])

        # =========================================================================
        # LLM-BASED INTENT CLASSIFICATION - Understands MEANING, not just keywords
        # =========================================================================
        # Use LLM to understand intent for ALL ambiguous cases
        # This prevents "I am interested in ISO tank services" from being treated as commitment
        # And prevents "no, I meant..." from being treated as rejection
        intent = None

        # Detect ambiguous words that need LLM to understand context
        ambiguous_words = ["interested", "no", "yes", "okay", "sure", "fine", "good"]
        has_ambiguous_word = any(word in text_lower for word in ambiguous_words)

        # Use LLM for: longer responses OR any response with ambiguous words
        if has_ambiguous_word or not is_short_response:
            context = f"Stage: {self.current_stage}. Agent asked: '{stage_config.get('message', '')[:100]}'"
            intent = await self._classify_intent(user_text, context)

        # Determine commitment based on intent or short-form keywords
        is_commitment = False
        if intent == "commitment":
            is_commitment = True
        elif intent == "answer":
            is_commitment = False
        elif is_short_response:
            commitment_phrases = [
                "proceed", "connect me", "connect with me", "talk to",
                "i will proceed", "i'll proceed", "let's do it", "sign me up",
                "i'm in", "count me in", "interested", "i'm interested",
                "go ahead", "let's go", "sounds good", "yes", "sure", "okay"
            ]
            for phrase in commitment_phrases:
                if phrase in text_lower:
                    is_commitment = True
                    break

        # =========================================================================
        # DETERMINE POSITIVE/NEGATIVE BASED ON LLM INTENT (PRIMARY) OR KEYWORDS (FALLBACK)
        # =========================================================================
        is_positive = False
        is_negative = False

        # LLM intent takes priority over keyword matching
        if intent:
            if intent == "commitment" or intent == "greeting":
                is_positive = True
            elif intent == "rejection":
                is_negative = True
            # answer/question intents: stay in stage (no positive/negative)
        else:
            # Fallback to keyword matching ONLY if LLM wasn't used
            if is_short_response and not is_question:
                for kw in confirm_keywords:
                    if text_lower.startswith(kw.lower()) or text_lower == kw.lower():
                        is_positive = True
                        break

                for kw in deny_keywords:
                    if text_lower.startswith(kw.lower()) or text_lower == kw.lower():
                        is_negative = True
                        break

        # Check for closing signals FIRST
        if is_closing_signal and not is_question:
            self.call_outcome = self.call_outcome or "completed"
            self._move_to_stage("closing", "closing_signal")
            return

        # Check for commitment in conversion stage
        if is_commitment and self.current_stage in ["conversion", "service_presentation"]:
            self.call_outcome = "interested"
            self._move_to_stage("closing", "commitment")
            return

        # Handle LLM-detected hard rejection
        if intent == "rejection" and is_hard_rejection:
            self._move_to_stage("closing", "hard_rejection")
            self.call_outcome = "not_interested"
            return

        # Check for frustration - stay and listen
        if is_frustrated:
            return

        # If question, stay to answer
        if is_question or intent == "question":
            return

        # If answering, stay in stage
        if intent == "answer":
            return

        # Check for objection
        objection = self._detect_objection(user_text)
        
        # Stage transitions - DYNAMIC FROM SCRIPT
        stage_config = self._get_current_stage_config()
        next_stage_on_confirm = stage_config.get("on_confirm", self._get_next_stage())
        next_stage_on_deny = stage_config.get("on_deny", "closing")

        if self.current_stage == "identity":
            # Identity stage
            if intent == "greeting" or is_positive:
                self._move_to_stage(next_stage_on_confirm, "identity_confirmed")
                return

            # Check for identity confirmation phrases
            identity_phrases = ["speaking", "ya speaking", "yes speaking", "this is", "that's me",
                               "i am", "yeah", "yes", "yep", "yup", "correct", "right"]
            if any(phrase in text_lower for phrase in identity_phrases):
                self._move_to_stage(next_stage_on_confirm, "identity_phrase")
                return

            # Wrong person
            if intent == "rejection":
                self._move_to_stage(next_stage_on_deny, "wrong_person")
                self.call_outcome = "wrong_person"
                return

            if text_lower in ["no", "nope", "not me", "wrong number", "wrong person"]:
                self._move_to_stage(next_stage_on_deny, "wrong_person")
                self.call_outcome = "wrong_person"
                return

            # Question - stay
            if intent == "question" or is_question:
                return

        elif self.current_stage in ["permission", "introduction"]:
            # Permission stage
            if intent == "rejection":
                self._move_to_stage(next_stage_on_deny, "rejection")
                self.call_outcome = "not_interested"
                return

            if is_hard_rejection or objection == "not_interested":
                self._move_to_stage(next_stage_on_deny, "hard_rejection")
                self.call_outcome = "not_interested"
                return

            if intent in ["commitment", "greeting"] or is_positive:
                self._move_to_stage(next_stage_on_confirm, "positive")
                return

            # Question or answer - stay
            if is_question or intent in ["question", "answer"]:
                return

        elif self.current_stage in ["qualification", "needs_discovery"]:
            # Question collection stage
            if is_no_challenge:
                self._move_to_stage(next_stage_on_confirm, "no_challenge")
                return

            # Collect answer if not a question/objection
            if not is_question and not objection and not is_frustrated:
                current_q = self._get_current_question()
                if current_q:
                    self.collected_answers[current_q.get("key", f"q{self.current_question_index}")] = user_text

                self.current_question_index += 1

                if self.current_question_index >= len(self.questions):
                    self._move_to_stage(next_stage_on_confirm, "questions_complete")

            if objection == "not_interested":
                self._move_to_stage(next_stage_on_deny, "not_interested")
                self.call_outcome = "not_interested"

        elif self.current_stage in ["conversion", "service_presentation"]:
            if is_positive:
                self.call_outcome = "interested"
                self._move_to_stage(next_stage_on_confirm, "interested")
            elif is_negative:
                self.call_outcome = "not_interested"
                self._move_to_stage("closing", "not_interested")
    
    # =========================================================================
    # MAIN RESPONSE GENERATION
    # =========================================================================
    
    # =========================================================================
    # RESPONSE CACHE - Skip LLM for common phrases (HUGE latency savings)
    # =========================================================================

    CACHED_RESPONSES = {
        # Identity confirmation responses
        "yes": "Great! So tell me, what kind of logistics support are you looking for?",
        "yeah": "Great! So tell me, what kind of logistics support are you looking for?",
        "yep": "Great! So tell me, what kind of logistics support are you looking for?",
        "yup": "Great! So tell me, what kind of logistics support are you looking for?",
        "speaking": "Great! So tell me, what kind of logistics support are you looking for?",
        "this is": "Great! So tell me, what kind of logistics support are you looking for?",
        "that's me": "Great! So tell me, what kind of logistics support are you looking for?",

        # Simple confirmations
        "sure": "Perfect! So what can I help you with today?",
        "okay": "Great! What would you like to know?",
        "ok": "Great! What would you like to know?",
        "fine": "Great! What would you like to know?",
        "go ahead": "So, what type of cargo do you need to transport?",

        # Rejections - respect immediately
        "no": "No problem, take care!",
        "nope": "No problem, take care!",
        "not interested": "No problem at all. Take care!",
        "no thanks": "No problem. Have a great day!",
        "no thank you": "No problem. Have a great day!",
        "not now": "No worries, have a great day!",
        "busy": "No problem, take care!",
        "i'm busy": "No problem, take care!",

        # Wrong person
        "wrong number": "Oh sorry about that! Have a good day.",
        "wrong person": "My apologies, wrong number. Take care!",

        # Simple acknowledgments from customer
        "i see": "Would you like to know more about any specific service?",
        "interesting": "Would you like me to tell you more about how we can help?",

        # Closing signals - customer wants to end the call positively
        "thank you": "Thank you! We'll be in touch soon. Have a great day!",
        "thanks": "Thanks! We'll be in touch. Have a great day!",
        "thank you bye": "Thank you! Have a wonderful day, goodbye!",
        "thanks bye": "Thanks! Have a great day, bye!",
        "sounds good": "Perfect! We'll have a specialist reach out shortly. Thank you!",
        "that sounds good": "Excellent! A specialist will contact you soon. Thanks!",
        "bye": "Goodbye! Have a great day!",
        "goodbye": "Goodbye! Take care!",
        "take care": "You too! Goodbye!",
        "have a good day": "You too! Take care!",

        # Commitment signals - customer is interested
        "i'm interested": "Great! We'll have a specialist contact you shortly. Thank you!",
        "im interested": "Great! We'll have a specialist contact you shortly. Thank you!",
        "interested": "Wonderful! A specialist will reach out to you soon. Thank you!",
        "connect me": "Perfect! I'll have our specialist reach out right away. Thank you!",
        "connect with me": "Absolutely! Our specialist will contact you shortly. Have a great day!",
    }

    def _check_cached_response(self, user_text: str, stage_at_input: str = None) -> Optional[str]:
        """Check if we have a cached response for this input (saves ~2s LLM call)"""
        check_stage = stage_at_input or self.current_stage

        # Use new ResponseCache if available
        if HELPERS_AVAILABLE and self.response_cache:
            # Update language in case it changed
            self.response_cache.update_language(self.get_language_code())
            cached = self.response_cache.get(user_text, check_stage)
            if cached:
                self.log.cache_hit(user_text[:20])
                return cached
            return None

        # Fallback to original implementation
        text_lower = user_text.lower().strip()
        import string
        text_clean = text_lower.translate(str.maketrans('', '', string.punctuation))

        # Skip cache for qualification answers (except rejections)
        if check_stage in ["qualification", "needs_discovery"]:
            rejection_cache = ["no", "nope", "not interested", "no thanks", "busy", "not now"]
            if text_clean not in rejection_cache:
                self.log.cache_miss(text_clean[:20], "qualification_answer")
                return None

        # Check exact match
        if text_clean in self.CACHED_RESPONSES:
            self.log.cache_hit(text_clean)
            return self.CACHED_RESPONSES[text_clean]

        # Check prefix match
        for phrase, response in self.CACHED_RESPONSES.items():
            if text_clean.startswith(phrase) and len(text_clean) < len(phrase) + 10:
                self.log.cache_hit(f"{text_clean}→{phrase}")
                return response

        return None

    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        """Get response - Uses cache for common phrases, LLM for complex ones"""

        self.log.debug("processing", {"text": user_text[:50], "stage": self.current_stage})

        # Store previous stage to detect transitions
        previous_stage = self.current_stage

        # Check for rejection/wrong person BEFORE updating stage
        text_lower = user_text.lower().strip()
        is_rejection = self._is_rejection(text_lower)
        is_wrong_person = any(phrase in text_lower for phrase in ["wrong number", "wrong person", "not me", "who is this"])

        # Language switch detection
        requested_language = self.detect_language_switch_request(user_text)
        if requested_language:
            if self.switch_language(requested_language):
                switch_response = self.get_language_switch_response(requested_language)
                self.log.language_switch(self.language_switch_from, requested_language)
                return switch_response

        # Update stage based on conversation (now async with LLM intent classification)
        await self._update_stage(user_text)

        # Analyze customer sentiment
        self.analyze_sentiment(user_text)

        # Check if we're moving to closing
        moving_to_closing = (self.current_stage == "closing" and previous_stage != "closing")
        cached = None
        response_source = "llm"

        # If moving to closing, generate goodbye
        if moving_to_closing:
            # Get appropriate closing type
            if is_wrong_person or self.call_outcome == "wrong_person":
                closing_type = "wrong_person"
            elif is_rejection or self.call_outcome == "not_interested":
                closing_type = "not_interested"
            elif self.call_outcome == "interested":
                closing_type = "interested"
            else:
                closing_type = "default"

            response = await self._get_closing_response(user_text, closing_type, conversation_history)
            response_source = "closing"
        else:
            # Check cache first (saves ~2s LLM call)
            cached = self._check_cached_response(user_text, previous_stage)
            if cached:
                response = cached
                response_source = "cache"
            else:
                # Normal flow - get LLM response
                response = await self._get_llm_response(user_text, conversation_history)
                response_source = "llm"

        self.log.response_generated(response_source, response)
        return response
    
    def _is_rejection(self, text_lower: str) -> bool:
        """Check if text is a rejection"""
        rejection_phrases = [
            "not interested", "no thanks", "no thank you", "don't need", 
            "dont need", "no need", "don't want", "dont want", "not now",
            "i'm busy", "im busy", "no time", "maybe later", "call back later"
        ]
        
        # Check phrases
        if any(phrase in text_lower for phrase in rejection_phrases):
            return True
        
        # Check for simple "no" responses
        if text_lower in ["no", "nope", "nah"]:
            return True
        
        return False
    
    async def _get_closing_response(self, user_text: str, closing_type: str, conversation_history: List[Dict] = None) -> str:
        """Generate a human-like goodbye message in the current language"""

        # Get closing variations from script
        closing_config = self.flow.get("closing", {})
        variations = closing_config.get("variations", {})

        # Try to get a pre-defined closing message
        if closing_type in variations:
            predefined = variations[closing_type]
            # Use predefined but let LLM make it more natural

        # Build a focused prompt for goodbye
        customer_name = self.customer_info.get("name", "")
        current_lang = self.get_language_code()

        # Language-specific goodbyes
        goodbye_examples_by_lang = {
            "en": {
                "interested": [
                    "Perfect! Our team will reach out shortly. Thank you for your time!",
                    "Great! Someone from our team will be in touch soon. Have a wonderful day!",
                    "Wonderful! We'll have a specialist contact you shortly. Thanks so much!",
                    "Excellent! You'll hear from us soon. Thank you for your time!",
                ],
                "not_interested": [
                    "No problem at all, take care!",
                    "Totally understand. Have a good one!",
                    "No worries! Take care.",
                    "All good. Have a great day!",
                ],
                "wrong_person": [
                    "Oh sorry about that! Have a good day.",
                    "My apologies, wrong number. Take care!",
                    "Sorry for the confusion. Have a good one!",
                ],
                "default": [
                    "Thanks for your time! Take care.",
                    "Alright, have a good one!",
                    "Thanks! Take care.",
                ]
            },
            "ar": {
                "interested": [
                    "ممتاز! سيتواصل معك فريقنا قريباً. شكراً لوقتك!",
                    "رائع! سيتصل بك أحد المختصين قريباً. يوم سعيد!",
                    "تمام! ستسمع منا قريباً. شكراً جزيلاً!",
                ],
                "not_interested": [
                    "لا مشكلة! اعتني بنفسك.",
                    "مفهوم تماماً. يوم سعيد!",
                    "تمام! مع السلامة.",
                ],
                "wrong_person": [
                    "آسف على الخطأ! يوم سعيد.",
                    "عذراً، رقم خطأ. مع السلامة!",
                ],
                "default": [
                    "شكراً لوقتك! مع السلامة.",
                    "شكراً! اعتني بنفسك.",
                ]
            },
            "ur": {
                "interested": [
                    "بہت اچھا! ہماری ٹیم جلد آپ سے رابطہ کرے گی۔ شکریہ!",
                    "بہترین! کوئی جلد آپ سے رابطہ کرے گا۔ اللہ حافظ!",
                ],
                "not_interested": [
                    "کوئی مسئلہ نہیں! خیال رکھیں۔",
                    "بالکل سمجھ گیا۔ اللہ حافظ!",
                ],
                "wrong_person": [
                    "معذرت، غلط نمبر۔ اللہ حافظ!",
                ],
                "default": [
                    "شکریہ! اللہ حافظ۔",
                    "آپ کے وقت کا شکریہ!",
                ]
            }
        }

        # Get examples for current language (fallback to English)
        lang_examples = goodbye_examples_by_lang.get(current_lang, goodbye_examples_by_lang["en"])

        # Pick a random goodbye from examples
        import random
        examples = lang_examples.get(closing_type, lang_examples["default"])
        goodbye = random.choice(examples)

        self.log.debug("closing_response", {"type": closing_type, "lang": current_lang})

        return goodbye
    
    async def _get_llm_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        """Single LLM call with full script context"""
        try:
            client = self._get_llm_client()
            
            # Build context from script
            language = self.get_language_name()
            agent_name = self.agent_config.get("name", "Assistant")
            company = self.agent_config.get("company", "Company")
            customer_name = self.customer_info.get("name", "Customer")
            
            # Check if custom system prompt exists in script
            custom_system_prompt = self.script.get("system_prompt", "")
            
            # Knowledge base
            kb_text = ""
            if self.knowledge_base:
                kb_text = "\n\nKNOWLEDGE BASE (use to answer questions):\n"
                for key, value in self.knowledge_base.items():
                    kb_text += f"• {key}: {value}\n"
            
            # Current stage info
            stage_config = self._get_current_stage_config()
            stage_goal = stage_config.get("goal", "Continue the conversation")
            
            # Questions (for qualification stage)
            questions_text = ""
            if self.current_stage == "qualification" and self.questions:
                questions_text = "\n\nQUESTIONS (ask naturally, one at a time):\n"
                for i, q in enumerate(self.questions):
                    if i == self.current_question_index:
                        questions_text += f"→ NEXT: {q.get('question', '')}\n"
                    elif i < self.current_question_index:
                        questions_text += f"✓ ASKED: {q.get('question', '')}\n"
            
            # Objection handling - get specific responses
            objection_text = ""
            if self.objection_handling:
                objection_text = "\n\nIF CUSTOMER OBJECTS:\n"
                for obj_type, obj_data in self.objection_handling.items():
                    triggers = obj_data.get('triggers', [obj_type])
                    responses = obj_data.get('responses', [obj_data.get('response', '')])
                    if responses:
                        objection_text += f"• '{obj_type}' (triggers: {', '.join(triggers[:3])}): {responses[0]}\n"
            
            # Conversation history - more context
            history_text = ""
            if conversation_history:
                history_text = "\n\nCONVERSATION HISTORY:\n"
                for msg in conversation_history[-10:]:
                    role = "You" if msg.get("role") == "assistant" else "Customer"
                    history_text += f"{role}: {msg.get('content', '')}\n"
            
            # LLM settings
            max_words = self.llm_settings.get("max_response_words", 40)
            personality = self.llm_settings.get("personality", "warm, patient, empathetic")
            
            # Detect customer mood/intent
            user_lower = user_text.lower()
            is_question = "?" in user_text or any(w in user_lower for w in ["what", "how", "why", "who", "where", "when", "which"])
            is_frustrated = any(w in user_lower for w in ["listen", "don't feel", "not happy", "annoying", "stop"])
            is_rejection = any(w in user_lower for w in ["no thanks", "not interested", "don't want", "no need"])
            is_no_challenge = any(w in user_lower for w in ["no challenge", "no problem", "everything fine", "don't have any"])
            is_asking_about_previous_call = any(w in user_lower for w in ["yesterday", "called before", "call me before", "last time", "previous"])
            
            # Build priority instructions based on context
            priority_instruction = ""
            if is_frustrated:
                priority_instruction = "\n\n⚠️ CUSTOMER SEEMS FRUSTRATED - Apologize briefly and listen. Don't push."
            elif is_rejection:
                priority_instruction = "\n\n⚠️ CUSTOMER SAID NO - Say 'No problem, take care!' and end. Do NOT try to convince them."
            elif is_asking_about_previous_call:
                priority_instruction = "\n\n⚠️ CUSTOMER ASKING ABOUT PREVIOUS CALL - Say 'Yeah, we called about the tax services' or similar. Acknowledge it naturally."
            elif is_question:
                priority_instruction = "\n\n⚠️ CUSTOMER ASKED A QUESTION - Answer briefly, then ask YOUR question from the list."
            elif is_no_challenge:
                priority_instruction = "\n\n⚠️ CUSTOMER HAS NO CHALLENGES - That's fine! Offer to end gracefully."
            
            # Make questions MANDATORY
            question_instruction = ""
            if self.current_stage == "qualification" and self.questions:
                current_q = self._get_current_question()
                if current_q:
                    q_text = current_q.get('question', '')
                    question_instruction = f"\n\n🎯 YOU MUST ASK THIS QUESTION: \"{q_text}\"\nDo NOT ask generic questions like 'What's on your mind?' - ASK THE SPECIFIC QUESTION ABOVE!"

            # Add language instruction to ensure LLM responds in correct language
            language_instruction = ""
            language_prefix = ""  # Goes at very start of prompt
            current_lang = self.get_language_name()
            current_lang_code = self.get_language_code()
            if current_lang_code != "en":
                # Strong instruction at both start AND end of prompt
                language_prefix = f"""🚨 CRITICAL: RESPOND ONLY IN {current_lang.upper()}! 🚨
You MUST speak {current_lang.upper()} for this entire conversation.
DO NOT use English words. Every single word must be in {current_lang}.

"""
                language_instruction = f"\n\n⚠️ REMINDER: RESPOND IN {current_lang.upper()} ONLY! No English!"
            
            # Use custom system prompt if available, otherwise build one
            if custom_system_prompt:
                system_prompt = f"""{language_prefix}{custom_system_prompt}

CURRENT CONTEXT:
- Customer name: {customer_name}
- Current stage: {self.current_stage}
- Stage goal: {stage_goal}
{kb_text}
{history_text}
{questions_text}
{objection_text}
{priority_instruction}
{question_instruction}
{language_instruction}

CRITICAL - NEVER SAY THESE ROBOTIC PHRASES:
- "Thank you for confirming"
- "How can I assist you today"
- "I completely understand"
- "I'm here to assist you"
- "May I ask"
- "I appreciate"
- "What's on your mind"
- "I hear you"

INSTEAD SAY THINGS LIKE:
- "Hey!", "Cool!", "Got it!", "No worries!"
- "[laughs]" for natural laughter - example: "[laughs] Nice try!"
- "So what's going on with your business?"
- "No problem, take care!"

FOR LAUGHTER:
- Use [laughs] tag for natural laugh sound
- Example: "[laughs] That's random! Anyway, what business are you in?"

IF CUSTOMER ASKS ABOUT PREVIOUS CALLS:
- Say "Yeah, we called about the tax services" - don't deny it!

Max {max_words} words. Sound human, not scripted."""
            else:
                # COMPACT PROMPT - Reduced from ~800 tokens to ~300 tokens for faster LLM response
                system_prompt = f"""{language_prefix}You're {agent_name} from {company}, on a call with {customer_name}.

RULES: Max {max_words} words. 1-2 sentences. Sound human, not robotic.
STAGE: {self.current_stage} | GOAL: {stage_goal}
{priority_instruction}
{question_instruction}
{language_instruction}

NEVER SAY: "Thank you for confirming", "How can I assist", "I completely understand", "May I ask"
DO SAY: "Great!", "Got it!", "No problem!", "Sure!", "So..."

If NO/NOT INTERESTED → "No problem, take care!" (end call)
{kb_text}{history_text}{questions_text}{objection_text}
Respond naturally:"""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ]

            max_tokens = 100  # Reduced from 250 for faster responses
            temperature = self.llm_settings.get("temperature", 0.7)

            # Use Groq if available (5-7x faster)
            if isinstance(client, GroqLLMService):
                self.log.debug("llm_request", {"provider": "groq"})
                raw_response = await client.get_response(messages, max_tokens, temperature)
            else:
                # Azure OpenAI
                response = await client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature
                )
                raw_response = response.choices[0].message.content.strip()
            
            # Post-process to remove robotic phrases
            cleaned_response = self._humanize_response(raw_response)
            
            return cleaned_response

        except Exception as e:
            self.log.error("llm_response", str(e))
            return self._replace_placeholders(
                self.general_responses.get("fallback", "Got it. How can I help?")
            )

    def _humanize_response(self, text: str) -> str:
        """Remove robotic phrases and make response more human"""

        # Use PostProcessor if available
        if HELPERS_AVAILABLE and self.post_processor:
            return self.post_processor.clean(text)

        # Fallback to original implementation
        import re

        use_laugh_tags = os.getenv("ELEVENLABS_MODEL", "").startswith("eleven_v3") or \
                         os.getenv("TTS_USE_LAUGH_TAGS", "false").lower() == "true"
        
        if use_laugh_tags:
            # Convert written laughter to [laughs] audio tag
            laughter_to_tag = {
                "Haha!": "[laughs] ",
                "Haha,": "[laughs] ",
                "Haha.": "[laughs] ",
                "haha!": "[laughs] ",
                "haha,": "[laughs] ",
                "haha.": "[laughs] ",
                "Hehe!": "[laughs] ",
                "Hehe,": "[laughs] ",
                "Ha!": "[laughs] ",
                "Hahaha": "[laughs harder] ",
                "hahaha": "[laughs harder] ",
            }
            for old, new in laughter_to_tag.items():
                text = text.replace(old, new)
            
            # Regex for remaining patterns
            text = re.sub(r'\b[Hh]a[Hh]a[Hh]?a?\b[!,.]?\s*', '[laughs] ', text)
            text = re.sub(r'\b[Hh]e[Hh]e[Hh]?e?\b[!,.]?\s*', '[laughs] ', text)
        else:
            # No laugh tags support - replace with natural reactions
            laughter_replacements = {
                "Haha!": "Oh!",
                "Haha,": "Oh,",
                "Haha.": "",
                "haha!": "Oh!",
                "haha,": "Oh,",
                "haha.": "",
                "Hehe!": "Oh!",
                "Hehe,": "Oh,",
                "hehe!": "Oh!",
                "hehe,": "Oh,",
                "Ha!": "Oh!",
                "ha!": "oh!",
                "Lol": "",
                "lol": "",
                "LOL": "",
                "Hahaha": "Oh wow",
                "hahaha": "oh wow",
            }
            
            for old, new in laughter_replacements.items():
                text = text.replace(old, new)
            
            # Regex for remaining laughter patterns
            text = re.sub(r'\b[Hh]a[Hh]a[Hh]?a?\b[!,.]?\s*', 'Oh, ', text)
            text = re.sub(r'\b[Hh]e[Hh]e[Hh]?e?\b[!,.]?\s*', '', text)
        
        # Phrases to remove completely
        remove_phrases = [
            "I completely understand.",
            "I understand completely.",
            "Thank you for your time today,",
            "Thank you for your time,",
            "Thank you for confirming,",
            "Thank you for confirming.",
            "I appreciate your time.",
            "I appreciate your patience.",
            "I appreciate you taking my call.",
            "I'm here to assist you with your business needs.",
            "I'm here to assist you.",
            "How can I assist you today?",
            "How may I assist you?",
            "I don't discuss personal matters.",
            "What's on your mind today?",
            "What's on your mind?",
            "I hear you!",
            "I hear you.",
            "It sounds like you had some thoughts you wanted to share.",
            "I didn't call you yesterday, but",
            "I didn't call you yesterday,",
            "I don't have any record of calling you",
            "Thank you for sharing that.",
            "I appreciate that.",
            "That's funny!",  # Sounds weird when TTS says it
        ]
        
        for phrase in remove_phrases:
            text = text.replace(phrase, "")
        
        # Case-insensitive removals
        case_insensitive_remove = [
            r"what's on your mind\??",
            r"i hear you!?",
            r"i appreciate your patience\.?",
            r"i appreciate your time\.?",
            r"thank you for (your )?patience\.?",
            r"i didn't call you yesterday[\.,]?\s*but\s*",
            r"that's (so )?funny!?",
            r"sounds like you're in a creative zone!?\s*",
        ]
        
        for pattern in case_insensitive_remove:
            text = re.sub(pattern, "", text, flags=re.IGNORECASE)
        
        # Replacements for more natural phrasing
        replacements = {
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
            "Don't hesitate to": "Just",
            "If you have any questions": "Any questions",
            "Is there anything else I can help you with?": "Anything else?",
            "Is there anything else?": "Anything else?",
            "I'm here now!": "",
            "Nice one!": "Oh, nice!",  # More natural
        }
        
        for old, new in replacements.items():
            text = text.replace(old, new)
        
        # Clean up extra spaces and punctuation
        text = re.sub(r'\s+', ' ', text)  # Multiple spaces
        text = re.sub(r'\s+([.,!?])', r'\1', text)  # Space before punctuation
        text = re.sub(r'^[,.\s]+', '', text)  # Leading punctuation
        text = re.sub(r'Oh,\s*Oh,', 'Oh,', text)  # Double "Oh,"
        text = re.sub(r'\[laughs\]\s*\[laughs\]', '[laughs]', text)  # Double laughs
        text = text.strip()
        
        # If response is now empty or too short, use a fallback
        if len(text) < 5:
            return "No problem, take care!"
        
        return text
    
    def get_call_summary(self) -> Dict:
        """Get summary of the call"""
        summary = {
            "outcome": self.call_outcome,
            "final_stage": self.current_stage,
            "questions_answered": self.current_question_index,
            "collected_answers": self.collected_answers,
            "language": self.get_language_name()
        }

        # Log call outcome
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
        # Convert old config format to new script format
        script = self._convert_old_config(config or {})
        customer_info = {
            "name": config.get("customer_name", "Customer") if config else "Customer",
            "phone": config.get("customer_phone", "") if config else ""
        }
        super().__init__(script, customer_info)
    
    def _convert_old_config(self, config: Dict) -> Dict:
        """Convert old config format to new script format"""
        return {
            "language": {
                "primary": config.get("language", "english"),
                "code": "en" if config.get("language", "english") == "english" else "ar"
            },
            "agent": {
                "name": config.get("agent_name", "Assistant"),
                "company": config.get("company", "Company"),
                "role": "Sales Assistant"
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
                    "message": config.get("consultation_offer", "Would you like to schedule a consultation?")
                },
                "closing": {
                    "goal": "End call",
                    "message": config.get("final_closing", "Thank you for your time!")
                }
            },
            "objection_handling": {},
            "general_responses": {},
            "llm_settings": config.get("llm_classification", {})
        }


class InboundCallAgent(ConversationAgent):
    """Simple inbound call handler"""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
    
    async def get_response(self, user_text: str, conversation_history: List[Dict] = None) -> str:
        return "Thank you for your call."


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
    def create_from_script(script: Dict, customer_info: Dict = None) -> DynamicCallAgent:
        """Create agent directly from script JSON"""
        return DynamicCallAgent(script, customer_info)
    
    @staticmethod
    def load_script(script_path: str) -> Dict:
        """Load script from JSON file"""
        with open(script_path, 'r', encoding='utf-8') as f:
            return json.load(f)