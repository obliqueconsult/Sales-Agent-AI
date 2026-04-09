# app.py - CORRECTED VERSION WITH FULL LOGGING
"""
FastAPI Twilio integration with proper turn-taking and dynamic outbound number
"""

import os
import json
import asyncio
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from twilio.rest import Client
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Initialize database first
from db import init_db, CallDB
init_db()

# Core services
from call_session import CallSession, SessionManager
from services.call_processor import CallProcessor
from services.conversation_agent import CallType
from services.script_manager import ScriptManager

import csv
from io import StringIO
from fastapi import File, UploadFile
from fastapi.responses import StreamingResponse

# --------------------------------------------------------------------------
# FastAPI Setup
# --------------------------------------------------------------------------

app = FastAPI(title="Twilio Voice Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

try:
    app.mount("/static", StaticFiles(directory="static"), name="static")
except Exception:
    print("⚠️ Static folder not found, dashboard won't be served")

SESSIONS = SessionManager()
SCRIPT_MANAGER = ScriptManager()

# --------------------------------------------------------------------------
# Root + Health
# --------------------------------------------------------------------------

@app.get("/")
def root():
    try:
        return FileResponse("static/login.html")
    except Exception:
        return {
            "name": "Voice Bot API",
            "version": "1.0",
            "status": "running",
            "endpoints": {
                "health": "/health",
                "calls": "/calls",
                "stats": "/stats",
                "start_call": "/start-call (POST)",
                "dashboard": "/static/dashboard.html",
            },
        }

@app.get("/health")
def health():
    return {"ok": True, "sessions": SESSIONS.count()}

# --------------------------------------------------------------------------
# Call Records
# --------------------------------------------------------------------------

@app.get("/calls")
def get_calls(limit: int = 20):
    return {"calls": CallDB.get_recent_calls(limit)}

@app.get("/calls/{call_sid}")
def get_call(call_sid: str):
    call = CallDB.get_call(call_sid)
    if not call:
        return {"error": "Call not found"}
    return {"call": call, "messages": CallDB.get_messages(call_sid)}

@app.get("/stats")
def get_stats():
    return CallDB.get_call_stats()

# --------------------------------------------------------------------------
# Outbound Call Trigger (FULL LOGGING)
# --------------------------------------------------------------------------

@app.post("/start-call")
def start_call(script_id: str = "banking_agent"):
    """Start outbound call using customer_phone from JSON"""

    print("\n" + "=" * 80)
    print(f"🚀 /start-call triggered | script_id={script_id}")
    print("=" * 80)

    try:
        # Validate env vars
        print("🔍 Validating environment variables...")
        required_env = ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER", "NGROK_URL"]

        for key in required_env:
            val = os.environ.get(key)
            print(f"  • {key} = {'SET' if val else '❌ MISSING'}")
            if not val:
                return JSONResponse(
                    {"success": False, "error": f"Missing environment variable: {key}"},
                    status_code=500,
                )

        account_sid = os.environ["TWILIO_ACCOUNT_SID"]
        auth_token = os.environ["TWILIO_AUTH_TOKEN"]
        from_number = os.environ["TWILIO_PHONE_NUMBER"]
        ngrok_url = os.environ["NGROK_URL"]

        print(f"📡 NGROK URL: {ngrok_url}")
        print(f"📲 FROM_NUMBER: {from_number}")

        # Load script JSON
        script_path = Path(__file__).parent / "scripts" / f"{script_id}.json"
        print(f"📂 Loading script: {script_path.resolve()}")

        if not script_path.exists():
            print("❌ Script file not found.")
            return JSONResponse(
                {"success": False, "error": f"Script not found: {script_path.resolve()}"},
                status_code=404,
            )

        with open(script_path, "r", encoding="utf-8") as f:
            script_data = json.load(f)

        to_number = script_data.get("customer_phone")
        customer_name = script_data.get("customer_name")

        print(f"👤 Customer Name: {customer_name}")
        print(f"📞 Customer Phone: {to_number}")

        if not to_number:
            print("❌ Missing customer_phone in JSON")
            return JSONResponse({"success": False, "error": "Missing 'customer_phone'"}, status_code=400)

        script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
        print(f"📜 Loaded script: {script_id}")

        # Construct WebSocket URL
        ws_url = ngrok_url.replace("https://", "wss://")
        stream_url = f"{ws_url}/twilio-stream?script_id={script_id}"
        print("🔌 Stream URL:", stream_url)

        # Build TwiML
        twiml = f"""
        <Response>
            <Connect>
                <Stream url="{stream_url}" />
            </Connect>
            <Pause length="60"/>
        </Response>
        """

        print("🧩 TwiML generated:")
        print(twiml)

        # Make outbound call
        print("📡 Calling Twilio API...")
        client = Client(account_sid, auth_token)

        try:
            call = client.calls.create(
                to=to_number,
                from_=from_number,
                twiml=twiml.strip()
            )
        except Exception as twilio_err:
            print("❌ Twilio API ERROR:", twilio_err)
            return JSONResponse(
                {"success": False, "error": f"Twilio API Error: {str(twilio_err)}"}, status_code=500
            )

        print(f"✅ Twilio accepted call. Call SID: {call.sid}")
        print(f"📞 Outbound call initiated to {to_number}")
        print("=" * 80 + "\n")

        return {
            "success": True,
            "call_sid": call.sid,
            "to_number": to_number,
            "script": script_id,
        }

    except Exception as e:
        print("🔥 UNHANDLED ERROR in /start-call")
        import traceback
        traceback.print_exc()
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)

