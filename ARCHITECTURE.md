# 🏗️ AI Voice Agent - System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         ENTRY POINTS                                 │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌────────────────┐                        ┌─────────────────────┐  │
│  │  Twilio Call   │                        │  Local Microphone   │  │
│  │   (app.py)     │                        │ (local_simulator.py)│  │
│  └────────┬───────┘                        └──────────┬──────────┘  │
│           │                                           │             │
│           │ WebSocket                                 │ PyAudio     │
│           ▼                                           ▼             │
└───────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                         I/O LAYER                                    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌────────────────────────┐            ┌────────────────────────┐   │
│  │    CallSession         │            │ LocalAudioSimulator    │   │
│  │  (call_session.py)     │            │  (local_simulator.py)  │   │
│  ├────────────────────────┤            ├────────────────────────┤   │
│  │ • Twilio WebSocket     │            │ • Microphone capture   │   │
│  │ • µ-law decoding       │            │ • Speaker output       │   │
│  │ • 8kHz PCM16           │            │ • 16kHz PCM16          │   │
│  │ • WAV recording        │            │ • WAV recording        │   │
│  └──────────┬─────────────┘            └──────────┬─────────────┘   │
│             │                                     │                 │
│             │ Delegates business logic to:        │                 │
│             │                                     │                 │
└─────────────┼─────────────────────────────────────┼──────────────────┘
              │                                     │
              └──────────────┬──────────────────────┘
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     BUSINESS LOGIC LAYER                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │             CallProcessor (services/call_processor.py)        │   │
│  ├──────────────────────────────────────────────────────────────┤   │
│  │  Core Processing Pipeline:                                   │   │
│  │                                                               │   │
│  │  1. Audio → STT (Whisper)                                    │   │
│  │  2. Text → Agent (Conversation Logic)                        │   │
│  │  3. Response → TTS (Google)                                  │   │
│  │  4. Save to Database                                         │   │
│  └────────┬─────────────────────────────────────────────────────┘   │
│           │                                                           │
│           │ Uses:                                                     │
│           │                                                           │
│           ├──► WhisperService (services/whisper_service.py)         │
│           │    └─► Speech to Text (Urdu/English)                    │
│           │                                                           │
│           ├──► ConversationAgent (services/conversation_agent.py)   │
│           │    └─► Rule-based or LLM responses                      │
│           │                                                           │
│           ├──► TTSService (services/tts_service.py)                 │
│           │    └─► Text to Speech (Google Cloud TTS)               │
│           │                                                           │
│           └──► ScriptManager (services/script_manager.py)           │
│                └─► Load agent scripts from DB/JSON                  │
│                                                                       │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                      DATA LAYER                                      │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌──────────────────────┐          ┌─────────────────────────────┐  │
│  │   Database (db.py)   │          │  Scripts (scripts/)         │  │
│  ├──────────────────────┤          ├─────────────────────────────┤  │
│  │ • CallMessage        │          │ • banking_agent.json        │  │
│  │ • CallScript         │          │ • insurance_campaign.json   │  │
│  │                      │          │ • support_agent.json        │  │
│  └──────────────────────┘          └─────────────────────────────┘  │
│                                                                       │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                    UTILITY LAYER                                     │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │              audio.py (utils/audio.py)                       │   │
│  ├──────────────────────────────────────────────────────────────┤   │
│  │  • mulaw_to_pcm16()  - Convert Twilio µ-law to PCM16        │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                       │
└─────────────────────────────────────────────────────────────────────┘

═══════════════════════════════════════════════════════════════════════

🎯 DESIGN PRINCIPLES:

1. ✅ Separation of Concerns
   - I/O Layer: Handle transport (Twilio, Local, SIP)
   - Business Logic: Process calls (STT, Agent, TTS)
   - Services: Specialized functionality

2. ✅ Transport Agnostic
   - CallProcessor works with ANY I/O layer
   - Same logic for Twilio, Local Mic, or WebRTC

3. ✅ No Code Mixing
   - Each file has ONE responsibility
   - Clear interfaces between layers

4. ✅ Testability
   - Business logic can be tested without I/O
   - Mock services easily

═══════════════════════════════════════════════════════════════════════

📞 CALL FLOW EXAMPLE (Twilio):

1. Phone rings → Twilio connects
2. Twilio streams µ-law audio → WebSocket
3. CallSession decodes µ-law → PCM16
4. CallSession → CallProcessor.process_audio()
5. WhisperService transcribes audio → text
6. ConversationAgent generates response
7. TTSService converts response → audio
8. CallSession sends audio back to Twilio
9. Caller hears bot's voice
10. Database saves conversation

═══════════════════════════════════════════════════════════════════════
```
