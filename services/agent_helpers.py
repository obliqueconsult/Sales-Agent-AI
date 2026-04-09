# services/agent_helpers.py
"""
Helper classes for conversation agent - modular components

UPDATED: Intent classification now includes affirm, deny, answer, unclear, off_topic, question
"""

import os
import re
import json
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

from services.call_logger import CallLogger, get_logger

# Import Groq if available
try:
    from services.groq_llm import GroqLLMService
    GROQ_AVAILABLE = True
except ImportError:
    GROQ_AVAILABLE = False


class IntentType(str, Enum):
    """Customer intent categories - UPDATED with affirm/deny/off_topic"""
    AFFIRM = "affirm"          # Simple yes/confirmation (yes, correct, that's right, speaking)
    DENY = "deny"              # Simple no/negation without rejection (no, not really, I don't think so)
    ANSWER = "answer"          # Providing substantive information (I ship to 5 countries, we have 50 employees)
    QUESTION = "question"      # Asking for information (what do you offer? how does it work?)
    REJECTION = "rejection"    # Explicit refusal to continue (not interested, no thanks, stop calling)
    OFF_TOPIC = "off_topic"    # Completely unrelated response (talking about weather, random tangent)
    COMMITMENT = "commitment"  # Strong positive intent to proceed (let's do it, sign me up, I want that)
    UNCLEAR = "unclear"        # Cannot determine intent


@dataclass
class IntentResult:
    """Structured intent classification result"""
    intent: IntentType
    confidence: float
    raw_response: str = ""
    secondary_intent: Optional[IntentType] = None  # For multi-intent responses

    def to_dict(self) -> Dict:
        return {
            "intent": self.intent.value,
            "confidence": self.confidence,
            "secondary_intent": self.secondary_intent.value if self.secondary_intent else None
        }


class StageManager:
    """Manages conversation stage transitions"""

    def __init__(self, flow: Dict, stages: List[str], logger: CallLogger = None):
        self.flow = flow
        self.stages = stages
        self.current_index = 0
        self.current_stage = stages[0] if stages else "identity"
        self.log = logger or get_logger()

    def get_current_config(self) -> Dict:
        """Get configuration for current stage"""
        return self.flow.get(self.current_stage, {})

    def get_next_stage(self) -> str:
        """Get the next stage in sequence"""
        if self.current_index < len(self.stages) - 1:
            return self.stages[self.current_index + 1]
        return "closing"

    def move_to(self, new_stage: str, reason: str = None) -> bool:
        """Move to a new stage"""
        old_stage = self.current_stage

        if new_stage in self.stages:
            self.current_stage = new_stage
            self.current_index = self.stages.index(new_stage)
            self.log.stage_change(old_stage, new_stage, reason)
            return True

        # Try next stage if unknown
        next_stage = self.get_next_stage()
        if next_stage != self.current_stage:
            self.current_stage = next_stage
            self.current_index = self.stages.index(next_stage)
            self.log.stage_change(old_stage, next_stage, f"fallback from unknown: {new_stage}")
            return True

        return False

    def is_closing(self) -> bool:
        """Check if in closing stage"""
        return self.current_stage == "closing"

    def get_stage_message(self) -> str:
        """Get the message for current stage"""
        config = self.get_current_config()
        return config.get("message", "")


