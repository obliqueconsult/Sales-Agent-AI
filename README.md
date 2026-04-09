# 🎙️ AI Voice Agent - Complete Project

## ✨ **ALL ISSUES FIXED AND READY TO RUN** ✨
admin@example.com` / `admin123!`
---
gcloud compute ssh voice-agent --zone=me-central1-a

# Restart (recommended - stops and starts)
sudo systemctl restart voxa

# Or stop then start separately
sudo systemctl stop voxa
sudo systemctl start voxa

# Check status
sudo systemctl status voxa

# View live logs
sudo journalctl -u voxa -f

## 📦 **What You Have**

```
ai-voice-agent/
├── 📄 app.py                          # Twilio WebSocket server
├── 📄 call_session.py                 # Twilio I/O handler  
├── 📄 local_simulator.py              # Local testing (no Twilio needed)
├── 📄 db.py                           # Database models (FIXED ✅)
│
├── 📁 services/                       # Business logic
│   ├── __init__.py
│   ├── call_processor.py              # Core pipeline (STT→Agent→TTS)
│   ├── conversation_agent.py          # Bot conversation logic
│   ├── script_manager.py              # Load agent scripts
│   ├── tts_service.py                 # Google Text-to-Speech
│   └── whisper_service.py             # Speech-to-Text
│
├── 📁 utils/                          # Utilities
│   ├── __init__.py
│   └── audio.py                       # Audio conversion
│
├── 📁 scripts/                        # Agent configurations
│   └── banking_agent.json             # Virtual card sales script
│
└── 📚 docs/                           # Documentation
    ├── FIX_SUMMARY.md                 # What was fixed
    ├── ARCHITECTURE.md                # System design
    └── QUICK_REFERENCE.md             # Commands & tips
```

---

## 🔧 **What Was Fixed**

### ❌ **Issue 1: Missing `CallScript` Model**
**Before:** `ImportError: cannot import name 'CallScript' from 'db'`
**After:** ✅ Added complete `CallScript` model to `db.py`

### ❌ **Issue 2: Missing Directory Structure**
**Before:** `ModuleNotFoundError: No module named 'services'`
**After:** ✅ Created `services/`, `utils/`, `scripts/` with proper `__init__.py`

### ❌ **Issue 3: Import Paths**
**Before:** Files couldn't import from `services.` and `utils.`
**After:** ✅ All imports working correctly

---

## 🚀 **Quick Start**

### **Option 1: Test Locally (No Twilio Needed)**
```bash
# Install dependencies
pip install --break-system-packages fastapi uvicorn websockets twilio \
    faster-whisper google-cloud-texttospeech sqlalchemy python-dotenv pyaudio numpy

# Run local simulator
python local_simulator.py
```

### **Option 2: Run with Twilio**
```bash
# 1. Set up environment variables (create .env file)
TWILIO_ACCOUNT_SID=your_sid
TWILIO_AUTH_TOKEN=your_token
TWILIO_PHONE_NUMBER=+1234567890
TWILIO_TO_NUMBER=+1234567890
NGROK_URL=https://your-url.ngrok.io

# 2. Start server
uvicorn app:app --reload --host 0.0.0.0 --port 8000

# 3. Expose with ngrok
ngrok http 8000
```

---

## 📋 **Environment Variables**

Create a `.env` file:

```bash
# ═══════════════════════════════════════
# TWILIO (for phone calls)
# ═══════════════════════════════════════
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_PHONE_NUMBER=+1234567890
TWILIO_TO_NUMBER=+0987654321
NGROK_URL=https://abc123.ngrok.io

# ═══════════════════════════════════════
# SPEECH TO TEXT (Whisper)
# ═══════════════════════════════════════
WHISPER_MODEL_SIZE=small              # tiny, base, small, medium, large
WHISPER_DEVICE=cpu                    # cpu or cuda
STT_LANGUAGE=ur                       # ur=Urdu, en=English, hi=Hindi

# ═══════════════════════════════════════
# TEXT TO SPEECH (Google Cloud TTS)
# ═══════════════════════════════════════
TTS_OUTPUT_LANGUAGE=ur-IN
TTS_OUTPUT_VOICE=ur-IN-Chirp3-HD-Charon
# Other voices:
# English: en-US-Wavenet-D
# Hindi: hi-IN-Wavenet-A

# ═══════════════════════════════════════
# OPTIONAL: LLM (OpenAI/Claude)
# ═══════════════════════════════════════
USE_LLM=false                         # Set to true to use LLM
OPENAI_API_KEY=sk-xxxxxxxx            # If USE_LLM=true
OPENAI_MODEL=gpt-4-turbo              # Or gpt-3.5-turbo
LLM_MAX_TOKENS=150
LLM_TEMPERATURE=0.7

