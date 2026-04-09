# services/digit_capture.py
import re
import logging

logger = logging.getLogger(__name__)

CAPTURE_RULES = {
    "cnic": {"length": 13, "pattern": r"^\d{13}$", "name": "CNIC"},
    "phone": {"length": 11, "pattern": r"^\d{11}$", "name": "Phone"},
    "otp": {"length": 6, "pattern": r"^\d{6}$", "name": "OTP"},
    "iban": {"length": 24, "pattern": r"^[A-Z0-9]{24}$", "name": "IBAN"},
    "age": {"length": 2, "pattern": r"^\d{1,3}$", "name": "Age"},
    "amount": {"length": None, "pattern": r"^\d+(\.\d{1,2})?$", "name": "Amount"},
}

# English number words to digits
ENGLISH_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "oh": "0", "o": "0",  # People say "oh" instead of "zero"
}

# Urdu number words to digits
URDU_WORDS = {
    "صفر": "0", "ایک": "1", "دو": "2", "تین": "3", "چار": "4",
    "پانچ": "5", "چھ": "6", "سات": "7", "آٹھ": "8", "نو": "9",
    "صِفر": "0", "اِیک": "1",  # Variations
}

class DigitCaptureManager:
    def __init__(self):
        self.active_field = None
        self.buffer = ""
        self.attempts = 0
        self.max_attempts = 15  # ✨ INCREASED from 3 to 15 (give more chances)

    def start_capture(self, field_type: str):
        """Switch to digit capture mode for a specific field."""
        if field_type not in CAPTURE_RULES:
            logger.warning(f"Unknown field type: {field_type}")
            return
        
        self.active_field = field_type
        self.buffer = ""
        self.attempts = 0
        logger.info(f"[TARGET] Started capturing: {field_type}")

    def process_text(self, text: str):
        """
        Feed transcribed text, extract digits from:
        - Raw digits: "42101"
        - English words: "four two one zero one"
        - Urdu words: "چار دو ایک صفر ایک"
        - Mixed: "42-101-1234567-8"
        """
        if not self.active_field:
            return None

        rule = CAPTURE_RULES[self.active_field]
        self.attempts += 1

        logger.debug(f"Processing for {self.active_field}: '{text}'")

        # ✨ IMPROVED: Filter out obvious hallucinations
        if len(text) > 50 and len(set(text)) < len(text) * 0.1:
            logger.warning(f"[WARN] Skipping hallucination: {text[:50]}...")
            return None

        # 1. Extract raw digits
        raw_digits = re.findall(r"\d", text)
        
        # 2. Convert English number words to digits
        text_lower = text.lower()
        for word, digit in ENGLISH_WORDS.items():
            if word in text_lower:
                raw_digits.append(digit)
        
        # 3. Convert Urdu number words to digits
        for word, digit in URDU_WORDS.items():
            if word in text:
                raw_digits.append(digit)
        
        # 4. Add to buffer
        for digit in raw_digits:
            self.buffer += digit
        
        logger.debug(f"Buffer now: {self.buffer} (length: {len(self.buffer)})")

        # 5. Trim if exceeds expected length
        if rule["length"] and len(self.buffer) > rule["length"]:
            # Keep the most recent digits
            self.buffer = self.buffer[-rule["length"]:]
            logger.debug(f"Trimmed buffer to: {self.buffer}")

        # 6. Validate if we have enough digits
        if rule["length"]:
            # For fixed-length fields
            if len(self.buffer) == rule["length"]:
                if re.match(rule["pattern"], self.buffer):
                    result = self.buffer
                    logger.info(f"[OK] Captured {self.active_field}: {result}")
                    self._reset()
                    return result
                else:
                    logger.warning(f"[ERROR] Buffer doesn't match pattern: {self.buffer}")
            # ✨ CHANGED: Only accept partial if REALLY close (within 1 digit)
            elif abs(len(self.buffer) - rule["length"]) <= 1 and self.attempts >= self.max_attempts:
                logger.warning(f"[WARN] Max attempts reached, accepting partial: {self.buffer}")
                result = self.buffer
                self._reset()
                return result
        else:
            # For variable-length fields (like amount)
            if len(self.buffer) > 0 and re.match(rule["pattern"], self.buffer):
                result = self.buffer
                logger.info(f"[OK] Captured {self.active_field}: {result}")
                self._reset()
                return result

        # 7. Still collecting - return progress
        return None

    def get_progress(self) -> str:
        """Get current capture progress"""
        if not self.active_field:
            return ""
        
        rule = CAPTURE_RULES[self.active_field]
        if rule["length"]:
            return f"{len(self.buffer)}/{rule['length']} digits"
        else:
            return f"{len(self.buffer)} digits"

    def is_active(self) -> bool:
        """Check if currently capturing"""
        return self.active_field is not None

    def get_field_name(self) -> str:
        """Get human-readable name of current field"""
        if self.active_field:
            return CAPTURE_RULES[self.active_field]["name"]
        return ""

    def _reset(self):
        """Reset capture state"""
        self.active_field = None
        self.buffer = ""
        self.attempts = 0
        logger.debug("🔄 Capture reset")

    def cancel(self):
        """Cancel current capture"""
        field = self.active_field
        self._reset()
        logger.info(f"[ERROR] Cancelled capture: {field}")