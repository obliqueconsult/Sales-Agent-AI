================================================================================
FLOW: LOCAL SIMULATOR (Complete walkthrough with files & methods)
================================================================================

1. START: python local_simulator.py
   │
   ├─ main() in local_simulator.py
   │  │
   │  ├─ Create agent_config (dict)
   │  │
   │  ├─ processor = CallProcessor(CallType.OUTBOUND, agent_config)
   │  │  │
   │  │  └─ CallProcessor.__init__() in services/call_processor.py
   │  │     ├─ self.agent = ConversationAgentFactory.create_agent()
   │  │     │  └─ Returns OutboundCallAgent with agent_config
   │  │     ├─ self.stt = WhisperService()
   │  │     ├─ self.tts = TTSService()
   │  │     └─ self.db = SessionLocal() (SQLAlchemy session)
   │  │
   │  └─ simulator = LocalAudioSimulator(processor)
   │     │
   │     └─ LocalAudioSimulator.__init__() in local_simulator.py
   │        ├─ self.processor = processor (reference to CallProcessor)
   │        ├─ self.audio = pyaudio.PyAudio()
   │        └─ Create WAV files for recording
   │
   └─ await simulator.run()
      │
      ├─ LocalAudioSimulator.run() in local_simulator.py
      │  │
      │  ├─ Print header info
      │  │
      │  ├─ opening = self.processor.get_opening_message()
      │  │  │
      │  │  └─ CallProcessor.get_opening_message() in services/call_processor.py
      │  │     └─ return self.agent.get_opening_message()
      │  │        └─ OutboundCallAgent.get_opening_message()
      │  │           └─ Returns "السلام عليكم، میں آپ کے بینک کی طرف سے..."
      │  │
      │  ├─ audio_bytes = await self.processor.synthesize_speech(opening)
      │  │  │
      │  │  └─ CallProcessor.synthesize_speech() in services/call_processor.py
      │  │     ├─ loop.run_in_executor(self.tts.synthesize, text)
      │  │     └─ TTSService.synthesize() in services/tts_service.py
      │  │        └─ Returns PCM16 audio bytes
      │  │
      │  ├─ await self.play_audio(audio_bytes)
      │  │  │
      │  │  └─ LocalAudioSimulator.play_audio() in local_simulator.py
      │  │     ├─ pyaudio stream.open(output=True)
      │  │     └─ stream.write(audio_bytes)  # Play through speakers
      │  │
      │  ├─ self.processor.save_message("bot", opening)
      │  │  │
      │  │  └─ CallProcessor.save_message() in services/call_processor.py
      │  │     └─ db.add(CallMessage(...))
      │  │        └─ db.py: Saves to SQLite calls.db
      │  │
      │  └─ while await self.run_conversation_turn():
      │
      └─ LocalAudioSimulator.run_conversation_turn() in local_simulator.py
         │
         ├─ TURN LOOP (repeats until "bye"):
         │  │
         │  ├─ audio_bytes = await self.capture_audio_until_silence()
         │  │  │
         │  │  └─ LocalAudioSimulator.capture_audio_until_silence() in local_simulator.py
         │  │     ├─ pyaudio stream.open(input=True)
         │  │     ├─ Read chunks from microphone
         │  │     ├─ Detect silence (_detect_silence method)
         │  │     └─ Return PCM16 audio bytes (everything you spoke)
         │  │
         │  ├─ transcript = await self.processor.process_audio(audio_bytes, "ur")
         │  │  │
         │  │  └─ CallProcessor.process_audio() in services/call_processor.py
         │  │     ├─ loop.run_in_executor(self.stt.transcribe, audio_bytes, "ur")
         │  │     └─ WhisperService.transcribe() in services/whisper_service.py
         │  │        ├─ Convert PCM16 to float32
         │  │        └─ Run Whisper model
         │  │           └─ Return transcript string
         │  │
         │  ├─ Print: "📝 Customer: {transcript}"
         │  │
         │  ├─ self.processor.save_message("customer", transcript)
         │  │  │
         │  │  └─ CallProcessor.save_message() in services/call_processor.py
         │  │     └─ db.add(CallMessage(call_sid, "customer", transcript))
         │  │
         │  ├─ self.processor.add_to_history("user", transcript)
         │  │  │
         │  │  └─ CallProcessor.add_to_history() in services/call_processor.py
         │  │     └─ Append to self.conversation_history list
         │  │
         │  ├─ response = await self.processor.get_agent_response(transcript)
         │  │  │
         │  │  └─ CallProcessor.get_agent_response() in services/call_processor.py
         │  │     └─ await self.agent.get_response(transcript, self.conversation_history)
         │  │        │
         │  │        └─ OutboundCallAgent.get_response() in services/conversation_agent.py
         │  │           ├─ Check if USE_LLM env var is true
         │  │           │
         │  │           ├─ If false (rule-based):
         │  │           │  └─ self._get_rule_based_response(transcript)
         │  │           │     ├─ Match keywords: "balance", "transaction", etc.
         │  │           │     ├─ If "balance" in transcript.lower():
         │  │           │     │  └─ Return "آپ کا موجودہ بیلنس پانچ سو روپے ہے"
         │  │           │     └─ Else: Return default response
         │  │           │
         │  │           └─ If true (LLM):
         │  │              └─ self._get_llm_response(transcript)
         │  │                 ├─ Build messages array with system prompt + history
         │  │                 ├─ Call OpenAI API (async)
         │  │                 └─ Return LLM response
         │  │
         │  ├─ Print: "🤖 Agent: {response}"
         │  │
         │  ├─ self.processor.save_message("bot", response)
         │  │  │
         │  │  └─ Saves to DB
         │  │
         │  ├─ self.processor.add_to_history("assistant", response)
         │  │  │
         │  │  └─ Append to conversation_history
         │  │
         │  ├─ audio_bytes = await self.processor.synthesize_speech(response)
         │  │  │
         │  │  └─ CallProcessor.synthesize_speech() in services/call_processor.py
         │  │     ├─ loop.run_in_executor(self.tts.synthesize, response)
         │  │     └─ TTSService.synthesize() in services/tts_service.py
         │  │        ├─ Call Google Cloud TTS API
         │  │        └─ Return PCM16 audio bytes
         │  │
         │  ├─ self.bot_wav.writeframes(audio_bytes)  # Record bot response
         │  │
         │  ├─ await self.play_audio(audio_bytes)
         │  │  │
         │  │  └─ Play response through speakers
         │  │
         │  └─ if "bye" in transcript.lower(): return False
         │     │
         │     └─ Exit loop
         │
         └─ self.close()
            │
            ├─ self.customer_wav.close()  # Close WAV file
            ├─ self.bot_wav.close()
            ├─ self.audio.terminate()
            └─ self.processor.close()
               └─ self.db.close()  # Close database connection