class IntentClassifier:
    """LLM-based intent classification with structured JSON output"""

    INTENT_PROMPT = """Classify customer response intent. Return JSON only.

Context: {context}
Customer said: "{text}"

Intent categories (choose ONE primary):
- affirm: Simple confirmation/yes (yes, yeah, correct, that's right, speaking, sure, okay)
- deny: Simple negation without rejection (no, not really, I don't think so, not at the moment)
- answer: Providing substantive info (I ship locally, we have 50 employees, about $1M revenue)
- question: Asking for information (what do you offer? how much? can you explain?)
- rejection: EXPLICIT refusal to continue (not interested, no thanks, stop calling, remove me)
- off_topic: Completely unrelated (talking about weather, random tangent, gibberish)
- commitment: Strong intent to proceed (let's do it, sign me up, I'm interested, schedule a call)
- unclear: Cannot determine intent

IMPORTANT DISTINCTIONS:
- "no" alone = deny (not rejection unless context shows refusal)
- "no thanks" or "not interested" = rejection
- "yes" or "sure" = affirm
- "yes, let's schedule" = commitment
- Random numbers or gibberish = unclear or off_topic

Return: {{"intent": "category", "confidence": 0.0-1.0}}"""

    # Keyword patterns for fast classification (before LLM)
    AFFIRM_PATTERNS = [
        "yes", "yeah", "yep", "yup", "correct", "that's right", "thats right",
        "speaking", "this is", "sure", "okay", "ok", "alright", "right",
        "absolutely", "definitely", "of course", "indeed", "uh huh", "mm hmm",
        "go ahead", "please", "i am", "i'm him", "i'm her", "that's me"
    ]
    
    DENY_PATTERNS = [
        "no", "nope", "nah", "not really", "i don't think so", "dont think so",
        "not at the moment", "not right now", "not today", "maybe later",
        "i'm not sure", "im not sure", "not exactly", "not quite"
    ]
    
    REJECTION_PATTERNS = [
        "not interested", "no thanks", "no thank you", "don't call", "dont call",
        "stop calling", "remove me", "take me off", "unsubscribe", "do not call",
        "leave me alone", "not for me", "i'll pass", "pass", "no way"
    ]
    
    QUESTION_INDICATORS = ["?", "what", "how", "why", "who", "where", "when", "which", "can you", "could you", "tell me"]
    
    COMMITMENT_PATTERNS = [
        "let's do it", "lets do it", "sign me up", "i'm interested", "im interested",
        "schedule", "set up", "book", "i want", "i need", "send me", "call me back",
        "i'd like", "id like", "count me in", "sounds good let's", "yes please proceed"
    ]
    
    OFF_TOPIC_INDICATORS = [
        "weather", "sports", "game last night", "did you see", "by the way",
        "random question", "off topic", "unrelated"
    ]

    def __init__(self, llm_client, logger: CallLogger = None):
        self.client = llm_client
        self.log = logger or get_logger()

    async def classify(self, user_text: str, context: str = "") -> IntentResult:
        """Classify intent using LLM only - no keyword matching"""
        # All classification done by LLM for nuanced understanding
        try:
            return await self._llm_classify(user_text, context)
        except Exception as e:
            self.log.error("intent_classification", str(e))
            return IntentResult(IntentType.UNCLEAR, 0.0, str(e))

    def _fast_classify(self, text_lower: str, context: str = "") -> Optional[IntentResult]:
        """Fast keyword-based classification for common patterns"""
        import string
        
        # Clean text for matching
        text_clean = text_lower.translate(str.maketrans('', '', string.punctuation)).strip()
        words = text_clean.split()
        word_count = len(words)
        
        # Very short responses (1-3 words) - high confidence keyword matching
        if word_count <= 3:
            # Check rejection first (highest priority for short responses)
            for pattern in self.REJECTION_PATTERNS:
                if pattern in text_lower or text_clean == pattern.replace(" ", ""):
                    return IntentResult(IntentType.REJECTION, 0.95)
            
            # Check affirm
            for pattern in self.AFFIRM_PATTERNS:
                if text_clean == pattern or text_lower.startswith(pattern):
                    return IntentResult(IntentType.AFFIRM, 0.9)
            
            # Check deny (simple no without rejection context)
            for pattern in self.DENY_PATTERNS:
                if text_clean == pattern or text_lower == pattern:
                    return IntentResult(IntentType.DENY, 0.85)
            
            # Single word "no" - check context to distinguish deny vs rejection
            if text_clean == "no":
                # If context suggests a yes/no question, it's deny
                # If context suggests offer/interest question, could be rejection
                context_lower = context.lower() if context else ""
                if any(w in context_lower for w in ["interested", "want to", "would you like"]):
                    return IntentResult(IntentType.DENY, 0.7)  # Lower confidence, might be rejection
                return IntentResult(IntentType.DENY, 0.85)
        
        # Check for questions (any length)
        if "?" in text_lower or (word_count <= 10 and any(text_lower.startswith(q) for q in ["what", "how", "why", "who", "where", "when", "which", "can you", "could you"])):
            return IntentResult(IntentType.QUESTION, 0.9)
        
        # Check commitment patterns
        for pattern in self.COMMITMENT_PATTERNS:
            if pattern in text_lower:
                return IntentResult(IntentType.COMMITMENT, 0.85)
        
        # Check rejection patterns (longer text)
        for pattern in self.REJECTION_PATTERNS:
            if pattern in text_lower:
                return IntentResult(IntentType.REJECTION, 0.9)
        
        # Check off-topic indicators
        for indicator in self.OFF_TOPIC_INDICATORS:
            if indicator in text_lower:
                return IntentResult(IntentType.OFF_TOPIC, 0.7)
        
        # Medium-length responses (4-15 words) without clear patterns
        if 4 <= word_count <= 15:
            # Check if it looks like an answer (contains numbers, names, or descriptive info)
            has_numbers = any(c.isdigit() for c in text_lower)
            has_descriptive = any(w in text_lower for w in ["about", "around", "approximately", "usually", "typically", "we", "our", "my", "i have", "we have"])
            
            if has_numbers or has_descriptive:
                return IntentResult(IntentType.ANSWER, 0.7)
        
        # Long responses - likely answer or unclear
        if word_count > 15:
            return IntentResult(IntentType.ANSWER, 0.6)
        
        # No clear pattern - return low confidence for LLM to handle
        return IntentResult(IntentType.UNCLEAR, 0.3)

    async def _llm_classify(self, user_text: str, context: str = "") -> IntentResult:
        """LLM-based classification for complex cases"""
        try:
            prompt = self.INTENT_PROMPT.format(
                context=context[:200],
                text=user_text[:300]
            )

            messages = [
                {"role": "system", "content": "Classify intents. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ]

            # Get LLM response
            if GROQ_AVAILABLE and isinstance(self.client, GroqLLMService):
                raw = await self.client.get_response(messages, max_tokens=50, temperature=0)
            else:
                response = await self.client.chat.completions.create(
                    model=os.getenv("GPT_DEPLOYMENT", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=50,
                    temperature=0
                )
                raw = response.choices[0].message.content.strip()

            result = self._parse_response(raw)
            self.log.intent_classified(user_text, result.intent.value, result.confidence)
            return result

        except Exception as e:
            self.log.error("llm_intent_classification", str(e))
            return IntentResult(IntentType.UNCLEAR, 0.0, str(e))

    def _parse_response(self, raw: str) -> IntentResult:
        """Parse JSON response with fallback logic"""
        try:
            raw = raw.strip()

            # Extract JSON if wrapped in markdown
            if "```" in raw:
                match = re.search(r'```(?:json)?\s*(.*?)\s*```', raw, re.DOTALL)
                if match:
                    raw = match.group(1)

            data = json.loads(raw)
            intent_str = data.get("intent", "unclear").lower()
            confidence = float(data.get("confidence", 0.5))

            # Validate intent
            try:
                intent = IntentType(intent_str)
            except ValueError:
                # Try to match partial
                for it in IntentType:
                    if it.value in intent_str or intent_str in it.value:
                        intent = it
                        break
                else:
                    intent = IntentType.UNCLEAR

            return IntentResult(intent, confidence, raw)

        except json.JSONDecodeError:
            # Fallback: extract intent from raw text
            raw_lower = raw.lower()
            for it in IntentType:
                if it.value in raw_lower:
                    return IntentResult(it, 0.5, raw)
            return IntentResult(IntentType.UNCLEAR, 0.0, raw)


class ResponseCache:
    """Language and script-aware response cache"""

    def __init__(self, language_code: str = "en", script_id: str = None):
        self.language = language_code
        self.script_id = script_id
        self._cache = self._build_cache()

    def _build_cache(self) -> Dict[str, Dict[str, str]]:
        """Build language-aware cache"""
        return {
            "en": {
                # Confirmations - return prefix only (agent continues)
                "yes": "Great! ",
                "yeah": "Great! ",
                "sure": "Perfect! ",
                "okay": "Got it! ",
                "ok": "Got it! ",
                # Rejections - full response (ends conversation)
                "no": None,  # Don't cache - could be deny or rejection based on context
                "nope": None,
                "not interested": "No problem at all. Take care!",
                "no thanks": "No problem. Have a great day!",
                "busy": "No problem, take care!",
                # Closing
                "thank you": "Thank you! Have a great day!",
                "thanks": "Thanks! Have a great day!",
                "bye": "Goodbye! Take care!",
                "goodbye": "Goodbye! Take care!",
            },
            "ar": {
                "نعم": "ممتاز! ",
                "أيوه": "تمام! ",
                "طبعا": "رائع! ",
                "ماشي": "حسناً! ",
                "لا": None,
                "مش مهتم": "تمام، شكراً لوقتك!",
                "مشغول": "لا مشكلة، مع السلامة!",
                "شكرا": "شكراً لك! يوم سعيد!",
                "مع السلامة": "مع السلامة!",
            },
            "ur": {
                "جی ہاں": "بہت اچھا! ",
                "ٹھیک ہے": "بالکل! ",
                "نہیں": None,
                "شکریہ": "شکریہ! اللہ حافظ!",
            }
        }

    def get(self, text: str, stage: str = None) -> Optional[str]:
        """DISABLED - All responses generated by LLM"""
        # Cache disabled for full LLM-based processing
        return None

    def update_language(self, language_code: str):
        """Update cache language"""
        self.language = language_code


class PostProcessor:
    """Clean and humanize LLM responses"""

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
    ]

    REPLACEMENTS = {
        "I understand.": "Got it.",
        "I see.": "Got it.",
        "That's great to hear!": "Nice!",
        "Absolutely!": "Sure!",
        "Certainly!": "Sure!",
        "Of course!": "Sure!",
        "May I ask": "So",
        "Would you mind": "Can you",
        "I would be happy to": "I can",
        "I'd be happy to": "I can",
    }

    def __init__(self, use_laugh_tags: bool = False):
        self.use_laugh_tags = use_laugh_tags

    def clean(self, text: str) -> str:
        """Clean and humanize response"""
        if not text:
            return "No problem, take care!"

        text = self._process_laughter(text)

        for phrase in self.REMOVE_PHRASES:
            text = text.replace(phrase, "")

        for old, new in self.REPLACEMENTS.items():
            text = text.replace(old, new)

        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'\s+([.,!?])', r'\1', text)
        text = re.sub(r'^[,.\s]+', '', text)
        text = text.strip()

        if len(text) < 5:
            return "No problem, take care!"

        return text

    def _process_laughter(self, text: str) -> str:
        """Convert laughter text to appropriate format"""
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


class PromptBuilder:
    """Build compact, efficient prompts for LLM"""

    def __init__(self, agent_config: Dict, knowledge_base: Dict, llm_settings: Dict):
        self.agent = agent_config
        self.kb = knowledge_base
        self.settings = llm_settings

    def build_system_prompt(
        self,
        stage: str,
        stage_goal: str,
        language: str,
        customer_name: str,
        current_question: str = None,
        history: List[Dict] = None,
        custom_prompt: str = None
    ) -> str:
        """Build compact system prompt"""

        agent_name = self.agent.get("name", "Assistant")
        company = self.agent.get("company", "Company")
        max_words = self.settings.get("max_response_words", 30)

        lang_prefix = ""
        if language not in ["en", "english"]:
            lang_prefix = f"RESPOND IN {language.upper()} ONLY.\n\n"

        identity = f"{lang_prefix}You're {agent_name} from {company}, talking to {customer_name}."
        stage_ctx = f"\nStage: {stage} | Goal: {stage_goal}"

        q_instruction = ""
        if current_question:
            q_instruction = f'\n\nASK THIS: "{current_question}"'

        kb_text = ""
        if self.kb:
            kb_items = list(self.kb.items())[:3]
            if kb_items:
                kb_text = "\n\nKB: " + " | ".join([f"{k}: {v[:60]}" for k, v in kb_items])

        history_text = ""
        if history:
            recent = history[-3:]
            turns = []
            for msg in recent:
                role = "You" if msg.get("role") == "assistant" else "C"
                turns.append(f"{role}: {msg.get('content', '')[:50]}")
            if turns:
                history_text = "\n\nRecent:\n" + "\n".join(turns)

        rules = f"""

RULES:
- Max {max_words} words, 1-2 sentences
- If NO/NOT INTERESTED → "No problem, take care!" (end)
- Answer questions briefly, then continue
- Sound natural, not robotic"""

        if custom_prompt:
            return f"{lang_prefix}{custom_prompt}\n\nContext: {customer_name}, stage={stage}{kb_text}{history_text}{q_instruction}"

        return identity + stage_ctx + kb_text + history_text + q_instruction + rules

    def get_kb_facts(self, query: str, top_k: int = 3) -> List[Tuple[str, str]]:
        """Get most relevant KB facts"""
        if not self.kb:
            return []

        query_lower = query.lower()
        scored = []

        for key, value in self.kb.items():
            score = 0
            if key.lower() in query_lower:
                score += 2
            for word in query_lower.split():
                if word in key.lower() or word in value.lower():
                    score += 1
            scored.append((score, key, value))

        scored.sort(reverse=True, key=lambda x: x[0])
        return [(k, v) for _, k, v in scored[:top_k]]