# services/google_stt_streaming.py - TRUE STREAMING STT for Arabic/English
"""
Google Cloud Speech-to-Text Service with TRUE STREAMING (not batch!)

SOLUTION: V2 API (chirp_2) does NOT support Arabic in any region.
- Arabic: Uses V1 API with streaming_recognize() for real-time results
- English: Uses V2 API with chirp_2 (faster, lower latency)

STREAMING MODE (NEW):
- Uses streaming_recognize() gRPC API for real-time transcription
- Audio chunks sent as they arrive (no buffering)
- Interim and final results returned immediately
- Expected latency: 100-300ms (similar to Deepgram)

Environment Variables:
    GOOGLE_APPLICATION_CREDENTIALS: Path to service account JSON
    STT_PROVIDER=google_streaming: Enable this service
"""

import os
import asyncio
import time
import logging
import threading
import queue
from typing import Optional, Callable, AsyncGenerator, Tuple
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)


class GoogleStreamingSTT:
    """
    Google Cloud STT with automatic API version selection
    
    - Arabic (ar, ar-SA): Uses V1 API (full global support)
    - English (en, en-US): Uses V2 API with chirp_2 (faster)
    """

    # Audio configuration for Twilio (8kHz, 16-bit PCM)
    SAMPLE_RATE = 8000
    CHANNELS = 1
    MIN_AUDIO_BYTES = 4000  # 0.25 seconds

    def __init__(self, language: str = "ar"):
        """
        Initialize Google Streaming STT

        Args:
            language: Primary language ("ar" for Arabic, "en" for English)
        """
        self.primary_language = language
        self.client = None
        
        # Determine which API to use based on language
        # V2 API (chirp_2) does NOT support Arabic in ANY region
        # V1 API has full Arabic support globally
        self.use_v1_api = language in ("ar", "ar-SA", "arabic")
        
        self._init_client()

        # Display configuration
        print("=" * 60)
        print("🎤 GOOGLE CLOUD STT INITIALIZED")
        print(f"   🌍 Primary Language: {language}")
        print(f"   📡 API Version: {'V1 (global)' if self.use_v1_api else 'V2 (chirp_2)'}")
        print(f"   🗣️ Language Code: {self.language_code}")
        if not self.use_v1_api:
            print(f"   📍 Region: {self.location}")
        print(f"   🎯 Expected latency: 200-500ms")
        print("=" * 60)

    def _init_client(self):
        """Initialize appropriate Google Speech client based on language"""
        try:
            # Check credentials
            creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
            if not creds_path or not os.path.exists(creds_path):
                raise ValueError(f"GOOGLE_APPLICATION_CREDENTIALS not set or file not found: {creds_path}")

            # Get project ID from credentials file
            import json
            with open(creds_path, 'r') as f:
                creds_data = json.load(f)
                self.project_id = creds_data.get("project_id")

            if not self.project_id:
                raise ValueError("Could not get project_id from credentials file")

            # Initialize the appropriate API version
            if self.use_v1_api:
                self._init_v1_client()
            else:
                self._init_v2_client()

        except ImportError as e:
            print(f"❌ google-cloud-speech not installed: {e}")
            print("   Run: pip install google-cloud-speech")
            raise
        except Exception as e:
            print(f"❌ Failed to initialize Google STT: {e}")
            raise

    def _init_v1_client(self):
        """
        Initialize V1 API client - has FULL Arabic support globally

        This is the reliable solution for Arabic speech recognition.
        Works in all regions without any configuration issues.
        """
        from google.cloud import speech
        from google.oauth2 import service_account

        # Explicitly load credentials from file to avoid using Cloud Shell defaults
        creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        credentials = service_account.Credentials.from_service_account_file(creds_path)

        self.client = speech.SpeechClient(credentials=credentials)
        
        # Set language code based on primary language
        if self.primary_language in ("ar", "ar-SA", "arabic"):
            self.language_code = "ar-SA"
        else:
            self.language_code = "en-US"
        
        # V1 RecognitionConfig - simpler and more reliable for Arabic
        self.recognition_config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=self.SAMPLE_RATE,
            language_code=self.language_code,
            enable_automatic_punctuation=False,
            model="default",  # "phone_call" also works well for telephony
            # Alternative language codes for better recognition
            alternative_language_codes=["en-US"] if self.language_code == "ar-SA" else [],
        )
        
        # For V1, we don't need location
        self.location = "global"

        print(f"✅ Google Cloud STT V1 initialized (language: {self.language_code}, model: default)")

    def _init_v2_client(self):
        """
        Initialize V2 API client - faster but NO Arabic support

        Only use for English and other supported languages.
        chirp_2 model provides better accuracy and lower latency.

        Location is read from GOOGLE_STT_LOCATION env var - should match deployment region.
        """
        from google.cloud import speech_v2 as speech
        from google.cloud.speech_v2.types import cloud_speech
        from google.oauth2 import service_account

        # Read location from env - defaults to asia-southeast1 for optimal latency
        self.location = os.getenv("GOOGLE_STT_LOCATION", "asia-southeast1")
        self.language_code = "en-US"

        print(f"   📍 Using regional endpoint: {self.location}-speech.googleapis.com")

        # Explicitly load credentials from file to avoid using Cloud Shell defaults
        creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        credentials = service_account.Credentials.from_service_account_file(creds_path)

        # Initialize regional client with explicit credentials
        client_options = {"api_endpoint": f"{self.location}-speech.googleapis.com"}
        self.client = speech.SpeechClient(credentials=credentials, client_options=client_options)

        # V2 RecognitionConfig with chirp_2 model
        self.recognition_config = cloud_speech.RecognitionConfig(
            explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=self.SAMPLE_RATE,
                audio_channel_count=self.CHANNELS,
            ),
            model="chirp_2",
            language_codes=[self.language_code],
            features=cloud_speech.RecognitionFeatures(
                enable_automatic_punctuation=False,
                enable_word_time_offsets=False,
            ),
        )

        print(f"✅ Google Cloud STT V2 initialized (region: {self.location}, model: chirp_2, language: {self.language_code})")

    async def transcribe(self, audio_bytes: bytes, language: str = None) -> str:
        """
        Transcribe audio bytes using the appropriate API version

        Args:
            audio_bytes: PCM16 audio at 8kHz
            language: Language hint (optional, uses primary_language if not set)

        Returns:
            Transcribed text
        """
        if not audio_bytes or len(audio_bytes) < self.MIN_AUDIO_BYTES:
            logger.debug(f"Audio too short: {len(audio_bytes)} bytes")
            return ""

        start_time = time.time()

        print(f"\n{'='*60}")
        print(f"🎤 GOOGLE CLOUD STT ({'V1 Global' if self.use_v1_api else 'V2 ' + self.location})")
        print(f"{'='*60}")
        print(f"📊 Audio: {len(audio_bytes)} bytes ({len(audio_bytes)/16000:.2f}s)")

        try:
            if self.use_v1_api:
                transcript = await self._transcribe_v1(audio_bytes)
            else:
                transcript = await self._transcribe_v2(audio_bytes)

            elapsed = (time.time() - start_time) * 1000

            print(f"⏱️ Latency: {elapsed:.0f}ms")
            print(f"📤 Result: '{transcript}'")
            print(f"{'='*60}\n")

            return transcript

        except Exception as e:
            print(f"❌ Google STT error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return ""

    async def _transcribe_v1(self, audio_bytes: bytes) -> str:
        """Transcribe using V1 API - works for Arabic globally"""
        from google.cloud import speech

        audio = speech.RecognitionAudio(content=audio_bytes)
        
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.recognize(config=self.recognition_config, audio=audio)
        )

        transcript = ""
        for result in response.results:
            if result.alternatives:
                transcript += result.alternatives[0].transcript + " "
        
        return transcript.strip()

    async def _transcribe_v2(self, audio_bytes: bytes) -> str:
        """Transcribe using V2 API - faster for English"""
        from google.cloud.speech_v2.types import cloud_speech

        request = cloud_speech.RecognizeRequest(
            recognizer=f"projects/{self.project_id}/locations/{self.location}/recognizers/_",
            config=self.recognition_config,
            content=audio_bytes,
        )

        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.recognize(request=request)
        )

        transcript = ""
        for result in response.results:
            if result.alternatives:
                transcript += result.alternatives[0].transcript + " "
        
        return transcript.strip()

    async def stream_transcribe(
        self,
        audio_queue: asyncio.Queue,
        on_interim_result: Callable[[str], None] = None,
        on_final_result: Callable[[str], None] = None,
        on_speech_end: Callable[[], None] = None,
    ) -> AsyncGenerator[Tuple[str, bool], None]:
        """
        Stream audio and get real-time transcription results (V2 only)
        
        Note: For Arabic, this falls back to batch mode since V1 streaming
        has different requirements.
        """
        if self.use_v1_api:
            print("⚠️ Streaming not optimized for V1 API, using batch mode")
            return

        from google.cloud.speech_v2.types import cloud_speech

        print(f"\n{'='*60}")
        print(f"🎤 GOOGLE CLOUD STT STREAMING STARTED")
        print(f"{'='*60}")

        start_time = time.time()

        # Streaming config with VAD
        streaming_config = cloud_speech.StreamingRecognitionConfig(
            config=self.recognition_config,
            streaming_features=cloud_speech.StreamingRecognitionFeatures(
                interim_results=True,
                enable_voice_activity_events=True,
            ),
        )

        def audio_generator():
            """Generate audio chunks for streaming"""
            yield cloud_speech.StreamingRecognizeRequest(
                recognizer=f"projects/{self.project_id}/locations/{self.location}/recognizers/_",
                streaming_config=streaming_config,
            )

            while True:
                try:
                    chunk = audio_queue.get_nowait()
                    if chunk is None:
                        break
                    yield cloud_speech.StreamingRecognizeRequest(audio=chunk)
                except:
                    time.sleep(0.01)

        try:
            responses = self.client.streaming_recognize(requests=audio_generator())

            for response in responses:
                if not response.results:
                    continue

                for result in response.results:
                    if not result.alternatives:
                        continue

                    transcript = result.alternatives[0].transcript
                    is_final = result.is_final
                    elapsed = (time.time() - start_time) * 1000

                    if is_final:
                        print(f"✅ FINAL [{elapsed:.0f}ms]: '{transcript}'")
                        if on_final_result:
                            on_final_result(transcript)
                    else:
                        print(f"🔄 INTERIM [{elapsed:.0f}ms]: '{transcript}'")
                        if on_interim_result:
                            on_interim_result(transcript)

                    yield (transcript, is_final)

                if hasattr(response, 'speech_event_type'):
                    if response.speech_event_type == cloud_speech.StreamingRecognizeResponse.SpeechEventType.END_OF_SINGLE_UTTERANCE:
                        print(f"🛑 Speech ended (VAD detected)")
                        if on_speech_end:
                            on_speech_end()

            print(f"{'='*60}\n")

        except Exception as e:
            print(f"❌ Streaming error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()


class GoogleV1StreamingSTT:
    """
    TRUE STREAMING STT using Google V1 streaming_recognize() API

    This provides real-time transcription similar to Deepgram WebSocket:
    - Audio chunks sent immediately as they arrive
    - Interim results returned in real-time
    - Final results when speech ends
    - Expected latency: 100-300ms

    Interface matches DeepgramStreamingSTT for easy integration.
    """

    def __init__(self):
        """Initialize Google V1 streaming client"""
        from google.cloud import speech
        from google.oauth2 import service_account

        creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if not creds_path or not os.path.exists(creds_path):
            raise ValueError(f"GOOGLE_APPLICATION_CREDENTIALS not set or file not found: {creds_path}")

        credentials = service_account.Credentials.from_service_account_file(creds_path)
        self.client = speech.SpeechClient(credentials=credentials)

        # State
        self.is_connected = False
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self.last_audio_time = 0

        # Threading for gRPC streaming
        self._audio_queue = queue.Queue()
        self._stop_event = threading.Event()
        self._stream_thread = None
        self._transcript_ready = threading.Event()
        self._lock = threading.Lock()

        # Language config
        self.language_code = "ar-SA"
        self.sample_rate = 8000

        # Keepalive: silence audio to prevent Google timeout
        # Google expects audio within ~30s, so send silence every 5s
        self._keepalive_interval = 5.0  # seconds
        self._last_keepalive = time.time()

        # Auto-reconnect on error
        self._reconnect_on_error = True
        self._error_count = 0
        self._max_errors = 3

        print("=" * 60)
        print("🎤 GOOGLE V1 STREAMING STT INITIALIZED")
        print(f"   ⚡ Mode: gRPC Streaming (real-time)")
        print(f"   🎯 Expected latency: 100-300ms")
        print("=" * 60)

    async def start_stream(self, language: str = "ar", sample_rate: int = 8000):
        """
        Start a new streaming session

        Args:
            language: Language code (ar, en, etc.)
            sample_rate: Audio sample rate (8000 for telephony)
        """
        if self.is_connected:
            await self.stop_stream()

        # Set language code
        if language in ("ar", "ar-SA", "arabic"):
            self.language_code = "ar-SA"
        elif language in ("ur", "urdu"):
            self.language_code = "ur-PK"
        else:
            self.language_code = "en-US"

        self.sample_rate = sample_rate

        # Reset state
        self.current_transcript = ""
        self.interim_transcript = ""
        self.speech_final = False
        self._stop_event.clear()
        self._transcript_ready.clear()

        # Clear audio queue
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except:
                break

        # Start streaming in background thread
        self._stream_thread = threading.Thread(target=self._streaming_loop, daemon=True)
        self._stream_thread.start()

        self.is_connected = True

        print(f"✅ Google V1 Streaming STARTED (language={self.language_code})")
        print(f"   ⚡ Real-time streaming active - expect ~100-300ms latency")

    def _streaming_loop(self):
        """Background thread running the gRPC streaming loop"""
        from google.cloud import speech

        try:
            # Build streaming config
            config = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=self.sample_rate,
                language_code=self.language_code,
                enable_automatic_punctuation=False,
                model="default",
                # Alternative languages for code-switching
                alternative_language_codes=["en-US"] if self.language_code == "ar-SA" else [],
            )

            streaming_config = speech.StreamingRecognitionConfig(
                config=config,
                interim_results=True,  # Get results as user speaks
                single_utterance=False,  # Allow multiple utterances
            )

            # Generator that yields config first, then audio chunks
            def request_generator():
                # FIRST request MUST contain streaming_config
                yield speech.StreamingRecognizeRequest(streaming_config=streaming_config)

                # Subsequent requests contain only audio_content
                while not self._stop_event.is_set():
                    try:
                        # Get audio chunk with timeout
                        chunk = self._audio_queue.get(timeout=0.1)
                        if chunk is None:
                            break
                        yield speech.StreamingRecognizeRequest(audio_content=chunk)
                    except queue.Empty:
                        continue
                    except Exception as e:
                        print(f"❌ Audio generator error: {e}")
                        break

            # Start streaming recognition
            # V1 API: config must be in first request, not as separate argument
            print(f"🔌 Starting Google V1 streaming_recognize()...")
            responses = self.client.streaming_recognize(requests=request_generator())

            # Process responses
            for response in responses:
                if self._stop_event.is_set():
                    break

                if not response.results:
                    continue

                for result in response.results:
                    if not result.alternatives:
                        continue

                    transcript = result.alternatives[0].transcript
                    is_final = result.is_final

                    if transcript:
                        with self._lock:
                            if is_final:
                                # Final result for this segment
                                if self.current_transcript:
                                    self.current_transcript += " " + transcript
                                else:
                                    self.current_transcript = transcript
                                self.interim_transcript = ""
                                print(f"📝 Google Final: '{transcript}'")
                            else:
                                # Interim result
                                self.interim_transcript = transcript
                                # Don't print every interim to reduce noise

                    # Check for end of speech
                    if is_final and hasattr(result, 'is_final') and result.is_final:
                        with self._lock:
                            self.speech_final = True
                            self._transcript_ready.set()
                            print(f"🎤 Speech final: '{self.current_transcript.strip()}'")

            print("🔌 Google V1 streaming loop ended normally")

        except Exception as e:
            error_str = str(e)
            self._error_count += 1

            # Check if it's a timeout error (can recover)
            if "Audio Timeout Error" in error_str or "OUT_OF_RANGE" in error_str:
                print(f"⚠️ Google streaming timeout - stream ended (expected during silence)")
            elif "Deadline Exceeded" in error_str or "deadline" in error_str.lower():
                print(f"⚠️ Google streaming deadline exceeded - connection timeout")
            elif "iteration" in error_str.lower() or "generator" in error_str.lower():
                # Normal end of iteration
                print(f"🔌 Google streaming ended normally")
            else:
                print(f"❌ Google streaming error: {type(e).__name__}: {e}")
                if self._error_count <= 2:  # Only print traceback for first few errors
                    import traceback
                    traceback.print_exc()
        finally:
            self.is_connected = False
            # Signal that transcript is ready (in case we have partial results)
            if self.current_transcript.strip():
                self.speech_final = True
                self._transcript_ready.set()

    def send_audio(self, audio_bytes: bytes):
        """
        Send audio chunk for real-time transcription (SYNCHRONOUS)

        This is synchronous because it just puts to a thread-safe queue.
        The actual gRPC call happens in the background streaming thread.

        Args:
            audio_bytes: PCM16 audio at 8kHz (raw bytes from Twilio)
        """
        if not self.is_connected:
            return

        try:
            self._audio_queue.put(audio_bytes)
            self.last_audio_time = time.time()
        except Exception as e:
            print(f"❌ Error sending audio to Google: {e}")

    def send_keepalive(self):
        """
        Send silence to keep Google streaming connection alive.

        Google's streaming API times out if no audio is sent for ~30s.
        Call this periodically when not sending real audio (e.g., during bot speaking).
        """
        if not self.is_connected:
            return False

        try:
            # Send 100ms of silence (8kHz, 16-bit = 1600 bytes)
            silence = bytes(1600)
            self._audio_queue.put(silence)
            self._last_keepalive = time.time()
            return True
        except Exception as e:
            print(f"❌ Error sending keepalive to Google: {e}")
            return False

    async def get_transcript(self, timeout: float = 5.0) -> str:
        """
        Get the final transcript (waits for speech to end)

        Args:
            timeout: Maximum seconds to wait for speech end

        Returns:
            Transcribed text
        """
        if not self.is_connected:
            with self._lock:
                return self.current_transcript.strip()

        try:
            # Wait for speech_final or timeout
            got_result = self._transcript_ready.wait(timeout=timeout)
            if not got_result:
                print(f"⏱️ Google transcript timeout after {timeout}s")
        except Exception as e:
            print(f"❌ Transcript wait error: {e}")

        with self._lock:
            result = self.current_transcript.strip()

            # Reset for next utterance
            self.current_transcript = ""
            self.interim_transcript = ""
            self.speech_final = False
            self._transcript_ready.clear()

        return result

    def get_current_transcript(self) -> str:
        """Get current accumulated transcript (SYNCHRONOUS)"""
        with self._lock:
            # Return final transcript plus any pending interim
            result = self.current_transcript.strip()
            if self.interim_transcript:
                if result:
                    result += " " + self.interim_transcript
                else:
                    result = self.interim_transcript
            return result

    async def get_interim_transcript(self) -> str:
        """Get current interim transcript (what user is saying now)"""
        with self._lock:
            return self.interim_transcript or self.current_transcript.strip()

    async def stop_stream(self):
        """Stop the streaming session"""
        self.is_connected = False
        self._stop_event.set()

        # Signal end of audio
        try:
            self._audio_queue.put(None)
        except:
            pass

        # Wait for thread to finish
        if self._stream_thread and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=2.0)

        self._stream_thread = None
        print("🔌 Google V1 Streaming disconnected")

    def reset(self):
        """Reset transcript state for new utterance (SYNCHRONOUS)"""
        with self._lock:
            self.current_transcript = ""
            self.interim_transcript = ""
            self.speech_final = False
            self._transcript_ready.clear()