# ═══════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════
DATABASE_URL=sqlite:///./calls.db     # Or postgres://...
```

---

## 🎯 **Architecture Principles**

### **1. Separation of Concerns**
- **I/O Layer:** Handles Twilio, Local Mic, SIP
- **Business Logic:** Processes STT → Agent → TTS
- **Services:** Specialized components

### **2. No Code Mixing**
- Each file has **ONE responsibility**
- Clear interfaces between layers

### **3. Transport Agnostic**
- `CallProcessor` works with **ANY** I/O source
- Same logic for Twilio, Local, WebRTC, SIP

---

## 📞 **How It Works**

```
┌─────────────┐
│ Phone Call  │
└──────┬──────┘
       │
       ▼
┌─────────────────────┐
│  Twilio Streams     │ ◄─── µ-law audio (8kHz)
│  (WebSocket)        │
└──────┬──────────────┘
       │
       ▼
┌─────────────────────┐
│  CallSession        │ ◄─── Decode µ-law → PCM16
│  (I/O Layer)        │
└──────┬──────────────┘
       │
       ▼
┌─────────────────────┐
│  CallProcessor      │ ◄─── Business Logic
│  (Core)             │
└──────┬──────────────┘
       │
       ├──► WhisperService   (Speech → Text)
       ├──► ConversationAgent (Generate Response)
       ├──► TTSService       (Text → Speech)
       └──► Database         (Save Logs)
       │
       ▼
┌─────────────────────┐
│  Audio Back to      │
│  Twilio → Caller    │
└─────────────────────┘
```

---

## 🎓 **Example Usage**

### **Test Locally**
```bash
python local_simulator.py
```

Output:
```
════════════════════════════════════════════════════════════
🎙️  LOCAL AUDIO SIMULATOR - Voice Agent Test
════════════════════════════════════════════════════════════
Call ID: call_20250101_120000
Agent: Banking Assistant
════════════════════════════════════════════════════════════

🤖 Agent: السلام علیکم، کیا آپ کے پاس دو منٹ ہیں؟

🎤 Listening... (speak now, silence to end)
✓ Silence detected, processing...
📝 Customer: جی ہاں، بتائیں
🤖 Agent: شکریہ! یہ ورچوئل کارڈ بہت خصوصی ہے...
🔊 Synthesizing speech...
```

### **Start Outbound Call (Twilio)**
```bash
curl -X POST "http://localhost:8000/start-call?script_id=banking_agent"
```

Response:
```json
{
  "call_sid": "CAxxxxxxxxxxxx",
  "script": "banking_agent"
}
```

---

## 📚 **Documentation**

- **[FIX_SUMMARY.md](./FIX_SUMMARY.md)** - What was fixed and why
- **[ARCHITECTURE.md](./ARCHITECTURE.md)** - System design diagrams
- **[QUICK_REFERENCE.md](./QUICK_REFERENCE.md)** - Commands and tips

---

## 🐛 **Troubleshooting**

### **ImportError: No module named 'services'**
✅ **Fixed!** Make sure you're using the files from `/mnt/user-data/outputs/`

### **ImportError: cannot import name 'CallScript'**
✅ **Fixed!** The new `db.py` includes `CallScript` model

### **No audio output**
Check:
1. Google Cloud TTS credentials
2. Sample rate matches (8kHz for Twilio, 16kHz for local)
3. Audio device permissions

### **Whisper not working**
```bash
# Download model manually
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu')"
```

---

## 🔐 **Security Notes**

1. **Never commit `.env` file**
2. **Keep API keys secret**
3. **Use environment variables only**
4. **Review recordings regularly**

---

## 📊 **Database Schema**

### **CallMessage**
```sql
CREATE TABLE call_messages (
    id INTEGER PRIMARY KEY,
    call_sid TEXT,
    direction TEXT,          -- 'customer' or 'bot'
    message_text TEXT,
    timestamp DATETIME
);
```

### **CallScript**
```sql
CREATE TABLE call_scripts (
    id INTEGER PRIMARY KEY,
    script_id TEXT UNIQUE,
    agent_name TEXT,
    purpose TEXT,
    config TEXT,            -- JSON configuration
    target_numbers TEXT,    -- JSON array of numbers
    is_active BOOLEAN,
    created_at DATETIME,
    updated_at DATETIME
);
```

---

## 🎉 **Status**

✅ All imports working
✅ Database models complete
✅ Proper directory structure
✅ Architecture principles maintained
✅ Ready to run!

---

## 📞 **Support**

If you encounter any issues:

1. Check the error message
2. Review [FIX_SUMMARY.md](./FIX_SUMMARY.md)
3. Verify environment variables
4. Test locally first (`python local_simulator.py`)

---

**Built with ❤️ following clean architecture principles**

**Version:** 1.0.0 (Fixed)
**Last Updated:** October 2025
#   S a l e s - A g e n t - A I  
 