# --------------------------------------------------------------------------
# WebSocket - Twilio Streaming
# --------------------------------------------------------------------------

@app.websocket("/twilio-stream")
async def twilio_stream(ws: WebSocket):
    await ws.accept()
    session = None
    script_id = "banking_agent"
    keepalive_running = True

    async def send_keepalive():
        while keepalive_running:
            try:
                await asyncio.sleep(10)
                await ws.send_text(json.dumps({"event": "keepalive"}))
                print("💓 Keepalive sent")
            except Exception as e:
                print("⚠️ Keepalive error:", e)
                break

    keepalive_task = asyncio.create_task(send_keepalive())

    try:
        while True:
            try:
                raw = await ws.receive_text()
            
            except RuntimeError as re:
                print("⚠️ WebSocket runtime error:", re)
                break

            except Exception as e:
                print("⚠️ WebSocket receive error:", e)
                break

            try:
                data = json.loads(raw)
            except json.JSONDecodeError as jde:
                print("⚠️ JSON decode error:", jde)
                continue

            event = data.get("event")

            if event == "connected":
                print("🔗 WebSocket connected")

            elif event == "start":
                call_sid = data["start"]["callSid"]
                stream_sid = data["start"]["streamSid"]
                print(f"📞 Call started: {call_sid}")

                SCRIPT_MANAGER.reload_scripts()
                script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
                print(f"📋 Reloaded script for customer: {script.get('customer_name')}")

                processor = CallProcessor(CallType.OUTBOUND, script, call_sid=call_sid)
                session = CallSession(ws, stream_sid, call_sid, processor)
                SESSIONS.add(session)

                opening = processor.agent.get_opening_message(
                    script.get("customer_name", "Customer"),
                    script.get("customer_phone", "Unknown")
                )
                await session.send_opening(opening)
                print(f"🗣 Opening sent: {opening[:60]}...")

            elif event == "media" and session:
                if session.is_speaking():
                    # print(f"[{session.call_sid}] ⛔ Ignoring audio chunk (bot speaking)")
                    continue

                await session.handle_media(data["media"]["payload"])

            elif event == "stop":
                print("🛑 Call stopped")
                if session:
                    session.processor.close(outcome="completed")
                    SESSIONS.remove(session.stream_sid)
                    await session.close()
                break

    except WebSocketDisconnect:
        print("🔌 WebSocket disconnected")
        if session:
            SESSIONS.remove(session.stream_sid)
            await session.close()

    except Exception as e:
        print("❌ WebSocket error:", e)
        import traceback
        traceback.print_exc()
        if session:
            SESSIONS.remove(session.stream_sid)
            await session.close()

    finally:
        if session:
            SESSIONS.remove(session.stream_sid)
            await session.close()
            
        keepalive_running = False
        keepalive_task.cancel()
        try:
            await keepalive_task
        except:
            pass
        try:
            await ws.close()
        except:
            pass