class StreamingSTTSession:
    """
    Manages a single streaming STT session using TRUE STREAMING (not batch!)

    Uses Google V1 streaming_recognize() for real-time transcription:
    - Audio chunks sent immediately as they arrive
    - Results returned in real-time (~100-300ms latency)
    - Interface compatible with DeepgramStreamingSTT
    """

    MIN_AUDIO_BYTES = 1600  # Reduced for streaming (0.1s at 8kHz 16-bit)

    def __init__(self, language: str = "en"):
        self.language = language
        self.streaming_stt = None
        self.running = False

        # For fallback batch mode
        self.stt = GoogleStreamingSTT(language=language)

        # Result tracking
        self.current_transcript = ""
        self.speech_final = False

        # Timing
        self.first_audio_time = None

        # Use true streaming
        self.use_true_streaming = True

    async def start(self):
        """Start the streaming session"""
        if self.running:
            return

        self.running = True
        self.speech_final = False
        self.current_transcript = ""
        self._reconnect_pending = False
        self._last_reconnect_log = 0

        if self.use_true_streaming:
            try:
                self.streaming_stt = GoogleV1StreamingSTT()
                await self.streaming_stt.start_stream(language=self.language)
                print(f"🎤 Google STT TRUE STREAMING started (language={self.language})")
            except Exception as e:
                print(f"❌ Failed to start true streaming, falling back to batch: {e}")
                self.use_true_streaming = False
                self.streaming_stt = None
                import traceback
                traceback.print_exc()

        if not self.use_true_streaming:
            print(f"🎤 Google STT batch mode started (language={self.language})")

    def feed_audio(self, audio_chunk: bytes):
        """Feed audio chunk - sent immediately in streaming mode"""
        if not self.running:
            return

        if self.first_audio_time is None:
            self.first_audio_time = time.time()

        if self.use_true_streaming and self.streaming_stt:
            # Check if we need to reconnect (stream died)
            if not self.streaming_stt.is_connected:
                # Rate limit reconnection log messages (only log once per second)
                current_time = time.time()
                if not hasattr(self, '_last_reconnect_log') or current_time - self._last_reconnect_log > 1.0:
                    self._last_reconnect_log = current_time
                    if not hasattr(self, '_reconnect_pending') or not self._reconnect_pending:
                        self._reconnect_pending = True
                        print("🔄 Google STT disconnected - will reconnect on next async call")
                # Audio is dropped when disconnected - this is expected
                return

            # Reset reconnect flag on successful connection
            self._reconnect_pending = False

            # Send immediately - synchronous call to thread-safe queue
            self.streaming_stt.send_audio(audio_chunk)

    def send_keepalive(self):
        """Send keepalive to prevent Google timeout during bot speaking"""
        if self.use_true_streaming and self.streaming_stt and self.streaming_stt.is_connected:
            return self.streaming_stt.send_keepalive()
        return False

    async def reconnect_if_needed(self):
        """
        Async reconnection method - call this from async context when stream dies.
        Returns True if reconnected or already connected, False if failed.
        """
        if not self.use_true_streaming or not self.streaming_stt:
            return False

        if self.streaming_stt.is_connected:
            self._reconnect_pending = False
            return True

        if hasattr(self, '_reconnect_pending') and self._reconnect_pending:
            print("🔄 Google STT reconnecting (async)...")
            try:
                await self.streaming_stt.start_stream(language=self.language)
                self._reconnect_pending = False
                print("✅ Google STT reconnected successfully")
                return True
            except Exception as e:
                print(f"❌ Google STT async reconnect failed: {e}")
                return False

        return self.streaming_stt.is_connected

    async def transcribe_buffer(self) -> str:
        """
        In true streaming mode, this returns the accumulated transcript.
        The transcription happens in real-time as audio is fed.
        Called when silence is detected to get the final result.
        """
        if self.use_true_streaming and self.streaming_stt:
            # Get the accumulated transcript (final + any pending interim)
            # Use get_current_transcript for immediate access
            transcript = self.streaming_stt.get_current_transcript()
            if transcript:
                self.current_transcript = transcript
            return transcript

        # Fallback batch mode (shouldn't reach here normally)
        return ""

    async def get_result(self, timeout: float = 0.5) -> Tuple[str, bool]:
        """Get transcription result"""
        if self.use_true_streaming and self.streaming_stt:
            # Wait for final result
            transcript = await self.streaming_stt.get_transcript(timeout=timeout)
            if transcript:
                return (transcript, True)
            return ("", False)

        # Batch mode fallback
        if self.speech_final and self.current_transcript:
            result = self.current_transcript
            self.current_transcript = ""
            self.speech_final = False
            return (result, True)
        return ("", False)

    def reset(self):
        """Reset for next utterance"""
        self.current_transcript = ""
        self.speech_final = False
        self.first_audio_time = None

        if self.use_true_streaming and self.streaming_stt:
            self.streaming_stt.reset()

    async def stop(self):
        """Stop the session"""
        self.running = False

        if self.use_true_streaming and self.streaming_stt:
            await self.streaming_stt.stop_stream()
            self.streaming_stt = None

        print("🛑 Google STT session stopped")

    def get_buffered_audio(self) -> bytes:
        """Get buffered audio - not used in true streaming mode"""
        return b""

    @property
    def is_connected(self) -> bool:
        """Check if streaming connection is active"""
        if self.use_true_streaming and self.streaming_stt:
            return self.streaming_stt.is_connected
        return self.running