================================================================================
FLOW: TWILIO INTEGRATION (Same CallProcessor, different I/O)
================================================================================

1. START: uvicorn app:app
   │
   ├─ Twilio calls your phone
   │
   └─ Twilio connects to /twilio-stream WebSocket endpoint
      │
      ├─ @app.websocket("/twilio-stream") in app.py
      │  │
      │  └─ async def twilio_stream(ws: WebSocket):
      │     │
      │     ├─ await ws.accept()
      │     │
      │     └─ while True: (event loop)
      │        │
      │        ├─ raw = await ws.receive_text()
      │        ├─ data = json.loads(raw)
      │        ├─ evt = data.get("event")
      │        │
      │        ├─ IF evt == "start":
      │        │  │
      │        │  ├─ call_sid = data["start"]["callSid"]
      │        │  ├─ stream_sid = data["start"]["streamSid"]
      │        │  │
      │        │  ├─ processor = CallProcessor(CallType.OUTBOUND, AGENT_CONFIG)
      │        │  │  │
      │        │  │  └─ Same initialization as simulator
      │        │  │
      │        │  ├─ session = CallSession(ws, stream_sid, call_sid, processor)
      │        │  │  │
      │        │  │  └─ CallSession.__init__() in call_session.py
      │        │  │     ├─ self.processor = processor (REUSES CallProcessor)
      │        │  │     ├─ self.ws = ws (WebSocket for sending back audio)
      │        │  │     └─ Create WAV files for recording
      │        │  │
      │        │  └─ SESSIONS.add(session)
      │        │
      │        ├─ ELIF evt == "media":
      │        │  │
      │        │  └─ await session.handle_media(data["media"]["payload"])
      │        │     │
      │        │     └─ CallSession.handle_media() in call_session.py
      │        │        │
      │        │        ├─ pcm16 = mulaw_to_pcm16(payload_b64)
      │        │        │  │
      │        │        │  └─ utils/audio.py: Convert Twilio's µ-law to PCM16
      │        │        │
      │        │        ├─ self.buffer.extend(pcm16)
      │        │        ├─ self.customer_wav.writeframes(pcm16)  # Record
      │        │        │
      │        │        ├─ if len(self.buffer) >= 16000 * 2:  # ~2 seconds
      │        │        │  │
      │        │        │  └─ await self._process_buffer()
      │        │        │     │
      │        │        │     ├─ transcript = await self.processor.process_audio(...)
      │        │        │     │  │
      │        │        │     │  └─ SAME CallProcessor method as simulator
      │        │        │     │     └─ Whisper STT
      │        │        │     │
      │        │        │     ├─ self.processor.save_message("customer", transcript)
      │        │        │     ├─ self.processor.add_to_history("user", transcript)
      │        │        │     │
      │        │        │     ├─ response = await self.processor.get_agent_response(...)
      │        │        │     │  │
      │        │        │     │  └─ SAME CallProcessor method as simulator
      │        │        │     │     └─ Conversation Agent Logic
      │        │        │     │
      │        │        │     ├─ self.processor.save_message("bot", response)
      │        │        │     ├─ self.processor.add_to_history("assistant", response)
      │        │        │     │
      │        │        │     ├─ audio_bytes = await self.processor.synthesize_speech(...)
      │        │        │     │  │
      │        │        │     │  └─ SAME CallProcessor method as simulator
      │        │        │     │     └─ Google TTS
      │        │        │     │
      │        │        │     ├─ self.bot_wav.writeframes(audio_bytes)
      │        │        │     │
      │        │        │     └─ await self._send_audio_chunks(audio_bytes)
      │        │        │        │
      │        │        │        └─ CallSession._send_audio_chunks() in call_session.py
      │        │        │           ├─ Split audio into 20ms chunks (320 bytes)
      │        │        │           ├─ base64.encode each chunk
      │        │        │           ├─ Create JSON message:
      │        │        │           │  {
      │        │        │           │    "event": "media",
      │        │        │           │    "streamSid": stream_sid,
      │        │        │           │    "media": {"payload": "...base64..."}
      │        │        │           │  }
      │        │        │           └─ await ws.send_text(json_message)
      │        │        │              │
      │        │        │              └─ Sends audio BACK to Twilio
      │        │        │                 └─ Caller hears bot response
      │        │        │
      │        │        └─ self.buffer.clear()
      │        │
      │        └─ ELIF evt == "stop":
      │           │
      │           └─ await session.close()
      │              └─ Close WAV files, close DB connection
      │


