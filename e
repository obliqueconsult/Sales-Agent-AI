[1mdiff --git a/.env b/.env[m
[1mindex 45bea7f..056cc9c 100644[m
[1m--- a/.env[m
[1m+++ b/.env[m
[36m@@ -92,8 +92,8 @@[m [mWHISPER_COMPUTE_TYPE=float16[m
 # SERVER SETTINGS (Phase 5)[m
 # ============================================================================[m
 WEBSOCKET_MODE=flask[m
[31m-# NGROK_URL=https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev[m
[31m-NGROK_URL=https://sherlyn-subcubic-teri.ngrok-free.dev[m
[32m+[m[32mNGROK_URL=https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev[m
[32m+[m[32m# NGROK_URL=https://sherlyn-subcubic-teri.ngrok-free.dev[m
 [m
 # ============================================================================[m
 # ADDITIONAL SETTINGS[m
[1mdiff --git a/__init__.py b/__init__.py[m
[1mdeleted file mode 100644[m
[1mindex e69de29..0000000[m
[1mdiff --git a/app___.py b/app.py[m
[1msimilarity index 88%[m
[1mrename from app___.py[m
[1mrename to app.py[m
[1mindex 9960d8d..03f3abd 100644[m
[1m--- a/app___.py[m
[1m+++ b/app.py[m
[36m@@ -1,4 +1,4 @@[m
[31m-# app.py[m
[32m+[m[32m# app.py - CORRECTED VERSION WITH FULL LOGGING[m
 """[m
 FastAPI Twilio integration with proper turn-taking and dynamic outbound number[m
 """[m
[36m@@ -13,7 +13,11 @@[m [mfrom fastapi.middleware.cors import CORSMiddleware[m
 from fastapi.staticfiles import StaticFiles[m
 from twilio.rest import Client[m
 from dotenv import load_dotenv[m
[32m+[m
[32m+[m[32m# Load environment variables[m
 load_dotenv()[m
[32m+[m
[32m+[m[32m# Initialize database first[m
 from db import init_db, CallDB[m
 init_db()[m
 [m
[36m@@ -28,6 +32,10 @@[m [mfrom io import StringIO[m
 from fastapi import File, UploadFile[m
 from fastapi.responses import StreamingResponse[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# FastAPI Setup[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 app = FastAPI(title="Twilio Voice Bot")[m
 [m
 app.add_middleware([m
[36m@@ -46,6 +54,10 @@[m [mexcept Exception:[m
 SESSIONS = SessionManager()[m
 SCRIPT_MANAGER = ScriptManager()[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Root + Health[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 @app.get("/")[m
 def root():[m
     try:[m
[36m@@ -68,6 +80,10 @@[m [mdef root():[m
 def health():[m
     return {"ok": True, "sessions": SESSIONS.count()}[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Call Records[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 @app.get("/calls")[m
 def get_calls(limit: int = 20):[m
     return {"calls": CallDB.get_recent_calls(limit)}[m
[36m@@ -83,6 +99,10 @@[m [mdef get_call(call_sid: str):[m
 def get_stats():[m
     return CallDB.get_call_stats()[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Outbound Call Trigger (FULL LOGGING)[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 @app.post("/start-call")[m
 def start_call(script_id: str = "banking_agent"):[m
     """Start outbound call using customer_phone from JSON"""[m
[36m@@ -191,6 +211,10 @@[m [mdef start_call(script_id: str = "banking_agent"):[m
         traceback.print_exc()[m
         return JSONResponse({"success": False, "error": str(e)}, status_code=500)[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# WebSocket - Twilio Streaming[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 @app.websocket("/twilio-stream")[m
 async def twilio_stream(ws: WebSocket):[m
     await ws.accept()[m
[36m@@ -299,6 +323,10 @@[m [masync def twilio_stream(ws: WebSocket):[m
         except:[m
             pass[m
 [m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Update Banking Agent JSON[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 BANKING_AGENT_PATH = Path(__file__).parent / "scripts" / "banking_agent.json"[m
 [m
 @app.post("/update_banking_agent")[m
[36m@@ -324,6 +352,13 @@[m [masync def update_banking_agent(request: Request):[m
     except Exception as e:[m
         raise HTTPException(status_code=500, detail=str(e))[m
     [m
[32m+[m
[32m+[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Customer Management[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
[32m+[m[32m# In-memory storage (replace with database in production)[m
 CUSTOMERS_DB = [][m
 [m
 @app.post("/upload-customers")[m
[36m@@ -386,6 +421,13 @@[m [mFatima Khan,+923001234567,fatima@example.com,Retail Ltd,en"""[m
     )[m
 [m
 [m
[32m+[m
[32m+[m
[32m+[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m[32m# Entry Point[m
[32m+[m[32m# --------------------------------------------------------------------------[m
[32m+[m
 if __name__ == "__main__":[m
     import uvicorn[m
     uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)[m
[1mdiff --git a/app/__init__.py b/app/__init__.py[m
[1mdeleted file mode 100644[m
[1mindex e69de29..0000000[m
[1mdiff --git a/app/core/config.py b/app/core/config.py[m
[1mdeleted file mode 100644[m
[1mindex 09e3ba5..0000000[m
[1m--- a/app/core/config.py[m
[1m+++ /dev/null[m
[36m@@ -1,5 +0,0 @@[m
[31m-import os[m
[31m-from dotenv import load_dotenv[m
[31m-[m
[31m-def load_env():[m
[31m-    load_dotenv()[m
[1mdiff --git a/app/core/sessions.py b/app/core/sessions.py[m
[1mdeleted file mode 100644[m
[1mindex b375c07..0000000[m
[1m--- a/app/core/sessions.py[m
[1m+++ /dev/null[m
[36m@@ -1,519 +0,0 @@[m
[31m-# call_session.py - FIXED VERSION with proper buffer handling[m
[31m-"""[m
[31m-Twilio Call Session - I/O layer for Twilio[m
[31m-Fixed turn-taking with proper buffer management[m
[31m-"""[m
[31m-[m
[31m-import base64[m
[31m-import json[m
[31m-import wave[m
[31m-import numpy as np[m
[31m-import logging[m
[31m-import asyncio[m
[31m-from datetime import datetime[m
[31m-from fastapi import WebSocket[m
[31m-[m
[31m-from utils.audio import mulaw_to_pcm16[m
[31m-from services.call_processor import CallProcessor[m
[31m-[m
[31m-logger = logging.getLogger(__name__)[m
[31m-[m
[31m-class CallSession:[m
[31m-    """Twilio I/O Layer with proper turn-taking"""[m
[31m-    [m
[31m-    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, processor: CallProcessor):[m
[31m-        self.ws = ws[m
[31m-        self.stream_sid = stream_sid[m
[31m-        self.call_sid = call_sid[m
[31m-        self.processor = processor[m
[31m-        self.audio_format = processor.audio_format[m
[31m-        self.buffer = bytearray()[m
[31m-        [m
[31m-        # Audio settings[m
[31m-        self.min_rms_threshold = 1500[m
[31m-        self.buffer_size_seconds = 1.0[m
[31m-        [m
[31m-        # 🚨 CRITICAL: Turn-taking control[m
[31m-        self.bot_speaking = False[m
[31m-        self._speaking_lock = asyncio.Lock()[m
[31m-        self._bot_speaking_flag = False  # kept for fast checks / logging[m
[31m-        self.processing = False[m
[31m-        [m
[31m-        # Speech detection[m
[31m-        self.speech_detected = False[m
[31m-        self.silence_chunks = 0[m
[31m-        self.required_silence_chunks = 15[m
[31m-        self.max_silence_before_timeout = 150[m
[31m-        [m
[31m-        # Track consecutive timeouts[m
[31m-        self.consecutive_timeouts = 0[m
[31m-        self.max_consecutive_timeouts = 3[m
[31m-        [m
[31m-        # WebSocket health check[m
[31m-        self.ws_connected = True[m
[31m-        [m
[31m-        # Recording[m
[31m-        ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")[m
[31m-        self.customer_wav = wave.open(f"rec_{self.call_sid}_{ts}_customer.wav", "wb")[m
[31m-        self.customer_wav.setnchannels(1)[m
[31m-        self.customer_wav.setsampwidth(2)[m
[31m-        self.customer_wav.setframerate(8000)[m
[31m-        [m
[31m-        self.bot_wav = wave.open(f"rec_{self.call_sid}_{ts}_bot.wav", "wb")[m
[31m-        self.bot_wav.setnchannels(1)[m
[31m-        self.bot_wav.setsampwidth(2)[m
[31m-        self.bot_wav.setframerate(8000)[m
[31m-        [m
[31m-        logger.info(f"📞 CallSession initialized: {call_sid}")[m
[31m-[m
[31m-    def is_speaking(self):[m
[31m-        """Check if bot is currently speaking"""[m
[31m-        return self.bot_speaking[m
[31m-    [m
[31m-    async def handle_media(self, payload_b64: str):[m
[31m-        """Handle incoming audio from customer"""[m
[31m-        try:[m
[31m-            pcm16 = mulaw_to_pcm16(payload_b64)[m
[31m-[m
[31m-            # Always record customer audio[m
[31m-            self.customer_wav.writeframes(pcm16)[m
[31m-[m
[31m-            # 🔥 BLOCK: Only while bot is actively speaking[m
[31m-            if self.bot_speaking:[m
[31m-                return[m
[31m-            [m
[31m-            # ✅ LISTEN: Customer has the floor[m
[31m-            audio_array = np.frombuffer(pcm16, dtype=np.int16)[m
[31m-            rms = np.sqrt(np.mean(audio_array.astype(float)**2))[m
[31m-            is_speech = rms >= self.min_rms_threshold[m
[31m-            [m
[31m-            if is_speech:[m
[31m-                if not self.speech_detected:[m
[31m-                    print(f"[{self.call_sid}] 🎤 Speech started (RMS: {rms:.0f})")[m
[31m-                    self.consecutive_timeouts = 0[m
[31m-                self.speech_detected = True[m
[31m-                self.silence_chunks = 0[m
[31m-                self.buffer.extend(pcm16)[m
[31m-            else:[m
[31m-                if self.speech_detected:[m
[31m-                    self.silence_chunks += 1[m
[31m-                    self.buffer.extend(pcm16)[m
[31m-            [m
[31m-            buffer_threshold = int(8000 * 2 * self.buffer_size_seconds)[m
[31m-            [m
[31m-            if self.speech_detected and len(self.buffer) >= buffer_threshold:[m
[31m-                if self.silence_chunks >= self.required_silence_chunks:[m
[31m-                    print(f"[{self.call_sid}] 🎯 Customer finished speaking, processing...")[m
[31m-                    [m
[31m-                    # 🔑 KEY FIX: Copy buffer BEFORE clearing, then start task[m
[31m-                    if not self.processing:[m
[31m-                        self.processing = True[m
[31m-                        buffer_copy = bytes(self.buffer)  # Make copy NOW[m
[31m-                        self.buffer.clear()  # Clear original[m
[31m-                        self.speech_detected = False[m
[31m-                        self.silence_chunks = 0[m
[31m-                        self.consecutive_timeouts = 0[m
[31m-                        [m
[31m-                        # Now start async processing with the copy[m
[31m-                        asyncio.create_task(self._process_buffer(buffer_copy))[m
[31m-                    [m
[31m-                elif self.silence_chunks > self.max_silence_before_timeout:[m
[31m-                    self.consecutive_timeouts += 1[m
[31m-                    if self.consecutive_timeouts >= self.max_consecutive_timeouts:[m
[31m-                        print(f"[{self.call_sid}] ⏹ Resetting - too many timeouts")[m
[31m-                        self.buffer.clear()[m
[31m-                        self.speech_detected = False[m
[31m-                        self.silence_chunks = 0[m
[31m-                        self.consecutive_timeouts = 0[m
[31m-                    else:[m
[31m-                        print(f"[{self.call_sid}] ⏱ Processing after timeout #{self.consecutive_timeouts}")[m
[31m-                        [m
[31m-                        if not self.processing:[m
[31m-                            self.processing = True[m
[31m-                            buffer_copy = bytes(self.buffer)[m
[31m-                            self.buffer.clear()[m
[31m-                            self.speech_detected = False[m
[31m-                            self.silence_chunks = 0[m
[31m-                            [m
[31m-                            asyncio.create_task(self._process_buffer(buffer_copy))[m
[31m-                        [m
[31m-            elif len(self.buffer) >= buffer_threshold * 4:[m
[31m-                print(f"[{self.call_sid}] ⚠ Buffer full, forcing process")[m
[31m-                [m
[31m-                if not self.processing:[m
[31m-                    self.processing = True[m
[31m-                    buffer_copy = bytes(self.buffer)[m
[31m-                    self.buffer.clear()[m
[31m-                    self.speech_detected = False[m
[31m-                    self.silence_chunks = 0[m
[31m-                    [m
[31m-                    asyncio.create_task(self._process_buffer(buffer_copy))[m
[31m-        [m
[31m-        except Exception as e:[m
[31m-            logger.error(f"[{self.call_sid}] Error in handle_media: {e}")[m
[31m-            import traceback[m
[31m-            traceback.print_exc()[m
[31m-    [m
[31m-    def _is_hallucination(self, text: str) -> bool:[m
[31m-        """Check if text is hallucination"""[m
[31m-        if not text or not text.strip():[m
[31m-            return True[m
[31m-        [m
[31m-        import string[m
[31m-        text_clean = text.lower().strip().translate(str.maketrans('', '', string.punctuation))[m
[31m-        [m
[31m-        if len(text_clean) < 2:[m
[31m-            return True[m
[31m-        [m
[31m-        words = text_clean.split()[m
[31m-        [m
[31m-        # Check for repetitive words[m
[31m-        if len(words) >= 3:[m
[31m-            from collections import Counter[m
[31m-            word_counts = Counter(words)[m
[31m-            for word, count in word_counts.items():[m
[31m-                if count / len(words) > 0.4:[m
[31m-                    logger.warning(f"[{self.call_sid}] Filtered repetitive word '{word}': '{text}'")[m
[31m-                    return True[m
[31m-        [m
[31m-        # Common hallucinations[m
[31m-        exact_hallucinations = [[m
[31m-            "music", "song", "singing",[m
[31m-            "thank you for watching",[m
[31m-            "thanks for watching",[m
[31m-            "please subscribe",[m
[31m-            "you", "the", "a", "um", "uh", "hmm", "ah",[m
[31m-        ][m
[31m-        [m
[31m-        if text_clean in exact_hallucinations:[m
[31m-            logger.warning(f"[{self.call_sid}] Filtered known hallucination: '{text}'")[m
[31m-            return True[m
[31m-        [m
[31m-        # Valid short responses[m
[31m-        valid_short_words = {[m
[31m-            "yes", "no", "ok", "hey", "hi", "yo", "bye", "why", "sure", "fine"[m
[31m-        }[m
[31m-[m
[31m-        if len(words) == 1 and len(text_clean) < 4:[m
[31m-            if text_clean not in valid_short_words:[m
[31m-                logger.warning(f"[{self.call_sid}] Filtered suspicious short word: '{text}'")[m
[31m-                return True[m
[31m-        [m
[31m-        return False[m
[31m-[m
[31m-    async def _process_buffer(self, buffer_data: bytes):[m
[31m-        """Process audio buffer - receives buffer as parameter"""[m
[31m-        import time[m
[31m-        total_start = time.time()[m
[31m-    [m
[31m-        try:[m
[31m-            print(f"[{self.call_sid}] 🔍 Processing buffer: {len(buffer_data)} bytes")[m
[31m-            [m
[31m-            # Validate buffer[m
[31m-            if len(buffer_data) < 1000:[m
[31m-                print(f"[{self.call_sid}] 🚫 Buffer too small: {len(buffer_data)} bytes")[m
[31m-                return[m
[31m-        [m
[31m-            # Validation[m
[31m-            step_start = time.time()[m
[31m-            audio_array = np.frombuffer(buffer_data, dtype=np.int16)[m
[31m-            rms = np.sqrt(np.mean(audio_array.astype(float)**2))[m
[31m-        [m
[31m-            if rms < 1000:[m
[31m-                print(f"[{self.call_sid}] 🚫 Too quiet (RMS: {rms:.0f})")[m
[31m-                return[m
[31m-        [m
[31m-            max_amplitude = max(abs(audio_array.min()), abs(audio_array.max()))[m
[31m-        [m
[31m-            if max_amplitude < 3000:[m
[31m-                print(f"[{self.call_sid}] 🚫 No peaks (max: {max_amplitude})")[m
[31m-                return[m
[31m-        [m
[31m-            # Amplify if needed[m
[31m-            if max_amplitude < 12000:[m
[31m-                audio_array = np.clip(audio_array * (15000 / max_amplitude), -32767, 32767).astype(np.int16)[m
[31m-        [m
[31m-            processed_audio = audio_array.tobytes()[m
[31m-            validation_time = time.time() - step_start[m
[31m-            print(f"[{self.call_sid}] ⏱ Validation: {validation_time:.2f}s")[m
[31m-        [m
[31m-            # Whisper transcription[m
[31m-            step_start = time.time()[m
[31m-            print(f"[{self.call_sid}] 🎤 Calling Whisper...")[m
[31m-        [m
[31m-            english_text = await self.processor.translate_audio_to_english([m
[31m-                processed_audio, source_language="en"[m
[31m-            )[m
[31m-        [m
[31m-            whisper_time = time.time() - step_start[m
[31m-            print(f"[{self.call_sid}] ⏱ Whisper: {whisper_time:.2f}s")[m
[31m-            print(f"[{self.call_sid}] 📝 Result: '{english_text}'")[m
[31m-        [m
[31m-            # Validation[m
[31m-            if not english_text or not english_text.strip():[m
[31m-                print(f"[{self.call_sid}] 🚫 Empty transcription")[m
[31m-                return[m
[31m-        [m
[31m-            if self._is_hallucination(english_text):[m
[31m-                print(f"[{self.call_sid}] ❌ Hallucination detected")[m
[31m-                return[m
[31m-        [m
[31m-            print(f"[{self.call_sid}] ✅ Valid transcription")[m
[31m-            await self.processor.save_message("customer", english_text)[m
[31m-        [m
[31m-            # GPT response[m
[31m-            step_start = time.time()[m
[31m-            print(f"[{self.call_sid}] 🤖 Getting agent response...")[m
[31m-        [m
[31m-            response = await self.processor.get_agent_response(english_text)[m
[31m-        [m
[31m-            gpt_time = time.time() - step_start[m
[31m-            print(f"[{self.call_sid}] ⏱ GPT: {gpt_time:.2f}s")[m
[31m-        [m
[31m-            # Update history[m
[31m-            await self.processor.add_to_history("user", english_text)[m
[31m-            await self.processor.add_to_history("assistant", response)[m
[31m-            await self.processor.save_message("bot", response)[m
[31m-        [m
[31m-            # TTS generation[m
[31m-            step_start = time.time()[m
[31m-            print(f"[{self.call_sid}] 🔊 Generating TTS...")[m
[31m-        [m
[31m-            audio_bytes = await self.processor.synthesize_speech(response)[m
[31m-            self.bot_wav.writeframes(audio_bytes)[m
[31m-        [m
[31m-            tts_time = time.time() - step_start[m
[31m-            print(f"[{self.call_sid}] ⏱ TTS: {tts_time:.2f}s")[m
[31m-        [m
[31m-            # NOW set bot_speaking and send audio[m
[31m-            step_start = time.time()[m
[31m-            print(f"[{self.call_sid}] 📤 Sending audio...")[m
[31m-            print(f"[{self.call_sid}] 🤖 BOT NOW SPEAKING - blocking customer input")[m
[31m-            [m
[31m-            self.bot_speaking = True[m
[31m-            a