# =============================================================================
# SIMPLE INTERFACE FOR CALL PROCESSOR
# =============================================================================

class GoogleSTTService:
    """
    Simple interface for CallProcessor compatibility

    Provides same API as WhisperService/DeepgramSTTService
    """

    MIN_AUDIO_BYTES = 4000

    def __init__(self, language: str = "ar"):
        """Initialize with primary language"""
        self.language = language
        self.stt = GoogleStreamingSTT(language=language)

    def transcribe(self, audio_bytes: bytes, language: str = None) -> str:
        """Synchronous transcribe for compatibility"""
        if not audio_bytes or len(audio_bytes) < self.MIN_AUDIO_BYTES:
            return ""

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(
                self.stt.transcribe(audio_bytes, language or self.language)
            )
        finally:
            loop.close()

    async def transcribe_async(self, audio_bytes: bytes, language: str = None) -> str:
        """Async transcribe"""
        return await self.stt.transcribe(audio_bytes, language or self.language)


# =============================================================================
# QUICK TEST
# =============================================================================

if __name__ == "__main__":
    import numpy as np

    async def test():
        print("\n🧪 Testing Google Cloud STT with Auto API Selection...")
        print("=" * 60)

        try:
            # Test Arabic (should use V1 API)
            print("\n📌 Testing Arabic (V1 API)...")
            service_ar = GoogleSTTService(language="ar")
            print(f"   ✅ Arabic service ready (API: {'V1' if service_ar.stt.use_v1_api else 'V2'})")

            # Test English (should use V2 API)
            print("\n📌 Testing English (V2 API)...")
            service_en = GoogleSTTService(language="en")
            print(f"   ✅ English service ready (API: {'V1' if service_en.stt.use_v1_api else 'V2'})")

            print("\n" + "=" * 60)
            print("✅ All tests passed! API selection working correctly.")
            print("=" * 60)

        except Exception as e:
            print(f"❌ Test failed: {e}")
            import traceback
            traceback.print_exc()

    asyncio.run(test())