================================================================================
FILE STRUCTURE & METHODS SUMMARY
================================================================================

services/call_processor.py
├─ class CallProcessor
│  ├─ __init__(call_type, agent_config)
│  ├─ process_audio(audio_bytes, language) → transcript (STT)
│  ├─ get_agent_response(user_text) → response (Agent Logic)
│  ├─ synthesize_speech(text) → audio_bytes (TTS)
│  ├─ save_message(direction, text) → None (DB)
│  ├─ add_to_history(role, content) → None (Memory)
│  ├─ get_opening_message() → str
│  └─ close() → None (Cleanup)

services/conversation_agent.py
├─ class ConversationAgent (ABC)
│  └─ get_response(user_text, history) → response
│
├─ class OutboundCallAgent(ConversationAgent)
│  ├─ __init__(config)
│  ├─ get_response(user_text, history) → response
│  ├─ _get_rule_based_response(text) → response
│  ├─ _get_llm_response(text) → response
│  ├─ get_opening_message() → str
│  └─ update_config(new_config) → None
│
└─ class ConversationAgentFactory
   └─ create_agent(call_type, config) → ConversationAgent

services/whisper_service.py
├─ class WhisperService
│  ├─ __init__(model_size, device, compute_type)
│  └─ transcribe(pcm16_bytes, language) → transcript

services/tts_service.py
├─ class TTSService
│  ├─ __init__(lang, voice, sample_rate)
│  └─ synthesize(text) → audio_bytes

local_simulator.py
├─ class LocalAudioSimulator
│  ├─ __init__(processor: CallProcessor)
│  ├─ capture_audio_until_silence() → audio_bytes (Microphone)
│  ├─ play_audio(audio_bytes) → None (Speakers)
│  ├─ run_conversation_turn() → bool
│  ├─ run() → None
│  └─ close() → None
│
└─ async def main()

call_session.py
├─ class CallSession
│  ├─ __init__(ws, stream_sid, call_sid, processor)
│  ├─ handle_media(payload_b64) → None (Twilio audio in)
│  ├─ _process_buffer() → None (STT → Agent → TTS)
│  ├─ _send_audio_chunks(audio_bytes) → None (Twilio audio out)
│  └─ close() → None
│
└─ class SessionManager
   ├─ add(session) → None
   ├─ remove(stream_sid) → None
   └─ get(stream_sid) → CallSession | None

app.py
├─ @app.get("/health")
├─ @app.post("/start-call")
└─ @app.websocket("/twilio-stream")

db.py
├─ class CallMessage
│  ├─ id (PK)
│  ├─ call_sid (FK)
│  ├─ direction (customer | bot)
│  ├─ message_text
│  └─ timestamp
│
└─ SessionLocal (SQLAlchemy session factory)

utils/audio.py
└─ mulaw_to_pcm16(payload_b64) → pcm16_bytes


================================================================================
KEY POINT: CODE REUSE
================================================================================

CallProcessor is used by BOTH:

1. Simulator:
   processor.process_audio() ← Whisper
   processor.get_agent_response() ← Agent logic
   processor.synthesize_speech() ← Google TTS

2. Twilio:
   processor.process_audio() ← SAME METHOD
   processor.get_agent_response() ← SAME METHOD
   processor.synthesize_speech() ← SAME METHOD

Only I/O adapters differ:
- Simulator: PyAudio microphone/speaker
- Twilio: WebSocket µ-law encoding/decoding
- Future SIP: SIP audio codec handling