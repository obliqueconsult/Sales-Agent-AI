# call_session.py - FIXED VERSION with better error handling
"""
Twilio Call Session - I/O layer for Twilio
Fixed WebSocket handling to prevent disconnections
"""

import base64
import json
import wave
import numpy as np
import logging
import asyncio
from datetime import datetime
from fastapi import WebSocket

from utils.audio import mulaw_to_pcm16
from services.call_processor import CallProcessor

logger = logging.getLogger(__name__)

class CallSession:
    """Twilio I/O Layer"""
    
    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, processor: CallProcessor):
        self.ws = ws
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.processor = processor
        self.audio_format = processor.audio_format
        self.buffer = bytearray()
        
        # Audio settings - OPTIMIZED FOR SPEED
        self.min_rms_threshold = 900  # Reduced for faster detection
        self.buffer_size_seconds = 1.5  # Reduced from 3 - faster response
        self.bot_speaking = False
        
        # Speech detection - OPTIMIZED
        self.speech_detected = False
        self.silence_chunks = 0
        self.required_silence_chunks = 6  # Reduced from 10 - faster (0.3s instead of 0.5s)
        
        # WebSocket health check
        self.ws_connected = True
        
        # Recording
        ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        self.customer_wav = wave.open(f"rec_{self.call_sid}_{ts}_customer.wav", "wb")
        self.customer_wav.setnchannels(1)
        self.customer_wav.setsampwidth(2)
        self.customer_wav.setframerate(8000)
        
        self.bot_wav = wave.open(f"rec_{self.call_sid}_{ts}_bot.wav", "wb")
        self.bot_wav.setnchannels(1)
        self.bot_wav.setsampwidth(2)
        self.bot_wav.setframerate(8000)
        
        logger.info(f"📞 CallSession initialized: {call_sid}")
    
    async def handle_media(self, payload_b64: str):
        try:
            pcm16 = mulaw_to_pcm16(payload_b64)
            self.customer_wav.writeframes(pcm16)
            
            # Skip all processing while bot is speaking
            if self.bot_speaking:
                return
            
            # Check if this chunk has speech
            audio_array = np.frombuffer(pcm16, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))
            
            if rms >= self.min_rms_threshold:
                # Speech detected!
                self.speech_detected = True
                self.silence_chunks = 0
                self.buffer.extend(pcm16)
            else:
                # Silence
                if self.speech_detected:
                    # We had speech before, now silence
                    self.silence_chunks += 1
                    self.buffer.extend(pcm16)
                # else: No speech yet, don't buffer
            
            # Process only if: we detected speech + enough silence after
            buffer_threshold = 8000 * 2 * self.buffer_size_seconds
            if self.speech_detected and self.silence_chunks >= self.required_silence_chunks:
                if len(self.buffer) >= buffer_threshold:
                    print(f"[{self.call_sid}] 🎯 Speech + silence detected, processing...")
                    await self._process_buffer()
                    self.buffer.clear()
                    self.speech_detected = False
                    self.silence_chunks = 0
            elif len(self.buffer) >= buffer_threshold * 2:
                # Safety: buffer too full, process anyway
                print(f"[{self.call_sid}] [WARN] Buffer overflow, processing...")
                await self._process_buffer()
                self.buffer.clear()
                self.speech_detected = False
                self.silence_chunks = 0
        
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error: {e}")
    
    def _is_audio_valid(self, audio_bytes: bytes) -> bool:
        """Check if audio has sufficient energy"""
        try:
            audio_array = np.frombuffer(audio_bytes, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))
            
            if rms < self.min_rms_threshold:
                logger.debug(f"[{self.call_sid}] Audio too quiet: {rms:.0f}")
                return False
            return True
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error checking audio: {e}")
            return True
    
    def _is_hallucination(self, text: str) -> bool:
        """Check if text is hallucination"""
        if not text or not text.strip():
            return True
        
        import string
        text_clean = text.lower().strip().translate(str.maketrans('', '', string.punctuation))
        
        if len(text_clean) < 2:
            return True
        
        # Check for repetitive words (hallucination pattern)
        words = text_clean.split()
        if len(words) >= 4:
            # Count word frequency
            from collections import Counter
            word_counts = Counter(words)
            # If any single word appears more than 40% of the time, it's repetitive
            for word, count in word_counts.items():
                if count / len(words) > 0.4:
                    logger.warning(f"[{self.call_sid}] Filtered repetitive word '{word}': '{text}'")
                    return True
        
        # Common Whisper hallucinations
        exact_hallucinations = [
            "music", "song", "singing",
            "thank you for watching",
            "thanks for watching",
            "please subscribe",
            "subscribe to my channel",
            "welcome to our channel",
            "welcome to my channel",
        ]
        
        for hallucination in exact_hallucinations:
            if hallucination in text_clean:
                logger.warning(f"[{self.call_sid}] Filtered hallucination: '{text}'")
                return True
        
        # Filter phrases about videos/delivery (common hallucination)
        video_phrases = ["deliver", "video", "daily"]
        video_count = sum(1 for phrase in video_phrases if phrase in text_clean)
        if video_count >= 2:
            logger.warning(f"[{self.call_sid}] Filtered video-related hallucination: '{text}'")
            return True
        
        return False


    async def _process_buffer(self):
        """Process accumulated audio buffer"""
        try:
            print(f"[{self.call_sid}] 🔍 Processing buffer: {len(self.buffer)} bytes")
            
            if not self._is_audio_valid(bytes(self.buffer)):
                print(f"[{self.call_sid}] [ERROR] Audio invalid, skipping")
                return
            
            print(f"[{self.call_sid}] [OK] Audio valid")
            
            # Amplify if needed
            audio_array = np.frombuffer(bytes(self.buffer), dtype=np.int16)
            max_amplitude = max(abs(audio_array.min()), abs(audio_array.max()))
            
            if max_amplitude < 12000:
                amplification = 15000 / max(max_amplitude, 1)
                audio_array = np.clip(audio_array * amplification, -32767, 32767).astype(np.int16)
                print(f"[{self.call_sid}] 🔊 Amplified {amplification:.1f}x")
                processed_audio = audio_array.tobytes()
            else:
                print(f"[{self.call_sid}] Audio level OK: {max_amplitude}")
                processed_audio = bytes(self.buffer)
            
            # Translate
            print(f"[{self.call_sid}] 🎤 Calling Whisper...")
            english_text = await self.processor.translate_audio_to_english(
                processed_audio, source_language="ur"
            )
            print(f"[{self.call_sid}] 📝 Whisper returned: '{english_text}'")
            
            if self._is_hallucination(english_text):
                print(f"[{self.call_sid}] [ERROR] Filtered as hallucination")
                return
            
            print(f"[{self.call_sid}] [OK] Valid transcription")
            logger.info(f"[{self.call_sid}] Customer: {english_text}")
            
            self.processor.save_message("customer", english_text)
            self.processor.add_to_history("user", english_text)
            
            print(f"[{self.call_sid}] 🤖 Getting agent response...")
            response = await self.processor.get_agent_response(english_text)
            logger.info(f"[{self.call_sid}] Agent: {response}")
            
            self.processor.save_message("bot", response)
            self.processor.add_to_history("assistant", response)
            
            print(f"[{self.call_sid}] 🔊 Generating TTS...")
            audio_bytes = await self.processor.synthesize_speech(response)
            self.bot_wav.writeframes(audio_bytes)
            
            print(f"[{self.call_sid}] 📤 Sending audio to caller...")
            await self._send_audio_chunks(audio_bytes)
            print(f"[{self.call_sid}] [OK] Complete")
        
        except Exception as e:
            logger.error(f"[{self.call_sid}] Processing error: {e}")
            import traceback
            traceback.print_exc()
    
    async def _send_audio_chunks(self, audio_bytes: bytes):
        """Send audio to Twilio with robust error handling"""
        import audioop
        
        try:
            if not self.ws_connected:
                print(f"[{self.call_sid}] [WARN] WebSocket not connected, skipping audio")
                return
            
            print(f"[{self.call_sid}] 🎵 Sending {len(audio_bytes)} bytes")
            
            if self.audio_format == "ulaw":
                mulaw_audio = audio_bytes
            else:
                mulaw_audio = audioop.lin2ulaw(audio_bytes, 2)
            
            self.bot_speaking = True
            self.buffer.clear()
            
            chunk_count = 0
            failed_chunks = 0
            
            for i in range(0, len(mulaw_audio), 160):
                if not self.ws_connected:
                    print(f"[{self.call_sid}] [WARN] WebSocket disconnected, stopping at chunk {chunk_count}")
                    break
                
                chunk = mulaw_audio[i:i + 160]
                if len(chunk) < 160:
                    chunk = chunk + b'\xff' * (160 - len(chunk))
                
                msg = {
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {"payload": base64.b64encode(chunk).decode("utf-8")}
                }
                
                try:
                    await self.ws.send_text(json.dumps(msg))
                    chunk_count += 1
                    
                    # Small delay every 50 chunks to prevent overwhelming
                    if chunk_count % 50 == 0:
                        await asyncio.sleep(0.02)
                    
                except Exception as send_error:
                    failed_chunks += 1
                    if failed_chunks == 1:
                        print(f"[{self.call_sid}] [WARN] Send error at chunk {chunk_count}: {send_error}")
                    
                    if failed_chunks > 10:
                        print(f"[{self.call_sid}] [ERROR] Too many failed chunks, stopping")
                        self.ws_connected = False
                        break
            
            if chunk_count > 0:
                print(f"[{self.call_sid}] [OK] Sent {chunk_count} chunks ({failed_chunks} failed)")
            else:
                print(f"[{self.call_sid}] [ERROR] No chunks sent - connection dead")
            
            # Buffer for audio playback
            await asyncio.sleep(0.5)
            
        except Exception as e:
            logger.error(f"[{self.call_sid}] Speak error: {e}")
            self.ws_connected = False
        finally:
            self.bot_speaking = False
            print(f"[{self.call_sid}] 🎤 Now listening...")
    
    async def send_opening(self, text: str):
        """Send opening message"""
        try:
            print(f"[{self.call_sid}] 🔊 Sending opening...")
            audio_bytes = await self.processor.synthesize_speech(text)
            self.bot_wav.writeframes(audio_bytes)
            
            await self._send_audio_chunks(audio_bytes)
            
            self.processor.save_message("bot", text)
            self.processor.add_to_history("assistant", text)
            
            print(f"[{self.call_sid}] [OK] Opening message sent")
        except Exception as e:
            logger.error(f"[{self.call_sid}] Opening error: {e}")
            import traceback
            traceback.print_exc()
    
    async def close(self):
        """Clean up resources"""
        try:
            self.ws_connected = False
            self.customer_wav.close()
            self.bot_wav.close()
            logger.info(f"[{self.call_sid}] Recordings saved")
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error closing WAV: {e}")
        
        try:
            self.processor.close()
            logger.info(f"[{self.call_sid}] Processor closed")
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error closing processor: {e}")


class SessionManager:
    """Manage multiple concurrent calls"""
    
    def __init__(self):
        self._sessions = {}
        logger.info("📋 SessionManager initialized")
    
    def add(self, session: CallSession):
        self._sessions[session.stream_sid] = session
        logger.info(f"➕ Session added: {session.stream_sid} (total: {len(self._sessions)})")
    
    def remove(self, stream_sid: str):
        if stream_sid in self._sessions:
            self._sessions.pop(stream_sid)
            logger.info(f"➖ Session removed: {stream_sid} (remaining: {len(self._sessions)})")
    
    def get(self, stream_sid: str):
        return self._sessions.get(stream_sid)
    
    def count(self) -> int:
        return len(self._sessions)