# --------------------------------------------------------------------------
# Update Banking Agent JSON
# --------------------------------------------------------------------------

BANKING_AGENT_PATH = Path(__file__).parent / "scripts" / "banking_agent.json"

@app.post("/update_banking_agent")
async def update_banking_agent(request: Request):
    try:
        data = await request.json()

        if not BANKING_AGENT_PATH.exists():
            raise HTTPException(status_code=404, detail="banking_agent.json not found")

        with open(BANKING_AGENT_PATH, "r", encoding="utf-8") as f:
            config = json.load(f)

        config["customer_name"] = data.get("customer_name", config.get("customer_name"))
        config["customer_phone"] = data.get("customer_phone", config.get("customer_phone"))

        with open(BANKING_AGENT_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)

        print(f"✅ Updated banking_agent.json: {config}")
        return {"status": "success", "updated": config}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    


# --------------------------------------------------------------------------
# Customer Management
# --------------------------------------------------------------------------

# In-memory storage (replace with database in production)
CUSTOMERS_DB = []

@app.post("/upload-customers")
async def upload_customers(file: UploadFile = File(...)):
    """Upload customers from CSV"""
    try:
        contents = await file.read()
        csv_text = contents.decode('utf-8')
        csv_reader = csv.DictReader(StringIO(csv_text))
        
        # Validate headers
        required = ['name', 'phone', 'email', 'company', 'language']
        if not all(field in csv_reader.fieldnames for field in required):
            raise HTTPException(400, f"Missing fields. Required: {required}")
        
        CUSTOMERS_DB.clear()
        count = 0
        
        for row in csv_reader:
            if row['name'].strip() and row['phone'].strip():
                CUSTOMERS_DB.append({
                    "name": row['name'].strip(),
                    "phone": row['phone'].strip(),
                    "email": row.get('email', '').strip(),
                    "company": row.get('company', '').strip(),
                    "language": row.get('language', 'en').strip() or 'en'
                })
                count += 1
        
        print(f"✅ Uploaded {count} customers")
        return {"success": True, "count": count, "customers": CUSTOMERS_DB}
        
    except Exception as e:
        raise HTTPException(500, str(e))

@app.get("/customers")
def get_customers():
    """Get all customers"""
    return {"customers": CUSTOMERS_DB, "count": len(CUSTOMERS_DB)}

@app.delete("/customers/{index}")
def delete_customer(index: int):
    """Delete customer by index"""
    if 0 <= index < len(CUSTOMERS_DB):
        deleted = CUSTOMERS_DB.pop(index)
        return {"success": True, "deleted": deleted}
    raise HTTPException(404, "Customer not found")

@app.get("/download-template")
def download_template():
    """Download CSV template"""
    csv_content = """name,phone,email,company,language
Ahmed Hassan,+971501234567,ahmed@example.com,Tech Corp,en
Fatima Khan,+923001234567,fatima@example.com,Retail Ltd,en"""
    
    return StreamingResponse(
        iter([csv_content]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=customers_template.csv"}
    )



@app.get("/api/analytics/messages-by-stage/{call_sid}")
def get_messages_by_stage(call_sid: str):
    """Get conversation breakdown by stage"""
    messages = CallDB.get_messages(call_sid)
    
    # Group by stage
    stages = {}
    
    for msg in messages:
        metadata = msg.get("metadata", {})
        if isinstance(metadata, str):
            import json
            metadata = json.loads(metadata)
        
        stage = metadata.get("stage", "UNKNOWN")
        
        if stage not in stages:
            stages[stage] = []
        
        stages[stage].append({
            "speaker": msg["speaker"],
            "text": msg["message_text"],
            "timestamp": msg["timestamp"]
        })
    
    return {
        "call_sid": call_sid,
        "stages": stages
    }

# --------------------------------------------------------------------------
# Entry Point
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
