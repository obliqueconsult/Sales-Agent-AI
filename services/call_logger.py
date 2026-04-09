# services/call_logger.py
"""
Structured logging for call agent with PII redaction
"""

import logging
import re
import json
from typing import Any, Dict, Optional
from datetime import datetime
from functools import lru_cache


class CallLogger:
    """Structured logger with automatic PII redaction"""

    # PII patterns to redact
    PHONE_PATTERN = re.compile(r'\+?\d{10,15}')
    EMAIL_PATTERN = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')

    def __init__(self, call_id: str = None, logger_name: str = "call_agent"):
        self.call_id = call_id or "unknown"
        self.logger = logging.getLogger(logger_name)

        # Configure if not already done
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter(
                '%(asctime)s | %(levelname)s | %(message)s',
                datefmt='%H:%M:%S'
            ))
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)

    def _redact_pii(self, text: str) -> str:
        """Redact phone numbers and emails from text"""
        if not text:
            return text

        # Redact phone numbers
        text = self.PHONE_PATTERN.sub('[PHONE]', str(text))
        # Redact emails
        text = self.EMAIL_PATTERN.sub('[EMAIL]', text)

        return text

    def _format_event(self, event: str, data: Dict[str, Any] = None) -> str:
        """Format event as structured log message"""
        base = {
            "call_id": self.call_id[:8] if self.call_id else "unknown",
            "event": event,
            "ts": datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }

        if data:
            # Redact PII from string values
            safe_data = {}
            for k, v in data.items():
                if isinstance(v, str):
                    safe_data[k] = self._redact_pii(v)
                else:
                    safe_data[k] = v
            base.update(safe_data)

        return json.dumps(base, ensure_ascii=False)

    # Stage events
    def stage_change(self, old_stage: str, new_stage: str, reason: str = None):
        """Log stage transition"""
        self.logger.info(self._format_event("stage_change", {
            "old": old_stage,
            "new": new_stage,
            "reason": reason
        }))

    # Intent events
    def intent_classified(self, user_text: str, intent: str, confidence: float = None):
        """Log intent classification result"""
        self.logger.info(self._format_event("intent", {
            "text": self._redact_pii(user_text[:50]) + ("..." if len(user_text) > 50 else ""),
            "intent": intent,
            "confidence": confidence
        }))

    # Response events
    def response_generated(self, source: str, response: str, latency_ms: int = None):
        """Log response generation"""
        self.logger.info(self._format_event("response", {
            "source": source,  # "cache", "llm", "script"
            "text": self._redact_pii(response[:80]) + ("..." if len(response) > 80 else ""),
            "latency_ms": latency_ms
        }))

    # Cache events
    def cache_hit(self, key: str):
        """Log cache hit"""
        self.logger.debug(self._format_event("cache_hit", {"key": key}))

    def cache_miss(self, key: str, reason: str = None):
        """Log cache miss"""
        self.logger.debug(self._format_event("cache_miss", {"key": key, "reason": reason}))

    # Error events
    def error(self, operation: str, error: str, details: Dict = None):
        """Log error"""
        data = {"operation": operation, "error": str(error)}
        if details:
            data.update(details)
        self.logger.error(self._format_event("error", data))

    # Sentiment events
    def sentiment_change(self, old: str, new: str, score: float):
        """Log sentiment change"""
        self.logger.info(self._format_event("sentiment", {
            "old": old,
            "new": new,
            "score": round(score, 2)
        }))

    # Language events
    def language_switch(self, from_lang: str, to_lang: str):
        """Log language switch"""
        self.logger.info(self._format_event("language_switch", {
            "from": from_lang,
            "to": to_lang
        }))

    # Call outcome
    def call_outcome(self, outcome: str, stage: str, answers_collected: int = 0):
        """Log call outcome"""
        self.logger.info(self._format_event("call_outcome", {
            "outcome": outcome,
            "final_stage": stage,
            "answers": answers_collected
        }))

    # Debug helper
    def debug(self, message: str, data: Dict = None):
        """Debug log"""
        self.logger.debug(self._format_event("debug", {"msg": message, **(data or {})}))

    # Info helper
    def info(self, message: str, data: Dict = None):
        """Info log"""
        self.logger.info(self._format_event("info", {"msg": message, **(data or {})}))


# Singleton-ish factory
_loggers: Dict[str, CallLogger] = {}

def get_logger(call_id: str = None) -> CallLogger:
    """Get or create a logger for a call"""
    key = call_id or "default"
    if key not in _loggers:
        _loggers[key] = CallLogger(call_id)
    return _loggers[key]

def clear_logger(call_id: str):
    """Clear logger for a call (cleanup)"""
    if call_id in _loggers:
        del _loggers[call_id]
