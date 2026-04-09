# 📋 Quick Reference - AI Voice Agent

## 🚀 Quick Start

```bash
# 1. Install dependencies
pip install --break-system-packages fastapi uvicorn websockets twilio \
    faster-whisper google-cloud-texttospeech sqlalchemy python-dotenv pyaudio numpy

# 2. Test locally (no Twilio needed)
python local_simulator.py

# 3. Run Twilio server
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

---

## 📁 File Roles

| File | Purpose | Role |
|------|---------|------|
| `app.py` | Twilio WebSocket server | Entry point for calls |
| `call_session.py` | Twilio I/O handler | Decode/encode audio |
| `local_simulator.py` | Local testing | Test without Twilio |
| `db.py` | Database models | CallMessage + CallScript |
| `services/call_processor.py` | Core pipeline | STT → Agent → TTS |
| `services/conversation_agent.py` | Bot logic | Generate responses |
| `services/script_manager.py` | Script loader | Load from DB/JSON |
| `services/whisper_service.py` | Speech-to-text | Transcribe audio |
| `services/tts_service.py` | Text-to-speech | Generate voice |
| `utils/audio.py` | Audio conversion | µ-law ↔ PCM16 |
| `scripts/banking_agent.json` | Agent config | Conversation flow |

---

## ⚙️ Key Environment Variables

```bash
# Required for Twilio
TWILIO_ACCOUNT_SID=ACxxxx
TWILIO_AUTH_TOKEN=your_token
TWILIO_PHONE_NUMBER=+1234567890
TWILIO_TO_NUMBER=+1234567890
NGROK_URL=https://abc123.ngrok.io

# Whisper Config
WHISPER_MODEL_SIZE=small      # tiny, base, small, medium, large
WHISPER_DEVICE=cpu            # cpu or cuda
STT_LANGUAGE=ur               # ur, en, hi, etc.

# TTS Config
TTS_OUTPUT_LANGUAGE=ur-IN
TTS_OUTPUT_VOICE=ur-IN-Chirp3-HD-Charon

# Optional LLM
USE_LLM=false                 # true to use OpenAI/Claude
OPENAI_API_KEY=sk-xxx
OPENAI_MODEL=gpt-4-turbo

# Database
DATABASE_URL=sqlite:///./calls.db
```

---

## 🔧 Common Operations

### Add New Agent Script

1. Create JSON file in `scripts/`:
```json
{
  "agent_name": "Insurance Agent",
  "purpose": "Policy sales",
  "opening_message": "Hello, I'm calling about...",
  "conversation_flow": [
    {
      "stage": "greeting",
      "triggers": ["hello", "hi"],
      "response": "Thank you for answering..."
    }
  ]
}
```

2. Load script:
```python
from services.script_manager import ScriptManager
manager = ScriptManager()
script = manager.get_script("insurance_agent")
```

### Change Voice

Update `.env`:
```bash
# For English
TTS_OUTPUT_LANGUAGE=en-US
TTS_OUTPUT_VOICE=en-US-Wavenet-D

# For Urdu
TTS_OUTPUT_LANGUAGE=ur-IN
TTS_OUTPUT_VOICE=ur-IN-Chirp3-HD-Charon

# For Hindi
TTS_OUTPUT_LANGUAGE=hi-IN
TTS_OUTPUT_VOICE=hi-IN-Wavenet-A
```

### Switch to LLM Mode

Update `.env`:
```bash
USE_LLM=true
OPENAI_API_KEY=sk-your-key
OPENAI_MODEL=gpt-4-turbo
LLM_MAX_TOKENS=150
LLM_TEMPERATURE=0.7
```

---

## 🐛 Debugging

### Check Database
```python
from db import SessionLocal, CallMessage
db = SessionLocal()
messages = db.query(CallMessage).all()
for msg in messages:
    print(f"{msg.direction}: {msg.message_text}")
```

### Test STT Only
```python
from services.whisper_service import WhisperService
import wave

stt = WhisperService(model_size="small", device="cpu")
with wave.open("test.wav", "rb") as wf:
    audio = wf.readframes(wf.getnframes())
transcript = stt.transcribe(audio, language="ur")
print(transcript)
```

### Test TTS Only
```python
from services.tts_service import TTSService
import wave

tts = TTSService(lang="ur-IN", voice="ur-IN-Chirp3-HD-Charon", sample_rate=16000)
audio = tts.synthesize("سلام، کیسے ہیں آپ؟")

with wave.open("output.wav", "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(16000)
    wf.writeframes(audio)
```

---

## 📊 Monitoring

### View Call Logs
```sql
-- SQLite
SELECT call_sid, direction, message_text, timestamp 
FROM call_messages 
ORDER BY timestamp DESC 
LIMIT 10;
```

### Check Recordings
```bash
ls -lh rec_*.wav
```

---

## 🆘 Troubleshooting

| Issue | Solution |
|-------|----------|
| `ImportError: No module named 'services'` | Check `services/__init__.py` exists |
| `CallScript not found` | Check `db.py` has CallScript model |
| `No audio output` | Check TTS credentials and sample rate |
| `STT not working` | Verify Whisper model downloaded |
| `Twilio connection failed` | Check ngrok URL and credentials |

---

## 📞 API Endpoints

### Start Outbound Call
```bash
POST /start-call?script_id=banking_agent
```

### WebSocket Stream
```
WS /twilio-stream?script_id=banking_agent
```

### Health Check
```bash
GET /health
```

---

## 🎯 Sample Conversation Flow

1. **System:** Outbound call initiated
2. **Bot:** "السلام عليکم، کیا آپ کے پاس دو منٹ ہیں؟"
3. **Caller:** "جی ہاں"
4. **Bot:** "شکریہ! تو سنیں، یہ ورچوئل کارڈ..."
5. **Caller:** "مزید بتائیں"
6. **Bot:** "یہ فوری طور پر جاری ہوتا ہے..."
7. **System:** Saves conversation to database

---

**Status:** ✅ Ready to use!
