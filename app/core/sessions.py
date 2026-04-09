# call_session.py - FIXED VERSION with proper buffer handling
"""
Twilio Call Session - I/O layer for Twilio
Fixed turn-taking with proper buffer management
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
    """Twilio I/O Layer with proper turn-taking"""
    
    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, processor: CallProcessor):
        self.ws = ws
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.processor = processor
        self.audio_format = processor.audio_format
        self.buffer = bytearray()
        
        # Audio settings
        self.min_rms_threshold = 1500
        self.buffer_size_seconds = 1.0
        
        # 🚨 CRITICAL: Turn-taking control
        self.bot_speaking = False
        self._speaking_lock = asyncio.Lock()
        self._bot_speaking_flag = False  # kept for fast checks / logging
        self.processing = False
        
        # Speech detection
        self.speech_detected = False
        self.silence_chunks = 0
        self.required_silence_chunks = 15
        self.max_silence_before_timeout = 150
        
        # Track consecutive timeouts
        self.consecutive_timeouts = 0
        self.max_consecutive_timeouts = 3
        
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
        
        logger.info(f"[CALL] CallSession initialized: {call_sid}")

    def is_speaking(self):
        """Check if bot is currently speaking"""
        return self.bot_speaking
    
    async def handle_media(self, payload_b64: str):
        """Handle incoming audio from customer"""
        try:
            pcm16 = mulaw_to_pcm16(payload_b64)

            # Always record customer audio
            self.customer_wav.writeframes(pcm16)

            # [FIRE] BLOCK: Only while bot is actively speaking
            if self.bot_speaking:
                return
            
            # [OK] LISTEN: Customer has the floor
            audio_array = np.frombuffer(pcm16, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))
            is_speech = rms >= self.min_rms_threshold
            
            if is_speech:
                if not self.speech_detected:
                    print(f"[{self.call_sid}] [MIC] Speech started (RMS: {rms:.0f})")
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
                    print(f"[{self.call_sid}] [TARGET] Customer finished speaking, processing...")
                    
                    # 🔑 KEY FIX: Copy buffer BEFORE clearing, then start task
                    if not self.processing:
                        self.processing = True
                        buffer_copy = bytes(self.buffer)  # Make copy NOW
                        self.buffer.clear()  # Clear original
                        self.speech_detected = False
                        self.silence_chunks = 0
                        self.consecutive_timeouts = 0
                        
                        # Now start async processing with the copy
                        asyncio.create_task(self._process_buffer(buffer_copy))
                    
                elif self.silence_chunks > self.max_silence_before_timeout:
                    self.consecutive_timeouts += 1
                    if self.consecutive_timeouts >= self.max_consecutive_timeouts:
                        print(f"[{self.call_sid}] ⏹ Resetting - too many timeouts")
                        self.buffer.clear()
                        self.speech_detected = False
                        self.silence_chunks = 0
                        self.consecutive_timeouts = 0
                    else:
                        print(f"[{self.call_sid}] ⏱ Processing after timeout #{self.consecutive_timeouts}")
                        
                        if not self.processing:
                            self.processing = True
                            buffer_copy = bytes(self.buffer)
                            self.buffer.clear()
                            self.speech_detected = False
                            self.silence_chunks = 0
                            
                            asyncio.create_task(self._process_buffer(buffer_copy))
                        
            elif len(self.buffer) >= buffer_threshold * 4:
                print(f"[{self.call_sid}] [WARN] Buffer full, forcing process")
                
                if not self.processing:
                    self.processing = True
                    buffer_copy = bytes(self.buffer)
                    self.buffer.clear()
                    self.speech_detected = False
                    self.silence_chunks = 0
                    
                    asyncio.create_task(self._process_buffer(buffer_copy))
        
        except Exception as e:
            logger.error(f"[{self.call_sid}] Error in handle_media: {e}")
            import traceback
            traceback.print_exc()
    
    def _is_hallucination(self, text: str) -> bool:
        """Check if text is hallucination"""
        if not text or not text.strip():
            return True
        
        import string
        text_clean = text.lower().strip().translate(str.maketrans('', '', string.punctuation))
        
        if len(text_clean) < 2:
            return True
        
        words = text_clean.split()
        
        # Check for repetitive words
        if len(words) >= 3:
            from collections import Counter
            word_counts = Counter(words)
            for word, count in word_counts.items():
                if count / len(words) > 0.4:
                    logger.warning(f"[{self.call_sid}] Filtered repetitive word '{word}': '{text}'")
                    return True
        
        # Common hallucinations
        exact_hallucinations = [
            "music", "song", "singing",
            "thank you for watching",
            "thanks for watching",
            "please subscribe",
            "you", "the", "a", "um", "uh", "hmm", "ah",
        ]
        
        if text_clean in exact_hallucinations:
            logger.warning(f"[{self.call_sid}] Filtered known hallucination: '{text}'")
            return True
        
        # Valid short responses
        valid_short_words = {
            "yes", "no", "ok", "hey", "hi", "yo", "bye", "why", "sure", "fine"
        }

        if len(words) == 1 and len(text_clean) < 4:
            if text_clean not in valid_short_words:
                logger.warning(f"[{self.call_sid}] Filtered suspicious short word: '{text}'")
                return True
        
        return False

    async def _process_buffer(self, buffer_data: bytes):
        """Process audio buffer - receives buffer as parameter"""
        import time
        total_start = time.time()
    
        try:
            print(f"[{self.call_sid}] [CHECK] Processing buffer: {len(buffer_data)} bytes")
            
            # Validate buffer
            if len(buffer_data) < 1000:
                print(f"[{self.call_sid}] [SKIP] Buffer too small: {len(buffer_data)} bytes")
                return
        
            # Validation
            step_start = time.time()
            audio_array = np.frombuffer(buffer_data, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_array.astype(float)**2))
        
            if rms < 1000:
                print(f"[{self.call_sid}] [SKIP] Too quiet (RMS: {rms:.0f})")
                return
        
            max_amplitude = max(abs(audio_array.min()), abs(audio_array.max()))
        
            if max_amplitude < 3000:
                print(f"[{self.call_sid}] [SKIP] No peaks (max: {max_amplitude})")
                return
        
            # Amplify if needed
            if max_amplitude < 12000:
                audio_array = np.clip(audio_array * (15000 / max_amplitude), -32767, 32767).astype(np.int16)
        
            processed_audio = audio_array.tobytes()
            validation_time = time.time() - step_start
            print(f"[{self.call_sid}] ⏱ Validation: {validation_time:.2f}s")
        
            # Whisper transcription
            step_start = time.time()
            print(f"[{self.call_sid}] [MIC] Calling Whisper...")
        
            english_text = await self.processor.translate_audio_to_english(
                processed_audio, source_language="en"
            )
        
            whisper_time = time.time() - step_start
            print(f"[{self.call_sid}] ⏱ Whisper: {whisper_time:.2f}s")
            print(f"[{self.call_sid}] [TEXT] Result: '{english_text}'")
        
            # Validation
            if not english_text or not english_text.strip():
                print(f"[{self.call_sid}] [SKIP] Empty transcription")
                return
        
            if self._is_hallucination(english_text):
                print(f"[{self.call_sid}] [ERROR] Hallucination detected")
                return
        
            print(f"[{self.call_sid}] [OK] Valid transcription")
            await self.processor.save_message("customer", english_text)
        
            # GPT response
            step_start = time.time()
            print(f"[{self.call_sid}] [BOT] Getting agent response...")
        
            response = await self.processor.get_agent_response(english_text)
        
            gpt_time = time.time() - step_start
            print(f"[{self.call_sid}] ⏱ GPT: {gpt_time:.2f}s")
        
            # Update history
            await self.processor.add_to_history("user", english_text)
            await self.processor.add_to_history("assistant", response)
            await self.processor.save_message("bot", response)
        
            # TTS generation
            step_start = time.time()
            print(f"[{self.call_sid}] [AUDIO] Generating TTS...")
        
            audio_bytes = await self.processor.synthesize_speech(response)
            self.bot_wav.writeframes(audio_bytes)
        
            tts_time = time.time() - step_start
            print(f"[{self.call_sid}] ⏱ TTS: {tts_time:.2f}s")
        
            # NOW set bot_speaking and send audio
            step_start = time.time()
            print(f"[{self.call_sid}] 📤 Sending audio...")
            print(f"[{self.call_sid}] [BOT] BOT NOW SPEAKING - blocking customer input")
            
            self.bot_speaking = True
            await self._send_audio_chunks(audio_bytes)
            
            # Calculate how long the audio will play
            estimated_duration = len(audio_bytes) / 16000  # 16000 bytes per second (8000 Hz * 2 bytes)
            print(f"[{self.call_sid}] ⏳ Audio duration: {estimated_duration:.1f}s")
            
            # Wait for audio to finish playing
            await asyncio.sleep(estimated_duration + 0.5)  # Extra 0.5s buffer
            
            self.bot_speaking = False
            print(f"[{self.call_sid}] [MIC] BOT FINISHED - listening to customer")
        
            send_time = time.time() - step_start
            total_time = time.time() - total_start
        
            print(f"[{self.call_sid}] ⏱ Send: {send_time:.2f}s")
            print(f"[{self.call_sid}] ⏱ TOTAL: {total_time:.2f}s")
            print(f"[{self.call_sid}] [OK] Complete")
            
            # Check if we should hangup AFTER audio finishes
            if hasattr(self.processor.agent, 'current_stage'):
                from services.conversation_agent import ConversationStage
                if self.processor.agent.current_stage == ConversationStage.CLOSING:
                    print(f"[{self.call_sid}] 🏁 CLOSING stage detected - hanging up now")
                    await asyncio.sleep(1)  # Extra 1 second for clean finish
                    await self.hangup_call()
                    return
                
            self.bot_speaking = False
            
            print(f"[{self.call_sid}] [MIC] BOT FINISHED - listening to customer")
        
            send_time = time.time() - step_start
            total_time = time.time() - total_start
        
            print(f"[{self.call_sid}] ⏱ Send: {send_time:.2f}s")
            print(f"[{self.call_sid}] ⏱ TOTAL: {total_time:.2f}s")
            print(f"[{self.call_sid}] [OK] Complete")
    
        except Exception as e:
            logger.error(f"[{self.call_sid}] Processing error: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            # Always release both flags
            self.bot_speaking = False
            self.processing = False
            print(f"[{self.call_sid}] [UNLOCK] Turn released, ready for customer")
    
    async def _send_audio_chunks(self, audio_bytes: bytes):
        """Send audio to Twilio"""
        import audioop
        
        try:
            if not self.ws_connected:
                print(f"[{self.call_sid}] [WARN] WebSocket not connected")
                return
            
            print(f"[{self.call_sid}] 🎵 Sending {len(audio_bytes)} bytes")
            
            if self.audio_format == "ulaw":
                mulaw_audio = audio_bytes
            else:
                mulaw_audio = audioop.lin2ulaw(audio_bytes, 2)
            
            chunk_count = 0
            failed_chunks = 0
            
            CHUNK_SIZE = 1280  # 160 bytes * 8 = 1280 bytes (160ms)
            for i in range(0, len(mulaw_audio), CHUNK_SIZE):
                if not self.ws_connected:
                    print(f"[{self.call_sid}] [WARN] WebSocket disconnected at chunk {chunk_count}")
                    break
                
                chunk = mulaw_audio[i:i + CHUNK_SIZE]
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
                    
                except Exception as send_error:
                    failed_chunks += 1
                    if failed_chunks == 1:
                        print(f"[{self.call_sid}] [WARN] Send error: {send_error}")
                    
                    if failed_chunks > 10:
                        print(f"[{self.call_sid}] [ERROR] Too many failures")
                        self.ws_connected = False
                        break
            
            if chunk_count > 0:
                print(f"[{self.call_sid}] [OK] Sent {chunk_count} chunks ({failed_chunks} failed)")
            
        except Exception as e:
            logger.error(f"[{self.call_sid}] Send error: {e}")
            self.ws_connected = False
    
    async def send_opening(self, text: str):
        """Send opening message"""
        try:
            print(f"[{self.call_sid}] [AUDIO] Sending opening...")
            
            self.processing = True
            self.bot_speaking = True
            
            try:
                audio_bytes = await self.processor.synthesize_speech(text)
                self.bot_wav.writeframes(audio_bytes)
                
                await self._send_audio_chunks(audio_bytes)
                
                await self.processor.save_message("bot", text)
                await self.processor.add_to_history("assistant", text)
                
                print(f"[{self.call_sid}] [OK] Opening message sent")
            
            finally:
                self.bot_speaking = False
                self.processing = False
                print(f"[{self.call_sid}] [MIC] Ready for customer input")
                    
        except Exception as e:
            self.bot_speaking = False
            self.processing = False
            logger.error(f"[{self.call_sid}] Opening error: {e}")
            import traceback
            traceback.print_exc()

    async def hangup_call(self):
        """Send hangup signal to Twilio and terminate the call"""
        try:
            print(f"[{self.call_sid}] [CALL] Hanging up call...")
            
            # Method 1: Use Twilio REST API to end the call
            try:
                from twilio.rest import Client
                import os
                
                account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
                auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
                
                if account_sid and auth_token:
                    client = Client(account_sid, auth_token)
                    call = client.calls(self.call_sid).update(status="completed")
                    print(f"[{self.call_sid}] [OK] Call terminated via Twilio API")
                else:
                    print(f"[{self.call_sid}] [WARN] Missing Twilio credentials")
            
            except Exception as api_error:
                print(f"[{self.call_sid}] [WARN] Twilio API error: {api_error}")
            
            # Method 2: Close the WebSocket (backup)
            try:
                await self.ws.close()
                print(f"[{self.call_sid}] [OK] WebSocket closed")
            except Exception as ws_error:
                print(f"[{self.call_sid}] [WARN] WebSocket close error: {ws_error}")
            
        except Exception as e:
            logger.error(f"[{self.call_sid}] Hangup error: {e}")
    
    async def close(self):
        """Clean up resources"""
        try:
            self.ws_connected = False
            self.bot_speaking = False
            self.processing = False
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




# class SessionManager:
#     def __init__(self):
#         self.sessions = {}

#     def add(self, session):
#         self.sessions[session.stream_sid] = session

#     def remove(self, sid):
#         self.sessions.pop(sid, None)

#     def count(self):
#         return len(self.sessions)
