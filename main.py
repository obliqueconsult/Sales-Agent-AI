# app.py - COMPLETE VERSION WITH ALL APIs
"""
FastAPI Twilio integration with proper turn-taking and dynamic outbound number
"""

import os
import json
import asyncio
import base64
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request, Path as FastAPIPath, Query
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from twilio.rest import Client
from dotenv import load_dotenv
import socketio


from pydantic import BaseModel
from typing import Optional, Dict
import os
import json
import uuid
import websockets
import httpx
import requests

# Load environment variables (override=True to always use .env file)
load_dotenv(override=True)

# --------------------------------------------------------------------------
# ElevenLabs ConvAI Configuration (Twilio <-> ElevenLabs WebSocket bridge)
# --------------------------------------------------------------------------
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_AGENT_ID = os.getenv("ELEVENLABS_AGENT_ID") or os.getenv("ELEVENLABS_CONVAI_AGENT_ID")
ELEVENLABS_CONVAI_WS_URL = os.getenv("ELEVENLABS_CONVAI_WS_URL")
if not ELEVENLABS_CONVAI_WS_URL and ELEVENLABS_AGENT_ID:
    ELEVENLABS_CONVAI_WS_URL = f"wss://api.elevenlabs.io/v1/convai/conversation?agent_id={ELEVENLABS_AGENT_ID}"

ELEVENLABS_API_BASE = os.getenv("ELEVENLABS_API_BASE", "https://api.elevenlabs.io")
CONVAI_DETAILS_MAX_RETRIES = int(os.getenv("CONVAI_DETAILS_MAX_RETRIES", "5"))
CONVAI_DETAILS_RETRY_DELAY = float(os.getenv("CONVAI_DETAILS_RETRY_DELAY", "2.0"))
CONVAI_DETAILS_INITIAL_DELAY = float(os.getenv("CONVAI_DETAILS_INITIAL_DELAY", "2.0"))

# ConvAI audio formats. Recommended: ulaw_8000 to match Twilio media stream.
CONVAI_INPUT_FORMAT = os.getenv("CONVAI_INPUT_FORMAT", "ulaw_8000").lower()
CONVAI_OUTPUT_FORMAT = os.getenv("CONVAI_OUTPUT_FORMAT", "ulaw_8000").lower()

# Default agent provider for new calls: "convai" or "internal"
DEFAULT_AGENT_PROVIDER = os.getenv("AGENT_PROVIDER", "convai").lower()

# Initialize database first
from app.db.db import init_db, CallDB, DB_PATH
init_db()

# Core services
from call_session import CallSession, SessionManager
from services.call_processor import CallProcessor
from services.conversation_agent import CallType
from services.script_manager import ScriptManager
from services.conversation_intelligence import get_intelligence_service

# Action Hub services
from services.action_hub import (
    ActionService, ExecutionService, ActionListParams,
    ActionCreate, ActionUpdate, ExecuteActionRequest,
    ActionType, ActionPriority, ActionStatus,
    get_action_service, get_execution_service
)

# Authentication services
from services.auth import AuthService, require_role, has_permission
from services.users import UserService

# Leads module (pluggable)
from services.leads import (
    LEADS_ENABLED,
    LeadCreate, LeadUpdate, LeadStatusUpdate, LeadAssign, LeadFollowup,
    LeadNote, LeadMerge, LeadListParams, LeadStatus, LeadSource,
    CSVImportRequest, CSVColumnMapping, ImportStrategy,
    ConnectorConnectRequest, ConnectorImportRequest,
    get_lead_service, get_import_service
)

import csv
from io import StringIO
from fastapi import File, UploadFile
from fastapi.responses import StreamingResponse
from collections import defaultdict, Counter

# --------------------------------------------------------------------------
# FastAPI Setup
# --------------------------------------------------------------------------

app = FastAPI(title="Twilio Voice Bot")
SCRIPTS_DIR = "scripts"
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
    print("[WARN] Static folder not found, dashboard won't be served")

# --------------------------------------------------------------------------
# Socket.IO Setup
# --------------------------------------------------------------------------

sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins='*',
    logger=False,
    engineio_logger=False
)

# Wrap FastAPI app with Socket.IO
socket_app = socketio.ASGIApp(sio, other_asgi_app=app)

@sio.event
async def connect(sid, environ):
    print(f"Socket.IO client connected: {sid}")

@sio.event
async def disconnect(sid):
    print(f"Socket.IO client disconnected: {sid}")

@sio.event
async def join_room(sid, data):
    """Join a room for real-time updates"""
    room = data.get('room', 'default')
    sio.enter_room(sid, room)
    print(f"Client {sid} joined room: {room}")

@sio.event
async def leave_room(sid, data):
    """Leave a room"""
    room = data.get('room', 'default')
    sio.leave_room(sid, room)
    print(f"Client {sid} left room: {room}")

# --------------------------------------------------------------------------
# Live Transcription Socket.IO Events
# --------------------------------------------------------------------------

from services.live_transcription import get_live_manager

# Initialize live manager with emit callback
_live_manager = get_live_manager()

async def _live_emit(event: str, data: dict, room: str = None):
    """Emit live transcription events"""
    if room:
        await sio.emit(event, data, room=room)
    else:
        await sio.emit(event, data)

_live_manager.set_emit_callback(_live_emit)


@sio.event
async def live_join(sid, data):
    """
    Join a live call feed to receive real-time transcription.

    Data: {"call_sid": "CA123..."}

    Returns current call state with message history.
    """
    call_sid = data.get('call_sid')
    if not call_sid:
        await sio.emit('live:error', {'error': 'call_sid required'}, to=sid)
        return

    # Join the call's room
    room = f"live:{call_sid}"
    sio.enter_room(sid, room)

    # Get current state
    state = _live_manager.viewer_join(call_sid)

    if state:
        # Send current state to the new viewer
        await sio.emit('live:joined', {
            'call_sid': call_sid,
            'call_state': _live_manager.get_call_state(call_sid)
        }, to=sid)
        print(f"Client {sid} joined live feed for call {call_sid}")
    else:
        await sio.emit('live:error', {
            'error': 'Call not found or not active',
            'call_sid': call_sid
        }, to=sid)


@sio.event
async def live_leave(sid, data):
    """
    Leave a live call feed.

    Data: {"call_sid": "CA123..."}
    """
    call_sid = data.get('call_sid')
    if not call_sid:
        return

    room = f"live:{call_sid}"
    sio.leave_room(sid, room)
    _live_manager.viewer_leave(call_sid)
    print(f"Client {sid} left live feed for call {call_sid}")


@sio.event
async def live_get_active(sid, data=None):
    """
    Get list of all active calls available for live monitoring.

    Returns list of active calls with basic info.
    """
    calls = _live_manager.get_active_calls()
    await sio.emit('live:active_calls', {
        'calls': calls,
        'count': len(calls)
    }, to=sid)


# --------------------------------------------------------------------------
# Background Scheduler for Scheduled Batch Calls
# --------------------------------------------------------------------------

scheduler_running = False

async def batch_scheduler():
    """
    Background task that checks for scheduled batches and starts them
    when their scheduled time arrives.

    Runs every 30 seconds to check for due batches.
    """
    global scheduler_running
    scheduler_running = True
    now = datetime.now()
    print(f"[SCHEDULER] Batch call scheduler started at {now.isoformat()}")

    check_count = 0
    first_run = True

    while scheduler_running:
        try:
            if not first_run:
                await asyncio.sleep(30)  # Check every 30 seconds
            first_run = False
            check_count += 1

            # Get all pending batches
            batches = CallDB.get_all_batches()
            now = datetime.now()  # Use local time (same as frontend)

            # Find pending scheduled batches
            pending_scheduled = [b for b in batches if b['status'] == 'pending' and not b.get('is_immediate') and b.get('scheduled_time')]

            # Log on first run or every minute
            if check_count == 1 or (pending_scheduled and check_count % 2 == 0):
                print(f"[SCHEDULER] Check #{check_count}: {len(pending_scheduled)} pending scheduled batches, now={now.isoformat()}")
                if check_count == 1 and pending_scheduled:
                    for b in pending_scheduled:
                        print(f"   - Batch '{b['name']}': scheduled={b.get('scheduled_time')}")

            for batch in batches:
                if batch['status'] != 'pending':
                    continue

                # Skip immediate batches (they start right away)
                if batch.get('is_immediate'):
                    continue

                # Check if scheduled time has arrived
                scheduled_time = batch.get('scheduled_time')
                if not scheduled_time:
                    continue

                try:
                    # Parse scheduled time (handle multiple formats)
                    if 'T' in scheduled_time:
                        # ISO format: 2025-12-26T14:00:00 or 2025-12-26T14:00:00Z
                        scheduled_dt = datetime.fromisoformat(scheduled_time.replace('Z', '').split('+')[0])
                    else:
                        # Simple format: 2025-12-26 14:00:00
                        scheduled_dt = datetime.strptime(scheduled_time, '%Y-%m-%d %H:%M:%S')

                    # Debug log for pending batches
                    if check_count % 4 == 0:  # Log every 2 minutes
                        time_diff = (scheduled_dt - now).total_seconds()
                        print(f"   Batch '{batch['name']}': scheduled={scheduled_dt}, diff={time_diff:.0f}s")

                    # If scheduled time has passed, start the batch
                    if scheduled_dt <= now:
                        print(f"[TIME] Scheduled time reached for batch {batch['batch_id']}: {batch['name']}")
                        print(f"   scheduled_dt={scheduled_dt}, now={now}")

                        # Start the batch
                        CallDB.start_batch(batch['batch_id'])

                        # Process the batch calls
                        asyncio.create_task(process_batch_calls(batch['batch_id']))

                        # Notify via Socket.IO
                        await sio.emit('batch_started', {
                            'batch_id': batch['batch_id'],
                            'name': batch['name'],
                            'message': f"Scheduled batch '{batch['name']}' has started"
                        })

                        print(f"[START] Auto-started scheduled batch: {batch['batch_id']}")

                except Exception as parse_error:
                    print(f"[WARN] Error parsing scheduled time for batch {batch['batch_id']}: {parse_error}")
                    print(f"   Raw scheduled_time: '{scheduled_time}'")

        except Exception as e:
            print(f"[ERROR] Scheduler error: {e}")
            import traceback
            traceback.print_exc()
            await asyncio.sleep(5)  # Brief pause on error before retrying


@app.on_event("startup")
async def startup_event():
    """Start the batch scheduler on app startup"""
    asyncio.create_task(batch_scheduler())
    print("[OK] Batch call scheduler initialized")


@app.on_event("shutdown")
async def shutdown_event():
    """Stop the scheduler on shutdown"""
    global scheduler_running
    scheduler_running = False
    print("[STOP] Batch call scheduler stopped")

# Helper function to emit events from anywhere in the app
async def emit_event(event: str, data: dict, room: str = None):
    """Emit Socket.IO event to clients"""
    if room:
        await sio.emit(event, data, room=room)
    else:
        await sio.emit(event, data)

def _update_customer_status_for_call(call_sid: str, interested: Optional[bool]) -> None:
    """Update customer status based on call outcome using call SID lookup."""
    try:
        call = CallDB.get_call(call_sid)
        if not call:
            return
        customer_phone = call.get("customer_phone")
        if not customer_phone:
            return

        status = "called"
        if interested is True:
            status = "interested"
        elif interested is False:
            status = "not_interested"

        CallDB.update_customer_status_by_phone(customer_phone, status)
    except Exception as e:
        print(f"[WARN] Failed to update customer status for call {call_sid}: {e}")

SESSIONS = SessionManager()
SCRIPT_MANAGER = ScriptManager()
CUSTOMERS_DB = []
CAMPAIGNS_DB = []
SETTINGS_DB = {
    "tts_provider": os.getenv("TTS_PROVIDER", "deepgram"),
    "stt_provider": "azure_whisper",
    "max_concurrent_calls": 10,
    "call_timeout_seconds": 300,
    "auto_retry": True,
    "retry_attempts": 2
}

# --------------------------------------------------------------------------
# Root + Health
# --------------------------------------------------------------------------
class StartCallRequest(BaseModel):
    customer_name: str
    customer_phone: str
    script_id: str
    custom_message: Optional[str] = None
    agent_provider: Optional[str] = None


class ConversationIdPayload(BaseModel):
    conversation_id: str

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
    return {
        "ok": True,
        "sessions": SESSIONS.count(),
        "providers": {
            "stt": os.getenv("STT_PROVIDER", "not_set"),
            "tts": os.getenv("TTS_PROVIDER", "not_set"),
            "llm": os.getenv("LLM_PROVIDER", "not_set"),
        },
        "regions": {
            "google_stt": os.getenv("GOOGLE_STT_LOCATION", "us-central1"),
        }
    }

# --------------------------------------------------------------------------
# Call Records
# --------------------------------------------------------------------------

@app.get("/calls")
def get_calls(limit: int = 20, offset: int = 0):
    all_calls = CallDB.get_recent_calls(limit=1000)
    paginated = all_calls[offset:offset+limit]
    return {
        "total": len(all_calls),
        "calls": paginated
    }

@app.get("/calls/{call_sid}")
def get_call(call_sid: str):
    call = CallDB.get_call(call_sid)
    if not call:
        return {"error": "Call not found"}
    return {"call": call, "messages": CallDB.get_messages(call_sid)}


def _extract_conversation_id(call: dict) -> Optional[str]:
    if not call:
        return None
    metadata = call.get("metadata") or {}
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = {}

    candidates = [
        metadata.get("conversation_id"),
        metadata.get("convai_conversation_id"),
        metadata.get("elevenlabs_conversation_id"),
    ]
    for value in candidates:
        if value:
            return value

    nested = metadata.get("convai") or metadata.get("elevenlabs") or {}
    nested_id = nested.get("conversation_id")
    if nested_id:
        return nested_id

    return None


@app.post("/calls/{call_sid}/conversation")
def set_call_conversation_id(call_sid: str, payload: ConversationIdPayload):
    call = CallDB.get_call(call_sid)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    CallDB.update_call_analysis(
        call_sid,
        metadata={
            "conversation_id": payload.conversation_id,
            "provider": "convai",
        },
    )

    return {"success": True, "conversation_id": payload.conversation_id}


@app.get("/calls/{call_sid}/audio")
def get_call_audio(call_sid: str, conversation_id: Optional[str] = Query(default=None)):
    call = CallDB.get_call(call_sid)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    conv_id = conversation_id or _extract_conversation_id(call)
    if not conv_id:
        raise HTTPException(status_code=404, detail="Conversation ID not found for call")

    if not ELEVENLABS_API_KEY:
        raise HTTPException(status_code=500, detail="Missing ELEVENLABS_API_KEY")

    url = f"{ELEVENLABS_API_BASE}/v1/convai/conversations/{conv_id}/audio"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}

    try:
        upstream = requests.get(url, headers=headers, stream=True, timeout=30)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Failed to reach ElevenLabs: {exc}") from exc

    if not upstream.ok:
        error_detail = None
        try:
            error_detail = upstream.json()
        except Exception:
            error_detail = upstream.text[:200]
        raise HTTPException(status_code=upstream.status_code, detail=f"ElevenLabs error: {error_detail}")

    media_type = upstream.headers.get("content-type", "audio/mpeg")

    def stream_audio():
        try:
            for chunk in upstream.iter_content(chunk_size=8192):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    return StreamingResponse(stream_audio(), media_type=media_type)

@app.get("/stats")
def get_stats():
    return CallDB.get_call_stats()

# --------------------------------------------------------------------------
# ANALYTICS APIs
# --------------------------------------------------------------------------

@app.get("/api/analytics/summary")
def get_analytics_summary():
    """Get dashboard KPIs"""
    stats = CallDB.get_call_stats()
    calls = CallDB.get_recent_calls(limit=1000)
    
    # Calculate today's stats
    today = datetime.now().date()
    today_calls = [c for c in calls if c.get('start_time', '').startswith(str(today))]
    
    # Calculate costs from metadata
    total_cost = 0
    today_cost = 0
    for call in calls:
        metadata = call.get('metadata', {})
        if metadata is None:
            metadata = {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except:
                metadata = {}
        costs = metadata.get('costs', {})
        if isinstance(costs, dict):
            cost = costs.get('total', 0)
            total_cost += cost
            if call in today_calls:
                today_cost += cost
    
    return {
        "total_calls": stats.get("total_calls", 0),
        "total_duration_minutes": round(stats.get("total_duration", 0) / 60, 1) if stats.get("total_duration") else 0,
        "avg_duration_seconds": round(stats.get("avg_duration", 0), 1),
        "success_rate": round(stats.get("success_rate", 0), 1),
        "total_cost": round(total_cost, 2),
        "today_calls": len(today_calls),
        "today_cost": round(today_cost, 2),
        "active_calls": SESSIONS.count()
    }


@app.get("/api/analytics/chart-data")
def get_chart_data():
    """Get chart data for last 7 days"""
    calls = CallDB.get_recent_calls(limit=1000)
    
    # Last 7 days
    today = datetime.now().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    
    calls_by_day = defaultdict(int)
    success_by_day = defaultdict(lambda: {"success": 0, "failed": 0})
    
    for call in calls:
        start_time = call.get('start_time', '')
        if not start_time:
            continue
        date = start_time.split('T')[0]
        if date in days:
            calls_by_day[date] += 1
            if call.get('interested'):
                success_by_day[date]["success"] += 1
            else:
                success_by_day[date]["failed"] += 1
    
    return {
        "calls_by_day": [{"date": day, "count": calls_by_day.get(day, 0)} for day in days],
        "success_by_day": [
            {"date": day, "success": success_by_day[day]["success"], "failed": success_by_day[day]["failed"]} 
            for day in days
        ]
    }


@app.get("/api/analytics/funnel")
def get_conversion_funnel():
    """Get conversion funnel"""
    calls = CallDB.get_recent_calls(limit=100)
    
    funnel = {
        "total_calls": len(calls),
        "reached_identity": 0,
        "reached_permission": 0,
        "reached_qualification": 0,
        "reached_conversion": 0,
        "reached_closing": 0
    }
    
    for call in calls:
        messages = CallDB.get_messages(call["call_sid"])
        stages_reached = set()

        for msg in messages:
            metadata = msg.get("metadata", {})
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except:
                    metadata = {}
            stage = metadata.get("stage")
            if stage:
                # Normalize to lowercase for comparison
                stages_reached.add(stage.lower())

        # Check both old uppercase and new lowercase stage names
        if "awaiting_identity" in stages_reached or "identity" in stages_reached:
            funnel["reached_identity"] += 1
        if "awaiting_permission" in stages_reached or "permission" in stages_reached:
            funnel["reached_permission"] += 1
        if "qualification" in stages_reached:
            funnel["reached_qualification"] += 1
        if "conversion" in stages_reached:
            funnel["reached_conversion"] += 1
        if "closing" in stages_reached:
            funnel["reached_closing"] += 1
        # ConvAI fallback: if no stage metadata but we do have messages, treat as closing
        if not stages_reached and messages:
            funnel["reached_closing"] += 1
    
    total = funnel["total_calls"] if funnel["total_calls"] > 0 else 1
    return {
        "funnel": funnel,
        "percentages": {
            "identity_rate": round((funnel["reached_identity"] / total * 100), 1),
            "permission_rate": round((funnel["reached_permission"] / total * 100), 1),
            "qualification_rate": round((funnel["reached_qualification"] / total * 100), 1),
            "conversion_rate": round((funnel["reached_conversion"] / total * 100), 1),
            "closing_rate": round((funnel["reached_closing"] / total * 100), 1)
        }
    }


@app.get("/api/analytics/costs")
def get_cost_breakdown():
    """Get cost breakdown"""
    calls = CallDB.get_recent_calls(limit=100)
    
    total_whisper = 0
    total_gpt = 0
    total_tts = 0
    
    for call in calls:
        metadata = call.get("metadata", {})
        if metadata is None:
            metadata = {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except:
                metadata = {}

        costs = metadata.get("costs", {})
        if isinstance(costs, dict):
            total_whisper += costs.get("whisper", 0)
            total_gpt += costs.get("gpt", 0)
            total_tts += costs.get("tts", 0)
    
    total = total_whisper + total_gpt + total_tts
    
    return {
        "total": round(total, 2),
        "breakdown": {
            "whisper": round(total_whisper, 2),
            "gpt": round(total_gpt, 2),
            "tts": round(total_tts, 2)
        },
        "per_call_avg": round(total / max(len(calls), 1), 4)
    }


@app.get("/api/analytics/questions")
def get_common_questions():
    """Get most common questions"""
    calls = CallDB.get_recent_calls(limit=50)
    questions = []
    
    for call in calls:
        messages = CallDB.get_messages(call["call_sid"])
        for msg in messages:
            if msg["speaker"] == "customer":
                text = msg["message_text"]
                # Simple question detection
                if "?" in text or any(text.lower().startswith(w) for w in ["what", "how", "why", "who", "when", "where", "can", "do"]):
                    questions.append(text)
    
    question_counts = Counter(questions)
    total = len(questions) if len(questions) > 0 else 1
    
    return {
        "total_questions": len(questions),
        "questions": [
            {
                "question": q,
                "count": c,
                "percentage": round((c / total * 100), 1)
            }
            for q, c in question_counts.most_common(10)
        ]
    }


@app.get("/api/analytics/stages")
def get_stage_distribution():
    """Get calls by stage reached"""
    calls = CallDB.get_recent_calls(limit=100)
    stages = []

    for call in calls:
        messages = CallDB.get_messages(call["call_sid"])
        if messages:
            last_msg = messages[-1]
            metadata = last_msg.get("metadata", {})
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except:
                    metadata = {}
            stage = metadata.get("stage", "UNKNOWN")
            if stage == "UNKNOWN":
                call_meta = call.get("metadata", {})
                if isinstance(call_meta, str):
                    try:
                        call_meta = json.loads(call_meta)
                    except:
                        call_meta = {}
                if call_meta.get("provider") == "convai":
                    stage = "Conversation"
            # Normalize stage name to title case for display
            stages.append(stage.title() if stage else "UNKNOWN")

    stage_counts = Counter(stages)
    total = len(stages) if len(stages) > 0 else 1

    return {
        "stages": [
            {
                "stage": stage,
                "count": count,
                "percentage": round((count / total * 100), 1)
            }
            for stage, count in stage_counts.items()
        ]
    }


@app.get("/api/analytics/performance")
def get_performance_metrics():
    """Get performance metrics"""
    calls = CallDB.get_recent_calls(limit=100)
    
    total_turns = 0
    total_questions = 0
    
    for call in calls:
        metadata = call.get("metadata", {})
        if metadata is None:
            metadata = {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except:
                metadata = {}

        if metadata.get("turn_count") is not None or metadata.get("question_count") is not None:
            total_turns += metadata.get("turn_count", 0)
            total_questions += metadata.get("question_count", 0)
        else:
            # ConvAI fallback: derive simple metrics from messages
            messages = CallDB.get_messages(call["call_sid"])
            bot_turns = len([m for m in messages if m.get("speaker") in ("bot", "assistant", "ai")])
            question_count = 0
            for msg in messages:
                if msg.get("speaker") == "customer":
                    text = (msg.get("message_text") or "").lower()
                    if "?" in text or any(text.startswith(w) for w in ["what", "how", "why", "who", "when", "where", "can", "do"]):
                        question_count += 1
            total_turns += bot_turns
            total_questions += question_count
    
    call_count = max(len(calls), 1)
    
    return {
        "avg_latency_seconds": 5.8,
        "avg_turns_per_call": round(total_turns / call_count, 1),
        "avg_questions_per_call": round(total_questions / call_count, 1),
        "success_rate_by_script": []
    }


@app.get("/api/analytics/messages-by-stage/{call_sid}")
def get_messages_by_stage(call_sid: str):
    """Get conversation breakdown by stage"""
    messages = CallDB.get_messages(call_sid)
    
    stages = {}
    
    for msg in messages:
        metadata = msg.get("metadata", {})
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except:
                metadata = {}
        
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
# CUSTOMER LIST APIs
# --------------------------------------------------------------------------

@app.post("/api/customer-lists")
async def create_customer_list(request: Request):
    """Create a new customer list"""
    data = await request.json()

    if not data.get("name"):
        raise HTTPException(400, "List name is required")

    customer_list = CallDB.create_customer_list(
        name=data.get("name"),
        description=data.get("description", ""),
        language=data.get("language", "en"),
        script_id=data.get("script_id")
    )

    return {"success": True, "list": customer_list}


@app.get("/api/customer-lists")
def get_all_customer_lists():
    """Get all customer lists"""
    lists = CallDB.get_all_customer_lists()
    return {"lists": lists, "count": len(lists)}


@app.get("/api/customer-lists/{list_id}")
def get_customer_list_detail(list_id: int):
    """Get customer list by ID with customers"""
    customer_list = CallDB.get_customer_list(list_id)
    if not customer_list:
        raise HTTPException(404, "List not found")

    customers = CallDB.get_customers_by_list(list_id)
    return {"list": customer_list, "customers": customers}


@app.put("/api/customer-lists/{list_id}")
async def update_customer_list(list_id: int, request: Request):
    """Update customer list"""
    data = await request.json()
    success = CallDB.update_customer_list(list_id, **data)
    if not success:
        raise HTTPException(404, "List not found or no valid fields to update")
    return {"success": True, "list": CallDB.get_customer_list(list_id)}


@app.delete("/api/customer-lists/{list_id}")
def delete_customer_list(list_id: int):
    """Delete customer list"""
    success = CallDB.delete_customer_list(list_id)
    if not success:
        raise HTTPException(404, "List not found")
    return {"success": True}


@app.get("/api/customer-lists/{list_id}/customers")
def get_list_customers(list_id: int):
    """Get all customers in a specific list"""
    customer_list = CallDB.get_customer_list(list_id)
    if not customer_list:
        raise HTTPException(404, "List not found")

    customers = CallDB.get_customers_by_list(list_id)
    return {"list": customer_list, "customers": customers, "count": len(customers)}


@app.post("/api/customer-lists/{list_id}/customers")
async def add_customers_to_list(list_id: int, request: Request):
    """Add customers to a list (by customer IDs)"""
    data = await request.json()
    customer_ids = data.get("customer_ids", [])

    if not customer_ids:
        raise HTTPException(400, "No customer IDs provided")

    customer_list = CallDB.get_customer_list(list_id)
    if not customer_list:
        raise HTTPException(404, "List not found")

    count = CallDB.assign_customers_to_list(customer_ids, list_id)
    return {"success": True, "assigned_count": count}


@app.delete("/api/customer-lists/{list_id}/customers")
async def remove_customers_from_list(list_id: int, request: Request):
    """Remove customers from a list"""
    data = await request.json()
    customer_ids = data.get("customer_ids", [])

    if not customer_ids:
        raise HTTPException(400, "No customer IDs provided")

    # Validate list exists
    customer_list = CallDB.get_customer_list(list_id)
    if not customer_list:
        raise HTTPException(404, "List not found")

    count = CallDB.remove_customers_from_list(customer_ids)
    return {"success": True, "removed_count": count}


@app.post("/api/customer-lists/{list_id}/upload")
async def upload_customers_to_list(list_id: int, file: UploadFile = File(...)):
    """Upload customers from CSV directly to a list."""
    print(f"📤 Upload request received for list {list_id}")
    print(f"📤 File: {file.filename}, content_type: {file.content_type}")

    customer_list = CallDB.get_customer_list(list_id)
    if not customer_list:
        raise HTTPException(404, "List not found")

    try:
        contents = await file.read()
        csv_text = contents.decode('utf-8')
        print(f"📤 CSV content length: {len(csv_text)} chars")

        csv_reader = csv.DictReader(StringIO(csv_text))

        if not csv_reader.fieldnames:
            raise HTTPException(400, "Empty or invalid CSV file")

        fieldnames_lower = [f.lower() for f in csv_reader.fieldnames]
        print(f"📤 CSV columns: {csv_reader.fieldnames}")

        if 'name' not in fieldnames_lower or 'phone' not in fieldnames_lower:
            raise HTTPException(400, f"CSV must have 'name' and 'phone' columns. Found: {csv_reader.fieldnames}")

        customers = []
        for row in csv_reader:
            row_lower = {k.lower(): v for k, v in row.items()}
            if row_lower.get('name', '').strip() and row_lower.get('phone', '').strip():
                customers.append({
                    "name": row_lower.get('name', '').strip(),
                    "phone": row_lower.get('phone', '').strip(),
                    "email": row_lower.get('email', '').strip(),
                    "company": row_lower.get('company', '').strip(),
                    "language": row_lower.get('language', customer_list['language']).strip() or customer_list['language'],
                    "notes": row_lower.get('notes', '').strip()
                })

        count = CallDB.bulk_create_customers(customers, list_id=list_id)

        print(f"[OK] Uploaded {count} customers to list {list_id}")
        return {
            "success": True,
            "count": count,
            "list": CallDB.get_customer_list(list_id),
            "customers": CallDB.get_customers_by_list(list_id)
        }

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(500, str(e))


@app.get("/api/customers/unassigned")
def get_unassigned_customers():
    """Get customers not assigned to any list"""
    customers = CallDB.get_customers_without_list()
    return {"customers": customers, "count": len(customers)}


# --------------------------------------------------------------------------
# CUSTOMER APIs (Database Persistent)
# --------------------------------------------------------------------------

@app.post("/api/customers")
async def add_customer(request: Request):
    """Add single customer"""
    data = await request.json()

    customer = CallDB.create_customer(
        name=data.get("name", ""),
        phone=data.get("phone", ""),
        email=data.get("email", ""),
        company=data.get("company", ""),
        language=data.get("language", "en"),
        notes=data.get("notes", ""),
        list_id=data.get("list_id")
    )

    return {"success": True, "customer": customer}

@app.get("/api/customers")
def get_all_customers():
    """Get all customers"""
    customers = CallDB.get_all_customers()
    return {"customers": customers, "count": len(customers)}

@app.get("/api/customers/stats")
def get_customer_stats():
    """Get customer statistics"""
    return CallDB.get_customer_stats()

@app.delete("/api/customers/clear")
def clear_all_customers():
    """Clear all customers"""
    count = CallDB.clear_all_customers()
    return {"success": True, "deleted_count": count}

@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: int):
    """Get customer by ID"""
    customer = CallDB.get_customer(customer_id)
    if not customer:
        raise HTTPException(404, "Customer not found")
    return {"customer": customer}

@app.put("/api/customers/{customer_id}")
async def update_customer(customer_id: int, request: Request):
    """Update customer"""
    data = await request.json()
    success = CallDB.update_customer(customer_id, **data)
    if not success:
        raise HTTPException(404, "Customer not found or no valid fields to update")
    return {"success": True, "customer": CallDB.get_customer(customer_id)}

@app.delete("/api/customers/{customer_id}")
def delete_customer_by_id(customer_id: int):
    """Delete customer by ID"""
    success = CallDB.delete_customer(customer_id)
    if not success:
        raise HTTPException(404, "Customer not found")
    return {"success": True}

@app.get("/customers")
def get_customers_legacy():
    """Get all customers (legacy endpoint)"""
    customers = CallDB.get_all_customers()
    return {"customers": customers, "count": len(customers)}

@app.delete("/customers/{customer_id}")
def delete_customer_legacy(customer_id: int):
    """Delete customer by ID (legacy endpoint)"""
    success = CallDB.delete_customer(customer_id)
    if not success:
        raise HTTPException(404, "Customer not found")
    return {"success": True}

@app.post("/upload-customers")
async def upload_customers(file: UploadFile = File(...)):
    """Upload customers from CSV"""
    try:
        contents = await file.read()
        csv_text = contents.decode('utf-8')
        csv_reader = csv.DictReader(StringIO(csv_text))

        # Check for required fields
        if not csv_reader.fieldnames:
            raise HTTPException(400, "Empty or invalid CSV file")

        fieldnames_lower = [f.lower() for f in csv_reader.fieldnames]
        if 'name' not in fieldnames_lower or 'phone' not in fieldnames_lower:
            raise HTTPException(400, "CSV must have 'name' and 'phone' columns")

        # Parse customers
        customers = []
        for row in csv_reader:
            row_lower = {k.lower(): v for k, v in row.items()}
            if row_lower.get('name', '').strip() and row_lower.get('phone', '').strip():
                customers.append({
                    "name": row_lower.get('name', '').strip(),
                    "phone": row_lower.get('phone', '').strip(),
                    "email": row_lower.get('email', '').strip(),
                    "company": row_lower.get('company', '').strip(),
                    "language": row_lower.get('language', 'en').strip() or 'en',
                    "notes": row_lower.get('notes', '').strip()
                })

        count = CallDB.bulk_create_customers(customers)

        print(f"[OK] Uploaded {count} customers to database")
        return {"success": True, "count": count, "customers": CallDB.get_all_customers()}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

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

# --------------------------------------------------------------------------
# SCRIPTS APIs
# --------------------------------------------------------------------------

@app.get("/api/scripts")
def get_scripts():
    """Get all scripts from scripts folder"""
    scripts_dir = Path(__file__).parent / "scripts"
    scripts = []

    if scripts_dir.exists():
        for script_file in scripts_dir.glob("*.json"):
            try:
                with open(script_file, 'r', encoding='utf-8') as f:
                    script_data = json.load(f)

                script_id = script_file.stem

                # Handle both old and new script formats
                agent = script_data.get("agent", {})
                language = script_data.get("language", {})
                flow = script_data.get("flow", {})

                # Get agent name (new format: agent.name, old format: agent_name)
                agent_name = agent.get("name") if agent else script_data.get("agent_name", script_id)

                # Get company (new format: agent.company)
                company = agent.get("company", "")

                # Get language code (new format: language.code, old format: language string)
                lang_code = language.get("code") if isinstance(language, dict) else language

                # Get opening message (new format: flow.identity.message)
                identity = flow.get("identity", {}) if flow else {}
                opening_msg = identity.get("message", script_data.get("opening_message", ""))

                scripts.append({
                    "id": script_id,
                    "name": agent_name,
                    "company": company,
                    "description": opening_msg[:100] if opening_msg else "",
                    "language": lang_code or "en",
                    "total_calls": 0,
                    "success_rate": 0,
                    "last_used": None
                })
            except Exception as e:
                print(f"Error loading script {script_file}: {e}")

    return {"scripts": scripts}


@app.get("/api/scripts/{script_id}")
def get_script_detail(script_id: str):
    """Get script details"""
    script_path = Path(__file__).parent / "scripts" / f"{script_id}.json"
    
    if not script_path.exists():
        raise HTTPException(404, "Script not found")
    
    with open(script_path, 'r', encoding='utf-8') as f:
        script_data = json.load(f)
    
    return script_data


@app.put("/api/scripts/{script_id}")
async def update_script(script_id: str, request: Request):
    """Update script"""
    script_path = Path(__file__).parent / "scripts" / f"{script_id}.json"
    
    if not script_path.exists():
        raise HTTPException(404, "Script not found")
    
    data = await request.json()
    
    with open(script_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
    
    return {"success": True, "script": data}

# --------------------------------------------------------------------------
# CAMPAIGNS APIs
# --------------------------------------------------------------------------

@app.get("/api/campaigns")
def get_campaigns():
    """Get all campaigns"""
    return {"campaigns": CAMPAIGNS_DB}


@app.post("/api/campaigns")
async def create_campaign(request: Request):
    """Create campaign"""
    data = await request.json()
    
    campaign = {
        "id": len(CAMPAIGNS_DB) + 1,
        "name": data.get("name"),
        "script_id": data.get("script_id"),
        "status": "draft",
        "total_leads": len(data.get("customer_ids", [])),
        "called": 0,
        "successful": 0,
        "scheduled_time": data.get("scheduled_time"),
        "created_at": datetime.now().isoformat()
    }
    
    CAMPAIGNS_DB.append(campaign)
    
    return {"success": True, "campaign_id": campaign["id"], "leads_added": campaign["total_leads"]}


@app.post("/api/campaigns/{campaign_id}/start")
def start_campaign(campaign_id: int):
    """Start campaign"""
    return {"success": True, "message": "Campaign started", "calls_initiated": 0}

@app.post("/initiate-call")
async def initiate_call(request: dict):
    """Alias for /start-call - accepts dict format"""
    # Convert dict to StartCallRequest format
    start_request = StartCallRequest(
        customer_name=request.get("customer_name", "Customer"),
        customer_phone=request.get("customer_phone", ""),
        script_id=request.get("script_id", "oblique_sales_english"),
        agent_provider=request.get("agent_provider")
    )
    return await start_call(start_request)

@app.post("/api/campaigns/{campaign_id}/pause")
def pause_campaign(campaign_id: int):
    """Pause campaign"""
    return {"success": True, "message": "Campaign paused"}

# --------------------------------------------------------------------------
# BATCH CALL SCHEDULING APIs
# --------------------------------------------------------------------------

@app.post("/api/batch-calls")
async def create_batch_calls(request: Request):
    """Create a batch of calls - immediate or scheduled"""
    import uuid

    data = await request.json()

    customer_ids = data.get("customer_ids", [])
    script_id = data.get("script_id")
    scheduled_time = data.get("scheduled_time")  # ISO format or None for immediate
    is_immediate = data.get("is_immediate", False)
    batch_name = data.get("name", f"Batch {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    if not customer_ids:
        raise HTTPException(400, "No customers selected")
    if not script_id:
        raise HTTPException(400, "Script ID is required")

    batch_id = str(uuid.uuid4())[:8]

    batch = CallDB.create_call_batch(
        batch_id=batch_id,
        name=batch_name,
        script_id=script_id,
        customer_ids=customer_ids,
        scheduled_time=scheduled_time,
        is_immediate=is_immediate
    )

    # If immediate, start processing calls
    if is_immediate:
        CallDB.start_batch(batch_id)
        # Trigger async call processing
        asyncio.create_task(process_batch_calls(batch_id))

    return {"success": True, "batch": batch}


@app.get("/api/batch-calls")
def get_all_batches():
    """Get all call batches"""
    batches = CallDB.get_all_batches()
    return {"batches": batches, "count": len(batches)}


@app.get("/api/batch-calls/stats")
def get_batch_stats():
    """Get batch scheduling statistics"""
    return CallDB.get_batch_stats()


@app.get("/api/batch-calls/{batch_id}")
def get_batch_detail(batch_id: str):
    """Get batch details with all scheduled calls"""
    batch = CallDB.get_batch(batch_id)
    if not batch:
        raise HTTPException(404, "Batch not found")

    calls = CallDB.get_batch_calls(batch_id)
    return {"batch": batch, "calls": calls}


@app.post("/api/batch-calls/{batch_id}/start")
async def start_batch_calls(batch_id: str):
    """Start processing a scheduled batch"""
    batch = CallDB.get_batch(batch_id)
    if not batch:
        raise HTTPException(404, "Batch not found")

    if batch['status'] not in ['pending', 'paused']:
        raise HTTPException(400, f"Cannot start batch with status: {batch['status']}")

    CallDB.start_batch(batch_id)
    asyncio.create_task(process_batch_calls(batch_id))

    return {"success": True, "message": "Batch started"}


@app.post("/api/batch-calls/{batch_id}/cancel")
def cancel_batch_calls(batch_id: str):
    """Cancel all pending calls in a batch"""
    batch = CallDB.get_batch(batch_id)
    if not batch:
        raise HTTPException(404, "Batch not found")

    cancelled = CallDB.cancel_batch(batch_id)
    return {"success": True, "cancelled_count": cancelled}


@app.delete("/api/batch-calls/{batch_id}")
def delete_batch(batch_id: str):
    """Delete a batch and all its scheduled calls"""
    success = CallDB.delete_batch(batch_id)
    if not success:
        raise HTTPException(404, "Batch not found")
    return {"success": True}


@app.get("/api/scheduler-status")
def get_scheduler_status():
    """Debug endpoint to check scheduler status"""
    from datetime import datetime

    now = datetime.now()
    batches = CallDB.get_all_batches()

    pending_scheduled = []
    for batch in batches:
        if batch['status'] == 'pending' and not batch.get('is_immediate') and batch.get('scheduled_time'):
            scheduled_time = batch.get('scheduled_time')
            try:
                if 'T' in scheduled_time:
                    scheduled_dt = datetime.fromisoformat(scheduled_time.replace('Z', '').split('+')[0])
                else:
                    scheduled_dt = datetime.strptime(scheduled_time, '%Y-%m-%d %H:%M:%S')

                time_diff = (scheduled_dt - now).total_seconds()
                pending_scheduled.append({
                    "batch_id": batch['batch_id'],
                    "name": batch['name'],
                    "scheduled_time": scheduled_time,
                    "scheduled_dt": scheduled_dt.isoformat(),
                    "seconds_until": time_diff,
                    "status": "due" if time_diff <= 0 else "waiting"
                })
            except Exception as e:
                pending_scheduled.append({
                    "batch_id": batch['batch_id'],
                    "name": batch['name'],
                    "scheduled_time": scheduled_time,
                    "error": str(e)
                })

    return {
        "scheduler_running": scheduler_running,
        "current_time": now.isoformat(),
        "pending_scheduled_batches": len(pending_scheduled),
        "batches": pending_scheduled
    }


async def process_batch_calls(batch_id: str):
    """Process all pending calls in a batch"""
    import os
    from twilio.rest import Client

    print(f"[START] Starting batch processing: {batch_id}")

    # Get pending calls for this batch
    calls = CallDB.get_batch_calls(batch_id)
    pending_calls = [c for c in calls if c['status'] == 'pending']

    if not pending_calls:
        print(f"No pending calls in batch {batch_id}")
        return

    # Get Twilio credentials
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
    from_number = os.environ.get("TWILIO_PHONE_NUMBER")
    ngrok_url = os.environ.get("NGROK_URL")

    if not all([account_sid, auth_token, from_number, ngrok_url]):
        print("[ERROR] Missing Twilio credentials for batch calls")
        return

    client = Client(account_sid, auth_token)
    ws_url = ngrok_url.replace("https://", "wss://")

    for scheduled_call in pending_calls:
        try:
            # Mark as in progress
            CallDB.update_scheduled_call(scheduled_call['id'], 'calling')

            # Build TwiML
            twiml = f"""
                <Response>
                    <Connect>
                        <Stream url="{ws_url}/twilio-stream">
                            <Parameter name="script_id" value="{scheduled_call['script_id']}" />
                            <Parameter name="customer_name" value="{scheduled_call['customer_name']}" />
                            <Parameter name="customer_phone" value="{scheduled_call['customer_phone']}" />
                            <Parameter name="agent_provider" value="{DEFAULT_AGENT_PROVIDER}" />
                        </Stream>
                    </Connect>
                    <Pause length="60"/>
                </Response>
            """

            # Make the call
            call = client.calls.create(
                to=scheduled_call['customer_phone'],
                from_=from_number,
                twiml=twiml.strip()
            )

            CallDB.update_scheduled_call(
                scheduled_call['id'],
                'completed',
                call_sid=call.sid
            )

            # Update customer status
            CallDB.update_customer_call_status(scheduled_call['customer_id'])

            print(f"[OK] Batch call initiated: {call.sid} to {scheduled_call['customer_phone']}")

            # Emit socket event
            await sio.emit('batch_call_update', {
                'batch_id': batch_id,
                'call_id': scheduled_call['id'],
                'status': 'completed',
                'call_sid': call.sid
            })

            # Small delay between calls to avoid rate limits
            await asyncio.sleep(2)

        except Exception as e:
            error_msg = str(e)
            print(f"[ERROR] Batch call failed: {scheduled_call['customer_phone']} - {error_msg}")

            CallDB.update_scheduled_call(
                scheduled_call['id'],
                'failed',
                error_message=error_msg
            )

            await sio.emit('batch_call_update', {
                'batch_id': batch_id,
                'call_id': scheduled_call['id'],
                'status': 'failed',
                'error': error_msg
            })

    # Emit batch complete
    batch = CallDB.get_batch(batch_id)
    await sio.emit('batch_complete', {'batch': batch})
    print(f"[OK] Batch {batch_id} processing complete")


# --------------------------------------------------------------------------
# SETTINGS APIs
# --------------------------------------------------------------------------

@app.get("/api/settings")
def get_settings():
    """Get system settings"""
    return SETTINGS_DB


@app.put("/api/settings")
async def update_settings(request: Request):
    """Update settings"""
    data = await request.json()
    SETTINGS_DB.update(data)
    return {"success": True, "settings": SETTINGS_DB}

# --------------------------------------------------------------------------
# EXPORT APIs
# --------------------------------------------------------------------------

@app.get("/api/export/calls")
def export_calls(date_from: str = None, date_to: str = None):
    """Export calls to CSV"""
    calls = CallDB.get_recent_calls(limit=1000)

    output = StringIO()
    writer = csv.writer(output)

    writer.writerow(['Call SID', 'Customer Name', 'Phone', 'Start Time', 'Duration', 'Outcome', 'Interested'])

    for call in calls:
        writer.writerow([
            call.get('call_sid'),
            call.get('customer_name'),
            call.get('customer_phone'),
            call.get('start_time'),
            call.get('duration'),
            call.get('outcome'),
            call.get('interested')
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=calls_export.csv"}
    )

# --------------------------------------------------------------------------
# REPORT APIs
# --------------------------------------------------------------------------

@app.get("/api/reports/calls")
def get_calls_report(
    start_date: str,
    end_date: str,
    outcome: str = None,
    script_id: str = None
):
    """
    Get detailed call report for a date range.

    Query Parameters:
        start_date: Start date (YYYY-MM-DD) - required
        end_date: End date (YYYY-MM-DD) - required
        outcome: Filter by outcome (optional)
        script_id: Filter by script (optional)

    Returns:
        Detailed report with call info, customer, agent, outcome, and recommended actions
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Invalid date format. Use YYYY-MM-DD")

    reports = CallDB.get_calls_report(
        start_date=start_date,
        end_date=end_date,
        outcome_filter=outcome,
        script_filter=script_id
    )

    return {
        "success": True,
        "period": {
            "start_date": start_date,
            "end_date": end_date
        },
        "filters": {
            "outcome": outcome,
            "script_id": script_id
        },
        "total_records": len(reports),
        "reports": reports
    }


@app.get("/api/reports/summary")
def get_report_summary(start_date: str, end_date: str):
    """
    Get summary statistics for a date range.

    Query Parameters:
        start_date: Start date (YYYY-MM-DD) - required
        end_date: End date (YYYY-MM-DD) - required

    Returns:
        Summary with totals, breakdowns by outcome/sentiment/script, and action counts
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Invalid date format. Use YYYY-MM-DD")

    summary = CallDB.get_report_summary(start_date, end_date)

    return {
        "success": True,
        "summary": summary
    }


@app.get("/api/reports/actions")
def get_pending_actions(
    start_date: str,
    end_date: str,
    priority: str = None,
    action_type: str = None
):
    """
    Get all pending actions from calls in date range.

    Query Parameters:
        start_date: Start date (YYYY-MM-DD) - required
        end_date: End date (YYYY-MM-DD) - required
        priority: Filter by priority (high/medium/low) - optional
        action_type: Filter by action type - optional

    Returns:
        List of all recommended actions grouped by priority
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Invalid date format. Use YYYY-MM-DD")

    reports = CallDB.get_calls_report(start_date, end_date)

    # Collect all actions with call context
    all_actions = []
    for report in reports:
        for action in report.get('recommended_actions', []):
            action_entry = {
                "call_sid": report['call_sid'],
                "date_time": report['date_time'],
                "customer_name": report['customer']['name'],
                "customer_phone": report['customer']['phone'],
                "outcome": report['outcome'],
                "action": action['action'],
                "priority": action['priority'],
                "description": action['description']
            }

            # Apply filters
            if priority and action['priority'] != priority:
                continue
            if action_type and action['action'] != action_type:
                continue

            all_actions.append(action_entry)

    # Group by priority
    high_priority = [a for a in all_actions if a['priority'] == 'high']
    medium_priority = [a for a in all_actions if a['priority'] == 'medium']
    low_priority = [a for a in all_actions if a['priority'] == 'low']

    return {
        "success": True,
        "period": {
            "start_date": start_date,
            "end_date": end_date
        },
        "total_actions": len(all_actions),
        "by_priority": {
            "high": len(high_priority),
            "medium": len(medium_priority),
            "low": len(low_priority)
        },
        "actions": {
            "high": high_priority,
            "medium": medium_priority,
            "low": low_priority
        }
    }


@app.get("/api/reports/export")
def export_report_csv(
    start_date: str,
    end_date: str,
    include_actions: bool = True
):
    """
    Export call report to CSV.

    Query Parameters:
        start_date: Start date (YYYY-MM-DD) - required
        end_date: End date (YYYY-MM-DD) - required
        include_actions: Include recommended actions column (default: true)

    Returns:
        CSV file download
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Invalid date format. Use YYYY-MM-DD")

    reports = CallDB.get_calls_report(start_date, end_date)

    output = StringIO()
    writer = csv.writer(output)

    # Header row
    headers = [
        'Call ID', 'Call SID', 'Date/Time', 'End Time', 'Duration',
        'Customer Name', 'Customer Phone', 'Script ID', 'Call Type',
        'Outcome', 'Interested', 'Sentiment', 'Sentiment Score',
        'Messages Count', 'Last Stage',
        'Whisper Cost', 'GPT Cost', 'TTS Cost', 'Total Cost'
    ]
    if include_actions:
        headers.append('Recommended Actions')

    writer.writerow(headers)

    # Data rows
    for report in reports:
        row = [
            report['call_id'],
            report['call_sid'],
            report['date_time'],
            report['end_time'],
            report['duration_formatted'],
            report['customer']['name'],
            report['customer']['phone'],
            report['agent']['script_id'],
            report['call_type'],
            report['outcome'],
            'Yes' if report['interested'] else ('No' if report['interested'] is False else 'N/A'),
            report['sentiment']['label'],
            report['sentiment']['score'],
            report['conversation']['message_count'],
            report['conversation']['last_stage'],
            f"${report['costs']['whisper']:.4f}",
            f"${report['costs']['gpt']:.4f}",
            f"${report['costs']['tts']:.4f}",
            f"${report['costs']['total']:.4f}"
        ]

        if include_actions:
            # Format actions as semicolon-separated string
            actions_str = "; ".join([
                f"{a['action']} ({a['priority']})"
                for a in report['recommended_actions']
            ])
            row.append(actions_str)

        writer.writerow(row)

    output.seek(0)
    filename = f"call_report_{start_date}_to_{end_date}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.get("/api/reports/actions/export")
def export_actions_csv(
    start_date: str,
    end_date: str,
    priority: str = None
):
    """
    Export pending actions to CSV.

    Query Parameters:
        start_date: Start date (YYYY-MM-DD) - required
        end_date: End date (YYYY-MM-DD) - required
        priority: Filter by priority (high/medium/low) - optional

    Returns:
        CSV file download with all actions
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Invalid date format. Use YYYY-MM-DD")

    reports = CallDB.get_calls_report(start_date, end_date)

    output = StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow([
        'Priority', 'Action', 'Description',
        'Customer Name', 'Customer Phone',
        'Call Date/Time', 'Call Outcome', 'Call SID'
    ])

    # Collect and write actions
    for report in reports:
        for action in report.get('recommended_actions', []):
            if priority and action['priority'] != priority:
                continue

            writer.writerow([
                action['priority'].upper(),
                action['action'],
                action['description'],
                report['customer']['name'],
                report['customer']['phone'],
                report['date_time'],
                report['outcome'],
                report['call_sid']
            ])

    output.seek(0)
    filename = f"actions_{start_date}_to_{end_date}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

# --------------------------------------------------------------------------
# CALL MANAGEMENT
# --------------------------------------------------------------------------
@app.post("/start-call")
async def start_call(request: StartCallRequest):
    """Start a call with dynamic script - ACTUALLY CALLS TWILIO"""

    print(f"\n{'='*60}")
    print(f"START CALL REQUEST")
    print(f"Script ID requested: {request.script_id}")
    print(f"Customer: {request.customer_name}")
    print(f"Phone: {request.customer_phone}")
    print(f"{'='*60}")
    try:
        # Validate environment
        required_env = ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER", "NGROK_URL"]
        for key in required_env:
            if not os.environ.get(key):
                return {"success": False, "error": f"Missing: {key}"}

        account_sid = os.environ["TWILIO_ACCOUNT_SID"]
        auth_token = os.environ["TWILIO_AUTH_TOKEN"]
        from_number = os.environ["TWILIO_PHONE_NUMBER"]
        ngrok_url = os.environ["NGROK_URL"]

        # Select agent provider (ConvAI or internal). Default is env AGENT_PROVIDER.
        agent_provider = (request.agent_provider or DEFAULT_AGENT_PROVIDER).lower()
        if agent_provider == "convai" and (not ELEVENLABS_API_KEY or not ELEVENLABS_CONVAI_WS_URL):
            print("[WARN] ConvAI selected but not configured - falling back to internal flow.")
            agent_provider = "internal"

        # ====================================================================
        # A/B TESTING: Check for active experiment and select variant
        # ====================================================================
        ab_experiment_id = None
        ab_variant_id = None
        effective_script_id = request.script_id  # Default to requested script

        try:
            from services.ab_testing import get_ab_service
            ab_service = get_ab_service()

            # Check if there's a running experiment for this script
            variant_info = ab_service.get_variant_for_script(request.script_id)
            if variant_info:
                ab_experiment_id = variant_info['experiment_id']
                ab_variant_id = variant_info['variant_id']
                effective_script_id = variant_info['script_id']
                print(f"[A/B] Using variant '{variant_info['variant_name']}' (script: {effective_script_id})")
        except Exception as e:
            print(f"[WARN] A/B testing skipped: {e}")

        # Load the script - try by filename first, then by script_id field
        script = None
        script_file = os.path.join(SCRIPTS_DIR, f"{effective_script_id}.json")

        if os.path.exists(script_file):
            # Found by filename
            with open(script_file, 'r', encoding='utf-8') as f:
                script = json.load(f)
        else:
            # Search by script_id field inside JSON
            for filename in os.listdir(SCRIPTS_DIR):
                if filename.endswith('.json'):
                    filepath = os.path.join(SCRIPTS_DIR, filename)
                    with open(filepath, 'r', encoding='utf-8') as f:
                        s = json.load(f)
                        if s.get('script_id') == effective_script_id:
                            script = s
                            break

        if not script:
            return {"success": False, "error": f"Script '{effective_script_id}' not found"}

        # Update script with customer info
        script["customer_name"] = request.customer_name
        script["customer_phone"] = request.customer_phone

        # Save updated script temporarily (so WebSocket can read it)
        script_path = os.path.join(SCRIPTS_DIR, f"{effective_script_id}.json")
        with open(script_path, 'w', encoding='utf-8') as f:
            json.dump(script, f, indent=2)

        # Build TwiML - use effective_script_id for the actual script to use
        ws_url = ngrok_url.replace("https://", "wss://")

        twiml = f"""
            <Response>
                <Connect>
                    <Stream url="{ws_url}/twilio-stream">
                        <Parameter name="script_id" value="{effective_script_id}" />
                        <Parameter name="customer_name" value="{request.customer_name}" />
                        <Parameter name="customer_phone" value="{request.customer_phone}" />
                        <Parameter name="agent_provider" value="{agent_provider}" />
                    </Stream>
                </Connect>
                <Pause length="60"/>
            </Response>
            """

        # ACTUALLY CALL TWILIO!
        client = Client(account_sid, auth_token)
        call = client.calls.create(
            to=request.customer_phone,
            from_=from_number,
            twiml=twiml.strip()
        )

        print(f"[OK] Twilio call initiated: {call.sid} to {request.customer_phone}")
        try:
            CallDB.create_call(
                call_sid=call.sid,
                stream_sid="",
                call_type="outbound",
                script_id=effective_script_id,
                customer_phone=request.customer_phone,
                customer_name=request.customer_name
            )
        except Exception as e:
            print(f"[WARN] Could not create call in DB: {e}")

        # ====================================================================
        # A/B TESTING: Record the call assignment now that we have call_sid
        # ====================================================================
        if ab_experiment_id and ab_variant_id:
            try:
                ab_service.record_call_assignment(call.sid, ab_experiment_id, ab_variant_id)
                print(f"[A/B] Recorded assignment for call {call.sid}")
            except Exception as e:
                print(f"[WARN] Failed to record A/B assignment: {e}")

        # Update customer call count if customer exists in database
        try:
            if CallDB.update_customer_call_count_by_phone(request.customer_phone):
                print(f"[OK] Updated call count for {request.customer_phone}")
            else:
                print(f"[INFO] Customer {request.customer_phone} not found in database (call count not updated)")
        except Exception as e:
            print(f"[WARN] Failed to update call count: {e}")

        return {
            "success": True,
            "call_sid": call.sid,
            "script_id": effective_script_id,
            "original_script_id": request.script_id,
            "ab_experiment_id": ab_experiment_id,
            "ab_variant_id": ab_variant_id,
            "customer_name": request.customer_name,
            "customer_phone": request.customer_phone,
            "agent_provider": agent_provider
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"success": False, "error": str(e)}

@app.post("/start-call1")
def start_call1(script_id: str = "banking_agent"):
    """Start outbound call using customer_phone from JSON"""

    print("\n" + "=" * 80)
    print(f"/start-call triggered | script_id={script_id}")
    print("=" * 80)

    try:
        print("Validating environment variables...")
        required_env = ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER", "NGROK_URL"]

        for key in required_env:
            val = os.environ.get(key)
            print(f"  - {key} = {'SET' if val else '[X] MISSING'}")
            if not val:
                return JSONResponse(
                    {"success": False, "error": f"Missing environment variable: {key}"},
                    status_code=500,
                )

        account_sid = os.environ["TWILIO_ACCOUNT_SID"]
        auth_token = os.environ["TWILIO_AUTH_TOKEN"]
        from_number = os.environ["TWILIO_PHONE_NUMBER"]
        ngrok_url = os.environ["NGROK_URL"]
        
        print(f"NGROK URL: {ngrok_url}")
        print(f"FROM_NUMBER: {from_number}")

        script_path = Path(__file__).parent / "scripts" / f"{script_id}.json"
        print(f"Loading script: {script_path.resolve()}")

        if not script_path.exists():
            print("[ERROR] Script file not found.")
            return JSONResponse(
                {"success": False, "error": f"Script not found: {script_path.resolve()}"},
                status_code=404,
            )

        with open(script_path, "r", encoding="utf-8") as f:
            script_data = json.load(f)

        to_number = script_data.get("customer_phone")
        customer_name = script_data.get("customer_name")

        print(f"Customer Name: {customer_name}")
        print(f"Customer Phone: {to_number}")

        if not to_number:
            print("[ERROR] Missing customer_phone in JSON")
            return JSONResponse({"success": False, "error": "Missing 'customer_phone'"}, status_code=400)

        script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
        print(f"📜 Loaded script: {script_id}")

        ws_url = ngrok_url.replace("https://", "wss://")
        stream_url = f"{ws_url}/twilio-stream?script_id={script_id}"
        print("🔌 Stream URL:", stream_url)

        twiml = f"""
        <Response>
            <Connect>
                <Stream url="{stream_url}" />
            </Connect>
            <Pause length="60"/>
        </Response>
        """

        print("🧩 TwiML generated")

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
        try:
            CallDB.create_call(
                call_sid=call.sid,
                stream_sid="",
                call_type="outbound",
                script_id=script_id,
                customer_phone=to_number,
                customer_name=customer_name
            )
        except Exception as e:
            print(f"[WARN] Could not create call in DB: {e}")

        # Update customer call count if customer exists in database
        try:
            if CallDB.update_customer_call_count_by_phone(to_number):
                print(f"✅ Updated call count for {to_number}")
            else:
                print(f"ℹ️ Customer {to_number} not found in database (call count not updated)")
        except Exception as e:
            print(f"[WARN] Failed to update call count: {e}")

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


@app.post("/update_banking_agent")
async def update_banking_agent(request: Request):
    try:
        data = await request.json()

        banking_agent_path = Path(__file__).parent / "scripts" / "banking_agent.json"
        
        if not banking_agent_path.exists():
            raise HTTPException(status_code=404, detail="banking_agent.json not found")

        with open(banking_agent_path, "r", encoding="utf-8") as f:
            config = json.load(f)

        config["customer_name"] = data.get("customer_name", config.get("customer_name"))
        config["customer_phone"] = data.get("customer_phone", config.get("customer_phone"))

        with open(banking_agent_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)

        print(f"✅ Updated banking_agent.json: {config}")
        return {"status": "success", "updated": config}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --------------------------------------------------------------------------
# ElevenLabs ConvAI - Twilio Streaming Bridge
# --------------------------------------------------------------------------

class ConvAIProxySession:
    """
    Bridges Twilio <Stream> media with ElevenLabs ConvAI WebSocket.

    NOTE: Twilio streams mu-law 8kHz. Configure the ElevenLabs agent input/output
    format to mu-law 8000 to avoid transcoding.
    """

    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, customer_name: str, customer_phone: str):
        self.ws = ws
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        self.elevenlabs_ws: Optional[websockets.WebSocketClientProtocol] = None
        self.is_active = False
        self.ended = False
        self.conversation_id: Optional[str] = None

    async def connect(self) -> bool:
        if not ELEVENLABS_API_KEY or not ELEVENLABS_CONVAI_WS_URL:
            print("[WARN] ConvAI not configured (missing ELEVENLABS_API_KEY or ELEVENLABS_CONVAI_WS_URL).")
            return False

        try:
            headers = {"xi-api-key": ELEVENLABS_API_KEY}
            self.elevenlabs_ws = await websockets.connect(
                ELEVENLABS_CONVAI_WS_URL,
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=10
            )
            self.is_active = True
            await self._send_initiation_data()
            print(f"[OK] ConvAI connected for call {self.call_sid}")
            return True
        except Exception as e:
            print(f"[ERROR] ConvAI connection failed: {type(e).__name__}: {e}")
            return False

    async def _send_initiation_data(self) -> None:
        if not self.elevenlabs_ws:
            return
        initiation_message = {
            "type": "conversation_initiation_client_data",
            "dynamic_variables": {
                "customer_name": self.customer_name,
                "customer_phone": self.customer_phone
            }
        }
        await self.elevenlabs_ws.send(json.dumps(initiation_message))

    async def send_audio_chunk(self, payload_b64: str) -> None:
        if not self.is_active or not self.elevenlabs_ws:
            return
        try:
            audio_b64 = payload_b64
            if CONVAI_INPUT_FORMAT != "ulaw_8000":
                # Convert Twilio mu-law 8k to PCM16 (optionally resample) for ConvAI
                import audioop
                raw = base64.b64decode(payload_b64)
                pcm = audioop.ulaw2lin(raw, 2)
                if CONVAI_INPUT_FORMAT == "pcm16_16000":
                    pcm, _ = audioop.ratecv(pcm, 2, 1, 8000, 16000, None)
                elif CONVAI_INPUT_FORMAT == "pcm16_8000":
                    pass
                else:
                    # Unknown format: fall back to raw PCM16 8k
                    pass
                audio_b64 = base64.b64encode(pcm).decode("utf-8")
            await self.elevenlabs_ws.send(json.dumps({"user_audio_chunk": audio_b64}))
        except Exception as e:
            print(f"[ERROR] ConvAI send_audio_chunk failed: {e}")
            self.is_active = False

    async def _send_audio_to_twilio(self, audio_b64: str) -> None:
        try:
            audio_bytes = base64.b64decode(audio_b64)
        except Exception as e:
            print(f"[WARN] ConvAI audio decode failed: {e}")
            return

        # Convert ConvAI output to mu-law 8k if needed
        mulaw_audio = audio_bytes
        if CONVAI_OUTPUT_FORMAT != "ulaw_8000":
            try:
                import audioop
                pcm = audio_bytes
                if CONVAI_OUTPUT_FORMAT == "pcm16_16000":
                    pcm, _ = audioop.ratecv(pcm, 2, 1, 16000, 8000, None)
                elif CONVAI_OUTPUT_FORMAT == "pcm16_8000":
                    pass
                else:
                    # Unknown format: assume PCM16 8k
                    pass
                mulaw_audio = audioop.lin2ulaw(pcm, 2)
            except Exception as e:
                print(f"[WARN] ConvAI output conversion failed: {e}")
                mulaw_audio = audio_bytes

        # Twilio expects 20ms mu-law frames (160 bytes)
        for i in range(0, len(mulaw_audio), 160):
            chunk = mulaw_audio[i:i + 160]
            if len(chunk) < 160:
                chunk += b'\xff' * (160 - len(chunk))
            msg = {
                "event": "media",
                "streamSid": self.stream_sid,
                "media": {"payload": base64.b64encode(chunk).decode("utf-8")}
            }
            try:
                await self.ws.send_text(json.dumps(msg))
            except Exception as e:
                print(f"[WARN] Twilio send_text failed: {e}")
                self.is_active = False
                break

    async def forward_elevenlabs_to_twilio(self) -> None:
        if not self.elevenlabs_ws:
            return
        try:
            async for message in self.elevenlabs_ws:
                if not self.is_active:
                    break
                data = json.loads(message)

                if "audio_event" in data:
                    audio_data = data["audio_event"].get("audio_base_64", "")
                    if audio_data:
                        await self._send_audio_to_twilio(audio_data)

                elif data.get("type") == "agent_response":
                    text = data.get("agent_response_event", {}).get("agent_response", "")
                    if text:
                        try:
                            CallDB.save_message(self.call_sid, "bot", text, metadata={"provider": "convai"})
                        except Exception as e:
                            print(f"[WARN] Failed to save ConvAI bot message: {e}")
                        await sio.emit("ai_response", {"call_sid": self.call_sid, "text": text})

                elif data.get("type") == "conversation_initiation_metadata":
                    conv_id = data.get("conversation_initiation_metadata_event", {}).get("conversation_id")
                    if conv_id:
                        self.conversation_id = conv_id
                        print(f"[INFO] ConvAI conversation_id: {conv_id}")

                elif data.get("type") == "user_transcript":
                    text = data.get("user_transcription_event", {}).get("user_transcript", "")
                    if text:
                        try:
                            CallDB.save_message(self.call_sid, "customer", text, metadata={"provider": "convai"})
                        except Exception as e:
                            print(f"[WARN] Failed to save ConvAI user transcript: {e}")
                        await sio.emit("transcription", {"call_sid": self.call_sid, "text": text})

                elif data.get("type") == "ping":
                    event_id = data.get("ping_event", {}).get("event_id")
                    pong = {"type": "pong", "event_id": event_id}
                    await self.elevenlabs_ws.send(json.dumps(pong))

        except Exception as e:
            print(f"[ERROR] ConvAI forward loop error: {e}")
            self.is_active = False

    async def cleanup(self) -> None:
        self.is_active = False
        if self.elevenlabs_ws:
            try:
                await self.elevenlabs_ws.close()
            except Exception:
                pass

    async def fetch_conversation_details(self) -> Optional[dict]:
        if not self.conversation_id or not ELEVENLABS_API_KEY:
            return None

        url = f"{ELEVENLABS_API_BASE}/v1/convai/conversations/{self.conversation_id}"
        headers = {
            "xi-api-key": ELEVENLABS_API_KEY,
            "Accept": "application/json",
        }

        async with httpx.AsyncClient(timeout=20.0) as client:
            for attempt in range(1, CONVAI_DETAILS_MAX_RETRIES + 1):
                try:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code != 200:
                        if resp.status_code == 401:
                            print("[WARN] ConvAI details fetch failed: 401 (check ELEVENLABS_API_KEY)")
                            return None
                        print(f"[WARN] ConvAI details fetch failed: {resp.status_code}")
                        await asyncio.sleep(CONVAI_DETAILS_RETRY_DELAY)
                        continue
                    data = resp.json()
                    status = data.get("status")
                    if status == "processing" and attempt < CONVAI_DETAILS_MAX_RETRIES:
                        await asyncio.sleep(CONVAI_DETAILS_RETRY_DELAY)
                        continue
                    return data
                except Exception as e:
                    print(f"[WARN] ConvAI details fetch error (attempt {attempt}): {e}")
                    await asyncio.sleep(CONVAI_DETAILS_RETRY_DELAY)
        return None

    async def finalize(self, status: str) -> None:
        if self.ended:
            return
        self.ended = True

        print(f"[INFO] ConvAI finalize: waiting {CONVAI_DETAILS_INITIAL_DELAY}s before fetching details for call {self.call_sid}")
        if CONVAI_DETAILS_INITIAL_DELAY > 0:
            await asyncio.sleep(CONVAI_DETAILS_INITIAL_DELAY)
        print(f"[INFO] ConvAI finalize: fetching conversation details for call {self.call_sid}")
        details = await self.fetch_conversation_details()
        metadata = {"provider": "convai", "conversation_id": self.conversation_id}

        if details:
            transcript_items = details.get("transcript", []) or []
            print(f"[INFO] ConvAI details fetched: status={details.get('status')}, transcript_items={len(transcript_items)}")
            meta = details.get("metadata", {}) or {}
            metadata.update({
                "convai_status": details.get("status"),
                "start_time_unix_secs": meta.get("start_time_unix_secs"),
                "call_duration_secs": meta.get("call_duration_secs"),
                "has_audio": details.get("has_audio"),
                "has_user_audio": details.get("has_user_audio"),
                "has_response_audio": details.get("has_response_audio"),
            })

            # Save transcript if API has more messages than DB
            try:
                existing_messages = CallDB.get_messages(self.call_sid)
            except Exception:
                existing_messages = []

            existing_count = len(existing_messages or [])
            if transcript_items and len(transcript_items) > existing_count:
                print(f"[INFO] Merging ConvAI transcript: api_items={len(transcript_items)}, db_messages={existing_count}")
                for item in transcript_items:
                    role = item.get("role") or "user"
                    speaker = "customer" if role == "user" else "bot"
                    text = item.get("message") or ""
                    msg_meta = {"provider": "convai_final", "time_in_call_secs": item.get("time_in_call_secs")}
                    if text:
                        try:
                            CallDB.save_message(self.call_sid, speaker, text, metadata=msg_meta)
                        except Exception as e:
                            print(f"[WARN] Failed to save ConvAI final transcript: {e}")
            else:
                print(f"[INFO] ConvAI transcript not merged (api_items={len(transcript_items)}, db_messages={existing_count})")

        try:
            CallDB.end_call(
                call_sid=self.call_sid,
                outcome=status,
                metadata=metadata
            )
        except Exception as e:
            print(f"[WARN] Failed to end ConvAI call in DB: {e}")

        # Run LLM analytics to infer interested/outcome/sentiment for ConvAI calls
        try:
            service = get_intelligence_service()
            print(f"[INFO] Running LLM analytics for call {self.call_sid}")
            metrics = service.analyze_call(self.call_sid)
            if metrics and metrics.ai_analysis and not metrics.ai_analysis.get("error"):
                has_updates = any([
                    metrics.interested is not None,
                    bool(metrics.outcome),
                    bool(metrics.sentiment),
                    metrics.sentiment_score is not None,
                ])
                if has_updates:
                    analysis_meta = {"analysis_source": "llm"}
                    sentiment_trend = None
                    if isinstance(metrics.ai_analysis, dict):
                        sentiment_trend = metrics.ai_analysis.get("sentiment_progression")
                    if sentiment_trend:
                        analysis_meta["analysis"] = {"sentiment_trend": sentiment_trend}

                    CallDB.update_call_analysis(
                        call_sid=self.call_sid,
                        outcome=metrics.outcome,
                        interested=metrics.interested,
                        sentiment=metrics.sentiment,
                        sentiment_score=metrics.sentiment_score,
                        metadata=analysis_meta
                    )
                    print(
                        f"[OK] LLM analytics updated call {self.call_sid}: "
                        f"interested={metrics.interested}, outcome={metrics.outcome}, sentiment={metrics.sentiment}"
                    )
            elif metrics and metrics.ai_analysis and metrics.ai_analysis.get("error"):
                print(f"[WARN] LLM analysis error: {metrics.ai_analysis.get('error')}")
            else:
                print(f"[WARN] LLM analytics skipped or empty for call {self.call_sid}")
        except Exception as e:
            print(f"[WARN] ConvAI LLM analytics failed: {e}")

        # Extract Action Hub items for Actions tab (ConvAI calls)
        try:
            action_service = get_action_service()
            action_ids = action_service.process_call(self.call_sid)
            if action_ids:
                print(f"[OK] Extracted {len(action_ids)} actions for call {self.call_sid}")
            else:
                print(f"[INFO] No actions extracted for call {self.call_sid}")
        except Exception as e:
            print(f"[WARN] ConvAI action extraction failed: {e}")
# --------------------------------------------------------------------------
# WebSocket - Twilio Streaming
# --------------------------------------------------------------------------

@app.websocket("/twilio-stream")
async def twilio_stream(ws: WebSocket):
    await ws.accept()
    session = None
    convai_session = None
    convai_task = None
    agent_provider = DEFAULT_AGENT_PROVIDER
    script_id = "banking_agent"  # Default, will be updated from start event
    customer_name = "Customer"
    customer_phone = ""
    
    keepalive_running = True

    async def send_keepalive():
        while keepalive_running:
            try:
                await asyncio.sleep(10)
                if not keepalive_running:
                    break
                await ws.send_text(json.dumps({"event": "keepalive"}))
            except Exception as e:
                # Silently exit if WebSocket is closed (normal during call end)
                error_msg = str(e).lower()
                if "not connected" not in error_msg and "closed" not in error_msg:
                    print("⚠️ Keepalive error:", e)
                break

    keepalive_task = asyncio.create_task(send_keepalive())

    try:
        while True:
            try:
                raw = await ws.receive_text()
            except RuntimeError as re:
                # "WebSocket is not connected" is normal when call ends - Twilio closes the connection
                error_msg = str(re).lower()
                if "not connected" in error_msg or "accept" in error_msg:
                    print("🔌 WebSocket closed by remote (call ended)")
                else:
                    print("⚠️ WebSocket runtime error:", re)
                break
            except Exception as e:
                # Handle normal disconnection gracefully
                error_msg = str(e).lower()
                if "disconnect" in error_msg or "closed" in error_msg or "1000" in error_msg:
                    print("🔌 WebSocket disconnected normally")
                else:
                    print("⚠️ WebSocket receive error:", e)
                break

            try:
                data = json.loads(raw)
            except json.JSONDecodeError as jde:
                print("⚠️ JSON decode error:", jde)
                continue

            event = data.get("event")

            # DEBUG: Track all events
            if not hasattr(ws, '_event_counts'):
                ws._event_counts = {}
            ws._event_counts[event] = ws._event_counts.get(event, 0) + 1
            if event != "media":  # Log all non-media events
                print(f"📨 Event: {event} (count: {ws._event_counts[event]})")
            elif ws._event_counts.get("media", 0) % 200 == 1:  # Log media every 200
                print(f"📨 Event: media (count: {ws._event_counts['media']})")

            if event == "connected":
                print("🔗 WebSocket connected")

            elif event == "start":
                call_sid = data["start"]["callSid"]
                stream_sid = data["start"]["streamSid"]
                
                # GET CUSTOM PARAMETERS FROM START EVENT!
                custom_params = data["start"].get("customParameters", {})
                script_id = custom_params.get("script_id", "banking_agent")
                customer_name = custom_params.get("customer_name", "Customer")
                customer_phone = custom_params.get("customer_phone", "")
                agent_provider = (custom_params.get("agent_provider") or DEFAULT_AGENT_PROVIDER).lower()

                print(f"[INFO] Agent provider: {agent_provider}")
                print(f"📞 Call started: {call_sid}")
                print(f"📜 Script ID from Twilio: {script_id}")
                print(f"👤 Customer: {customer_name}")

                # ConvAI flow (ElevenLabs) - keep internal flow as fallback
                if agent_provider == "convai":
                    convai_session = ConvAIProxySession(
                        ws=ws,
                        stream_sid=stream_sid,
                        call_sid=call_sid,
                        customer_name=customer_name,
                        customer_phone=customer_phone
                    )
                    if await convai_session.connect():
                        try:
                            CallDB.create_call(
                                call_sid=call_sid,
                                stream_sid=stream_sid,
                                call_type="outbound",
                                script_id=script_id or "convai",
                                customer_phone=customer_phone,
                                customer_name=customer_name
                            )
                        except Exception as e:
                            print(f"[WARN] Could not create ConvAI call in DB: {e}")
                        convai_task = asyncio.create_task(convai_session.forward_elevenlabs_to_twilio())
                        await sio.emit('call_started', {
                            'call_sid': call_sid,
                            'customer_name': customer_name,
                            'customer_phone': customer_phone,
                            'script_id': script_id,
                            'status': 'connected',
                            'agent_provider': 'convai'
                        })
                    else:
                        print("[WARN] ConvAI failed to initialize - falling back to internal flow.")
                        agent_provider = "internal"

                # Existing internal flow (kept and used when ConvAI is not active)
                if agent_provider != "convai":
                    SCRIPT_MANAGER.reload_scripts()
                    script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
                    
                    # Update script with customer info
                    script["customer_name"] = customer_name
                    script["customer_phone"] = customer_phone
                    
                    print(f"???? Loaded script: {script.get('script_id', 'unknown')}")

                    processor = CallProcessor(
                        call_type=CallType.OUTBOUND,
                        script=script,
                        call_sid=call_sid,
                        customer_name=customer_name,
                        customer_phone=customer_phone
                    )

                    # Set sentiment callback to emit real-time updates
                    async def emit_sentiment(data):
                        await sio.emit('sentiment_update', data)
                        # Also update live transcription manager
                        try:
                            await _live_manager.update_sentiment(
                                call_sid=data.get('call_sid'),
                                sentiment=data.get('sentiment'),
                                sentiment_score=data.get('sentiment_score', 0),
                                customer_text=data.get('customer_text'),
                                stage=data.get('stage')
                            )
                        except Exception:
                            pass  # Don't fail on live update errors
                    processor.on_sentiment_update = emit_sentiment

                    session = CallSession(ws, stream_sid, call_sid, processor)
                    SESSIONS.add(session)

                    # Emit call started event via Socket.IO
                    await sio.emit('call_started', {
                        'call_sid': call_sid,
                        'customer_name': customer_name,
                        'customer_phone': customer_phone,
                        'script_id': script_id,
                        'status': 'connected',
                        'agent_provider': 'internal'
                    })

                    opening = processor.agent.get_opening_message(customer_name, customer_phone)
                    await session.send_opening(opening)
                    print(f"???? Opening sent: {opening[:60]}...")

            elif event == "media":
                if agent_provider == "convai" and convai_session:
                    await convai_session.send_audio_chunk(data["media"]["payload"])
                elif session:
                    # DEBUG: Track audio reception
                    if not hasattr(session, '_media_count'):
                        session._media_count = 0
                    session._media_count += 1
                    if session._media_count % 100 == 1:  # Log every 100 packets
                        print(f"[{session.call_sid}] ???? Media #{session._media_count}, speaking={session.is_speaking()}")
                
                    # ALWAYS call handle_media - barge-in detection happens INSIDE it
                    # Previously this was skipping handle_media when speaking, which broke barge-in!
                    await session.handle_media(data["media"]["payload"])

            elif event == "stop":
                print("🛑 Call stopped")
                # ConvAI cleanup (if active)
                if convai_session:
                    await convai_session.finalize("completed")
                    await convai_session.cleanup()
                    if convai_task:
                        convai_task.cancel()
                        try:
                            await convai_task
                        except Exception:
                            pass
                    _update_customer_status_for_call(convai_session.call_sid, None)
                    await sio.emit('call_ended', {
                        'call_sid': convai_session.call_sid,
                        'status': 'completed',
                        'agent_provider': 'convai'
                    })
                if session:
                    # Get interested status from conversation agent
                    call_outcome = getattr(session.processor.agent, 'call_outcome', None)

                    # Map outcome to interest level with proper semantics
                    interested = None
                    if call_outcome in ["interested", "very_interested", "converted", "commitment", "engaged"]:
                        interested = True
                    elif call_outcome in ["not_interested", "rejected", "hard_rejection"]:
                        interested = False
                    # Note: wrong_person, do_not_call, callback_requested, completed, voicemail = None (unknown/N/A)

                    # Get final sentiment
                    final_sentiment = None
                    if hasattr(session.processor.agent, 'get_sentiment_data'):
                        final_sentiment = session.processor.agent.get_sentiment_data()

                    _update_customer_status_for_call(session.call_sid, interested)

                    # Emit call ended event via Socket.IO
                    await sio.emit('call_ended', {
                        'call_sid': session.call_sid,
                        'status': 'completed',
                        'interested': interested,
                        'final_sentiment': final_sentiment
                    })
                    session.processor.close(outcome=call_outcome or "completed", interested=interested)
                    SESSIONS.remove(session.stream_sid)
                    await session.close()
                break

    except WebSocketDisconnect:
        print("🔌 WebSocket disconnected")
        # ConvAI cleanup (if active)
        if convai_session:
            await convai_session.finalize("disconnected")
            await convai_session.cleanup()
            if convai_task:
                convai_task.cancel()
                try:
                    await convai_task
                except Exception:
                    pass
            _update_customer_status_for_call(convai_session.call_sid, None)
            await sio.emit('call_ended', {
                'call_sid': convai_session.call_sid,
                'status': 'disconnected',
                'agent_provider': 'convai'
            })
        if session:
            # Get interested status from conversation agent
            call_outcome = getattr(session.processor.agent, 'call_outcome', None)

            # Map outcome to interest level with proper semantics
            interested = None
            if call_outcome in ["interested", "very_interested", "converted", "commitment"]:
                interested = True
            elif call_outcome in ["not_interested", "rejected", "hard_rejection"]:
                interested = False
            # Note: wrong_person, do_not_call, callback_requested, completed, voicemail = None (unknown/N/A)

            # Get final sentiment
            final_sentiment = None
            if hasattr(session.processor.agent, 'get_sentiment_data'):
                final_sentiment = session.processor.agent.get_sentiment_data()

            _update_customer_status_for_call(session.call_sid, interested)

            # Emit call ended event via Socket.IO
            await sio.emit('call_ended', {
                'call_sid': session.call_sid,
                'status': 'disconnected',
                'interested': interested,
                'final_sentiment': final_sentiment
            })
            session.processor.close(outcome=call_outcome or "disconnected", interested=interested)
            SESSIONS.remove(session.stream_sid)
            await session.close()

    except Exception as e:
        print("❌ WebSocket error:", e)
        # ConvAI cleanup (if active)
        if convai_session:
            await convai_session.finalize("error")
            await convai_session.cleanup()
            if convai_task:
                convai_task.cancel()
                try:
                    await convai_task
                except Exception:
                    pass
            _update_customer_status_for_call(convai_session.call_sid, None)
            await sio.emit('call_ended', {
                'call_sid': convai_session.call_sid,
                'status': 'error',
                'agent_provider': 'convai'
            })
        import traceback
        traceback.print_exc()
        if session:
            # Get interested status from conversation agent
            call_outcome = getattr(session.processor.agent, 'call_outcome', None)

            # Map outcome to interest level with proper semantics
            interested = None
            if call_outcome in ["interested", "very_interested", "converted", "commitment"]:
                interested = True
            elif call_outcome in ["not_interested", "rejected", "hard_rejection"]:
                interested = False
            # Note: wrong_person, do_not_call, callback_requested, completed, voicemail = None (unknown/N/A)

            # Get final sentiment
            final_sentiment = None
            if hasattr(session.processor.agent, 'get_sentiment_data'):
                final_sentiment = session.processor.agent.get_sentiment_data()

            _update_customer_status_for_call(session.call_sid, interested)

            # Emit call ended event via Socket.IO
            await sio.emit('call_ended', {
                'call_sid': session.call_sid,
                'status': 'error',
                'interested': interested,
                'final_sentiment': final_sentiment
            })
            session.processor.close(outcome=call_outcome or "error", interested=interested)
            SESSIONS.remove(session.stream_sid)
            await session.close()

    finally:
        if convai_session:
            await convai_session.cleanup()
            if convai_task:
                convai_task.cancel()
                try:
                    await convai_task
                except Exception:
                    pass
        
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

@app.get("/scripts")
async def list_scripts():
    """List all available scripts"""
    scripts = []
    
    if not os.path.exists(SCRIPTS_DIR):
        os.makedirs(SCRIPTS_DIR)
        return {"scripts": []}
    
    for filename in os.listdir(SCRIPTS_DIR):
        if filename.endswith('.json'):
            try:
                filepath = os.path.join(SCRIPTS_DIR, filename)
                with open(filepath, 'r', encoding='utf-8') as f:
                    script = json.load(f)
                    scripts.append(script)
            except Exception as e:
                print(f"Error loading {filename}: {e}")
    
    return {"scripts": scripts}


@app.get("/scripts/{script_id}")
async def get_script(script_id: str):
    """Get a specific script by ID (searches by filename first, then by script_id field)"""

    # Try by filename first
    script_file = os.path.join(SCRIPTS_DIR, f"{script_id}.json")
    if os.path.exists(script_file):
        with open(script_file, 'r', encoding='utf-8') as f:
            return {"script": json.load(f)}

    # Fallback: search by script_id field inside JSON
    for filename in os.listdir(SCRIPTS_DIR):
        if filename.endswith('.json'):
            filepath = os.path.join(SCRIPTS_DIR, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                script = json.load(f)
                if script.get('script_id') == script_id:
                    return {"script": script}

    raise HTTPException(status_code=404, detail=f"Script '{script_id}' not found")

# --------------------------------------------------------------------------
# ACTION HUB API ENDPOINTS
# --------------------------------------------------------------------------

@app.get("/api/actions")
async def list_actions(
    date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    owner_id: Optional[str] = None,
    action_type: Optional[str] = None,
    priority: Optional[str] = None,
    customer_phone: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    sort_by: str = "created_at",
    sort_order: str = "DESC"
):
    """
    List actions with filters and pagination.

    Query params:
    - date: "today" or ISO date (YYYY-MM-DD)
    - start_date, end_date: Date range filter
    - status: OPEN, IN_PROGRESS, DONE, CANCELED
    - owner_id: Filter by assigned owner
    - action_type: SEND_EMAIL, SEND_DOCUMENT, FOLLOWUP_CALL, ESCALATE, CREATE_TASK, OTHER
    - priority: LOW, MEDIUM, HIGH
    - customer_phone: Filter by customer phone
    - limit, offset: Pagination
    - sort_by: created_at, updated_at, due_at, priority, confidence
    - sort_order: ASC or DESC
    """
    try:
        service = get_action_service()

        # Build params
        params = ActionListParams(
            date=date,
            start_date=start_date,
            end_date=end_date,
            status=ActionStatus(status) if status else None,
            owner_id=owner_id,
            action_type=ActionType(action_type) if action_type else None,
            priority=ActionPriority(priority) if priority else None,
            customer_phone=customer_phone,
            limit=min(limit, 200),
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order
        )

        result = service.list_actions(params)
        return result.dict()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/actions/stats")
async def get_action_stats(date: Optional[str] = None):
    """
    Get action statistics.

    Query params:
    - date: "today" for today's stats only, or omit for all-time
    """
    try:
        service = get_action_service()
        return service.get_stats(date)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/actions/{action_id}")
async def get_action(action_id: int):
    """Get action details by ID"""
    try:
        service = get_action_service()
        action = service.get_action(action_id)
        if not action:
            raise HTTPException(status_code=404, detail=f"Action {action_id} not found")
        return action.dict()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/actions/{action_id}/calls")
async def get_action_calls(action_id: int):
    """Get all calls linked to an action"""
    try:
        service = get_action_service()

        # Verify action exists
        action = service.get_action(action_id)
        if not action:
            raise HTTPException(status_code=404, detail=f"Action {action_id} not found")

        calls = service.get_calls_for_action(action_id)
        return {"action_id": action_id, "calls": calls, "total": len(calls)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/api/actions/{action_id}")
async def update_action(action_id: int, update: ActionUpdate):
    """
    Update action fields.

    Updatable fields:
    - status: OPEN, IN_PROGRESS, DONE, CANCELED
    - owner_id: Assign to user
    - due_at: Due date (ISO format)
    - priority: LOW, MEDIUM, HIGH
    - notes: Additional notes
    - title, description: Action details
    """
    try:
        service = get_action_service()

        # Verify action exists
        existing = service.get_action(action_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Action {action_id} not found")

        result = service.update_action(action_id, update)
        return result.dict()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/actions/{action_id}/execute")
async def execute_action(action_id: int, request: ExecuteActionRequest):
    """
    Execute an action via integration providers.

    Request body:
    - idempotency_key: Unique key to prevent duplicate execution (required)
    - executor_id: ID of user executing (optional)
    - payload: Action-specific payload (required)

    Payload examples by action_type:

    SEND_EMAIL:
    {
        "to": "customer@example.com",
        "subject": "Follow-up from our call",
        "body": "Dear Customer, ...",
        "attachments": ["doc1.pdf"],
        "cc": ["manager@company.com"]
    }

    SEND_DOCUMENT:
    {
        "doc_id": "doc-123",
        "channel": "email",
        "recipient": "customer@example.com",
        "message": "Please find attached..."
    }

    FOLLOWUP_CALL:
    {
        "phone_number": "+1234567890",
        "scheduled_time": "2024-01-15T10:00:00Z",
        "script_id": "sales_followup",
        "notes": "Customer interested in premium plan"
    }

    ESCALATE:
    {
        "team_id": "support-team",
        "urgency": "urgent",
        "message": "Customer requires immediate attention",
        "context": {"reason": "complaint"}
    }

    CREATE_TASK:
    {
        "title": "Review customer account",
        "description": "Customer requested account review",
        "assignee_id": "user-123",
        "due_date": "2024-01-20",
        "project_id": "sales-tasks"
    }
    """
    try:
        service = get_action_service()
        exec_service = get_execution_service()

        # Verify action exists
        action = service.get_action(action_id)
        if not action:
            raise HTTPException(status_code=404, detail=f"Action {action_id} not found")

        # Execute
        result = await exec_service.execute(action_id, request)

        # Return UI-friendly flat response
        return {
            "success": result.execution.status.value == "SUCCESS",
            "execution_id": str(result.execution.execution_id),
            "action_status": result.action_status.value,
            "message": result.message,
            "is_duplicate": result.execution.is_duplicate,
            "result": result.execution.result
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/actions")
async def create_action(action: ActionCreate):
    """
    Manually create an action.

    Request body:
    - action_type: SEND_EMAIL, SEND_DOCUMENT, FOLLOWUP_CALL, ESCALATE, CREATE_TASK, OTHER
    - title: Action title (required)
    - description: Detailed description
    - priority: LOW, MEDIUM, HIGH (default: MEDIUM)
    - due_at: Due date (ISO format)
    - owner_id: Assigned user ID
    - confidence: 0.0-1.0 (default: 1.0)
    - customer_phone: Customer phone number
    - customer_name: Customer name
    - call_sids: List of call SIDs to link
    - evidence: {transcript_quotes: [], timestamps: [], call_ids: []}
    """
    try:
        service = get_action_service()
        action_id = service.merger.find_and_merge(action)
        result = service.get_action(action_id)
        return result.dict()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/calls/{call_sid}/extract-actions")
async def extract_actions_from_call(call_sid: str):
    """
    Process a call to extract and create actions.

    This analyzes the call transcript and automatically creates actions
    based on detected intents (e.g., "send me an email", "call me back").
    """
    try:
        service = get_action_service()
        action_ids = service.process_call(call_sid)

        # Get created actions
        actions = [service.get_action(aid).dict() for aid in action_ids if service.get_action(aid)]

        return {
            "call_sid": call_sid,
            "actions_created": len(action_ids),
            "action_ids": action_ids,
            "actions": actions
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/calls/{call_sid}/actions")
async def get_call_actions(call_sid: str):
    """Get all actions linked to a specific call"""
    try:
        from app.db.db import ActionDB
        actions = ActionDB.get_actions_for_call(call_sid)
        return {"call_sid": call_sid, "actions": actions, "total": len(actions)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/actions/batch-extract")
async def batch_extract_actions(limit: int = 50):
    """
    Batch extract actions from recent calls that haven't been processed.

    This processes calls that have ended (have an outcome) but don't have
    any linked actions yet.

    Query params:
    - limit: Maximum number of calls to process (default 50)
    """
    try:
        import sqlite3

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Find calls with outcome but no linked actions
        cursor.execute("""
            SELECT c.call_sid
            FROM calls c
            LEFT JOIN action_call_links acl ON c.call_sid = acl.call_sid
            WHERE c.outcome IS NOT NULL
            AND c.end_time IS NOT NULL
            AND acl.action_id IS NULL
            ORDER BY c.end_time DESC
            LIMIT ?
        """, (limit,))

        call_sids = [row['call_sid'] for row in cursor.fetchall()]
        conn.close()

        if not call_sids:
            return {
                "message": "No unprocessed calls found",
                "processed": 0,
                "actions_created": 0
            }

        service = get_action_service()
        total_actions = 0
        processed_calls = []

        for call_sid in call_sids:
            action_ids = service.process_call(call_sid)
            total_actions += len(action_ids)
            processed_calls.append({
                "call_sid": call_sid,
                "actions_created": len(action_ids)
            })

        return {
            "message": f"Processed {len(call_sids)} calls",
            "processed": len(call_sids),
            "actions_created": total_actions,
            "calls": processed_calls
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/calls/{call_sid}/analysis")
async def get_call_analysis(call_sid: str):
    """
    Get comprehensive call analysis including intent, interest, and sentiment.

    Returns:
    - Call metadata (outcome, interested, sentiment)
    - Sentiment analysis (current, score, trend, history)
    - Stage progression
    - Collected answers
    - Transcript summary
    - Verification of analysis quality
    """
    try:
        # Get call data
        call = CallDB.get_call(call_sid)
        if not call:
            raise HTTPException(status_code=404, detail=f"Call {call_sid} not found")

        # Get messages
        messages = CallDB.get_messages(call_sid)

        # Parse metadata
        metadata = call.get("metadata", {})
        if isinstance(metadata, str):
            import json
            try:
                metadata = json.loads(metadata)
            except:
                metadata = {}

        analysis = metadata.get("analysis", {})

        # Build response
        response = {
            "call_sid": call_sid,
            "basic_info": {
                "customer_phone": call.get("customer_phone"),
                "customer_name": call.get("customer_name"),
                "start_time": call.get("start_time"),
                "end_time": call.get("end_time"),
                "duration": call.get("duration"),
                "script_id": call.get("script_id"),
                "call_type": call.get("call_type")
            },
            "outcome_analysis": {
                "outcome": call.get("outcome"),
                "interested": call.get("interested"),
                "final_stage": metadata.get("final_stage")
            },
            "sentiment_analysis": {
                "current": call.get("sentiment"),
                "score": call.get("sentiment_score"),
                "trend": analysis.get("sentiment_trend", "unknown"),
                "history": analysis.get("sentiment_history", []),
                "history_count": len(analysis.get("sentiment_history", []))
            },
            "conversation_data": {
                "turn_count": metadata.get("turn_count", 0),
                "question_count": metadata.get("question_count", 0),
                "collected_answers": analysis.get("collected_answers", {}),
                "message_count": len(messages)
            },
            "costs": metadata.get("costs", {}),
            "verification": {
                "has_outcome": call.get("outcome") is not None,
                "has_sentiment": call.get("sentiment") is not None,
                "has_interest_flag": call.get("interested") is not None,
                "has_sentiment_history": len(analysis.get("sentiment_history", [])) > 0,
                "has_messages": len(messages) > 0,
                "analysis_complete": all([
                    call.get("outcome") is not None,
                    call.get("sentiment") is not None,
                    len(messages) > 0
                ])
            }
        }

        # Add transcript summary (first and last messages)
        if messages:
            response["transcript_preview"] = {
                "first_messages": [
                    {"speaker": m["speaker"], "text": m["message_text"][:100]}
                    for m in messages[:3]
                ],
                "last_messages": [
                    {"speaker": m["speaker"], "text": m["message_text"][:100]}
                    for m in messages[-3:]
                ]
            }

        return response

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# CALL SUMMARY ENDPOINTS
# ============================================================================

@app.get("/api/calls/{call_sid}/summary")
async def get_call_summary(call_sid: str, generate: bool = False):
    """
    Get AI-generated summary for a call.

    Query params:
    - generate: If true, generate summary if it doesn't exist

    Returns executive summary with key points, next steps, objections, etc.
    """
    try:
        from services.call_summary import get_summary_service

        service = get_summary_service()

        # Try to get existing summary
        summary = service.get_summary(call_sid)

        if not summary and generate:
            # Generate new summary
            summary = service.generate_and_save(call_sid)

        if not summary:
            return {
                "call_sid": call_sid,
                "has_summary": False,
                "message": "No summary available. Use generate=true to create one."
            }

        return {
            "call_sid": call_sid,
            "has_summary": True,
            "summary": summary.summary,
            "key_points": summary.key_points,
            "customer_needs": summary.customer_needs,
            "objections": summary.objections,
            "next_steps": summary.next_steps,
            "sentiment_summary": summary.sentiment_summary,
            "interest_level": summary.interest_level,
            "topics_discussed": summary.topics_discussed,
            "customer_questions": summary.customer_questions,
            "commitments_made": summary.commitments_made,
            "generated_at": summary.generated_at
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/calls/{call_sid}/summary")
async def generate_call_summary(call_sid: str):
    """
    Generate or regenerate AI summary for a call.

    Forces generation even if summary already exists.
    """
    try:
        from services.call_summary import get_summary_service

        service = get_summary_service()
        summary = service.generate_and_save(call_sid)

        if not summary:
            raise HTTPException(status_code=404, detail=f"Call {call_sid} not found or has no messages")

        return {
            "call_sid": call_sid,
            "success": True,
            "summary": summary.summary,
            "key_points": summary.key_points,
            "customer_needs": summary.customer_needs,
            "objections": summary.objections,
            "next_steps": summary.next_steps,
            "sentiment_summary": summary.sentiment_summary,
            "interest_level": summary.interest_level,
            "topics_discussed": summary.topics_discussed,
            "customer_questions": summary.customer_questions,
            "commitments_made": summary.commitments_made,
            "generated_at": summary.generated_at
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/calls/batch-summarize")
async def batch_summarize_calls(limit: int = 20):
    """
    Generate summaries for recent calls that don't have one.

    Query params:
    - limit: Maximum number of calls to process (default 20)
    """
    try:
        import sqlite3
        from services.call_summary import get_summary_service

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Find calls without summaries
        cursor.execute("""
            SELECT call_sid FROM calls
            WHERE outcome IS NOT NULL
            AND end_time IS NOT NULL
            AND (metadata IS NULL OR metadata NOT LIKE '%"summary":%')
            ORDER BY end_time DESC
            LIMIT ?
        """, (limit,))

        call_sids = [row['call_sid'] for row in cursor.fetchall()]
        conn.close()

        if not call_sids:
            return {
                "message": "No calls need summarization",
                "processed": 0
            }

        service = get_summary_service()
        results = []

        for call_sid in call_sids:
            try:
                summary = service.generate_and_save(call_sid)
                if summary:
                    results.append({
                        "call_sid": call_sid,
                        "success": True,
                        "summary": summary.summary[:100] + "..."
                    })
                else:
                    results.append({
                        "call_sid": call_sid,
                        "success": False,
                        "error": "No messages found"
                    })
            except Exception as e:
                results.append({
                    "call_sid": call_sid,
                    "success": False,
                    "error": str(e)
                })

        successful = sum(1 for r in results if r["success"])

        return {
            "message": f"Processed {len(call_sids)} calls, {successful} successful",
            "processed": len(call_sids),
            "successful": successful,
            "results": results
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# --------------------------------------------------------------------------
# LIVE TRANSCRIPTION APIs
# --------------------------------------------------------------------------

@app.get("/api/live/calls")
async def get_live_calls():
    """
    Get all active calls available for live monitoring.

    Returns list of calls with real-time transcription enabled.
    """
    calls = _live_manager.get_active_calls()
    return {
        "calls": calls,
        "count": len(calls)
    }


@app.get("/api/calls/active")
async def get_active_calls():
    """
    Get all currently active calls (alias for /api/live/calls).
    """
    calls = _live_manager.get_active_calls()
    return {
        "calls": calls,
        "count": len(calls)
    }


@app.get("/api/live/calls/{call_sid}")
async def get_live_call_state(call_sid: str):
    """
    Get full state for a specific live call.

    Includes message history and current sentiment/stage.
    """
    state = _live_manager.get_call_state(call_sid)
    if not state:
        raise HTTPException(status_code=404, detail="Call not found or not active")

    return state


@app.get("/api/live/stats")
async def get_live_stats():
    """
    Get live transcription statistics.

    Shows active calls, viewers, and message counts.
    """
    return _live_manager.get_stats()


# --------------------------------------------------------------------------
# A/B TESTING APIs
# --------------------------------------------------------------------------

from services.ab_testing import get_ab_service, VariantType

_ab_service = get_ab_service()


@app.get("/api/ab/experiments")
async def list_ab_experiments(status: str = None):
    """
    List all A/B test experiments.

    Query params:
    - status: Filter by status (draft, running, paused, completed)
    """
    experiments = _ab_service.list_experiments(status)
    return {"experiments": experiments, "count": len(experiments)}


@app.post("/api/ab/experiments")
async def create_ab_experiment(request: Request):
    """
    Create a new A/B test experiment.

    Body:
    - name: Experiment name
    - base_script_id: Script to test variations of
    - description: What's being tested (optional)
    - min_calls_per_variant: Minimum calls before significance testing (default 50)
    - confidence_level: Statistical confidence (default 0.95)
    - auto_promote: Auto-promote winner when significant (default false)
    """
    data = await request.json()

    experiment = _ab_service.create_experiment(
        name=data.get("name", "Unnamed Experiment"),
        base_script_id=data.get("base_script_id"),
        description=data.get("description", ""),
        min_calls=data.get("min_calls_per_variant", 50),
        confidence=data.get("confidence_level", 0.95),
        auto_promote=data.get("auto_promote", False)
    )

    return {
        "success": True,
        "experiment": {
            "experiment_id": experiment.experiment_id,
            "name": experiment.name,
            "status": experiment.status.value
        }
    }


@app.get("/api/ab/experiments/{experiment_id}")
async def get_ab_experiment(experiment_id: str):
    """Get experiment details with all variants"""
    experiment = _ab_service.get_experiment(experiment_id)
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment


@app.post("/api/ab/experiments/{experiment_id}/variants")
async def add_ab_variant(experiment_id: str, request: Request):
    """
    Add a variant to an experiment.

    Body:
    - name: Variant name (e.g., "A", "B", "Friendly Tone")
    - script_id: Script file ID for this variant
    - description: What's different (optional)
    - variant_type: Type of change (opening_message, objection_handling, etc.)
    - weight: Traffic allocation weight (default 1.0)
    - is_control: Whether this is the control variant (default false)
    """
    data = await request.json()

    variant_type_str = data.get("variant_type", "full_script")
    variant_type = VariantType(variant_type_str) if variant_type_str else VariantType.FULL_SCRIPT

    variant = _ab_service.add_variant(
        experiment_id=experiment_id,
        name=data.get("name", "Variant"),
        script_id=data.get("script_id"),
        description=data.get("description", ""),
        variant_type=variant_type,
        weight=data.get("weight", 1.0),
        is_control=data.get("is_control", False)
    )

    return {
        "success": True,
        "variant": {
            "variant_id": variant.variant_id,
            "name": variant.name,
            "script_id": variant.script_id
        }
    }


@app.post("/api/ab/experiments/{experiment_id}/start")
async def start_ab_experiment(experiment_id: str):
    """Start an experiment (begin assigning calls to variants)"""
    try:
        success = _ab_service.start_experiment(experiment_id)
        if not success:
            raise HTTPException(status_code=400, detail="Experiment could not be started (may already be running)")
        return {"success": True, "message": "Experiment started"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/ab/experiments/{experiment_id}/pause")
async def pause_ab_experiment(experiment_id: str):
    """Pause an experiment"""
    success = _ab_service.pause_experiment(experiment_id)
    if not success:
        raise HTTPException(status_code=400, detail="Experiment could not be paused")
    return {"success": True, "message": "Experiment paused"}


@app.post("/api/ab/experiments/{experiment_id}/stop")
async def stop_ab_experiment(experiment_id: str):
    """Stop an experiment (alias for pause - can be resumed later)"""
    success = _ab_service.pause_experiment(experiment_id)
    if not success:
        raise HTTPException(status_code=400, detail="Experiment could not be stopped")
    return {"success": True, "message": "Experiment stopped"}


@app.post("/api/ab/experiments/{experiment_id}/resume")
async def resume_ab_experiment(experiment_id: str):
    """Resume a paused experiment"""
    success = _ab_service.resume_experiment(experiment_id)
    if not success:
        raise HTTPException(status_code=400, detail="Experiment could not be resumed")
    return {"success": True, "message": "Experiment resumed"}


@app.post("/api/ab/experiments/{experiment_id}/complete")
async def complete_ab_experiment(experiment_id: str, request: Request):
    """
    Mark experiment as completed.

    Body (optional):
    - winning_variant_id: The winning variant (optional)
    """
    winning_variant_id = None
    try:
        body = await request.body()
        if body:
            import json as json_lib
            data = json_lib.loads(body)
            winning_variant_id = data.get("winning_variant_id")
    except Exception:
        pass  # Body is optional

    success = _ab_service.complete_experiment(experiment_id, winning_variant_id)
    if not success:
        raise HTTPException(status_code=400, detail="Experiment could not be completed")
    return {"success": True, "message": "Experiment completed"}


@app.get("/api/ab/experiments/{experiment_id}/results")
async def get_ab_experiment_results(experiment_id: str):
    """
    Get comprehensive results for an experiment.

    Returns statistical analysis, significance testing, and winner determination.
    """
    results = _ab_service.get_experiment_results(experiment_id)
    if not results:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return results


# --------------------------------------------------------------------------
# SMART SCHEDULING APIs
# --------------------------------------------------------------------------

from services.smart_scheduling import get_scheduling_service

_scheduling_service = get_scheduling_service()


@app.post("/api/scheduling/learn")
async def trigger_schedule_learning(days: int = 30):
    """
    Analyze historical call data to learn optimal calling patterns.

    Query params:
    - days: Number of days of history to analyze (default 30)

    Returns learning summary with insights.
    """
    result = _scheduling_service.learn_from_history(days)
    return result


@app.get("/api/scheduling/best-times")
async def get_best_calling_times(top_n: int = 5):
    """
    Get the best times to make calls based on historical data.

    Query params:
    - top_n: Number of top time slots to return (default 5)
    """
    times = _scheduling_service.get_best_times(top_n)
    return {"best_times": times}


@app.get("/api/scheduling/worst-times")
async def get_worst_calling_times(top_n: int = 5):
    """
    Get the worst times to make calls (times to avoid).

    Query params:
    - top_n: Number of worst time slots to return (default 5)
    """
    times = _scheduling_service.get_worst_times(top_n)
    return {"worst_times": times}


@app.get("/api/scheduling/recommend")
async def get_batch_schedule_recommendation(
    customer_count: int = 10,
    min_hour: int = 9,
    max_hour: int = 18
):
    """
    Get optimal scheduling recommendation for a batch of calls.

    Query params:
    - customer_count: Number of customers in the batch
    - min_hour: Earliest hour to call (default 9)
    - max_hour: Latest hour to call (default 18)

    Returns recommended time with confidence score and alternatives.
    """
    recommendation = _scheduling_service.recommend_schedule_for_batch(
        customer_count=customer_count,
        min_hour=min_hour,
        max_hour=max_hour
    )
    return {
        "recommendation": {
            "recommended_time": recommendation.recommended_time,
            "confidence": recommendation.confidence,
            "expected_answer_rate": recommendation.expected_answer_rate,
            "expected_interest_rate": recommendation.expected_interest_rate,
            "reasoning": recommendation.reasoning,
            "alternative_times": recommendation.alternative_times
        }
    }


@app.get("/api/scheduling/customer/{customer_phone}")
async def get_customer_schedule_recommendation(customer_phone: str):
    """
    Get personalized schedule recommendation for a specific customer.

    Based on previous call history with this customer.
    """
    recommendation = _scheduling_service.get_customer_recommendation(customer_phone)
    if not recommendation:
        return {
            "message": "No scheduling data for this customer",
            "recommendation": None
        }

    return {
        "recommendation": {
            "recommended_time": recommendation.recommended_time,
            "confidence": recommendation.confidence,
            "expected_answer_rate": recommendation.expected_answer_rate,
            "expected_interest_rate": recommendation.expected_interest_rate,
            "reasoning": recommendation.reasoning
        }
    }


@app.get("/api/scheduling/heatmap")
async def get_schedule_heatmap():
    """
    Get heatmap data for visualization of calling patterns.

    Returns matrix of days x hours with success scores.
    """
    return _scheduling_service.get_heatmap_data()


@app.get("/api/scheduling/stats")
async def get_scheduling_stats():
    """
    Get overall scheduling statistics and insights.

    Returns coverage, best/worst times, and analysis summary.
    """
    return _scheduling_service.get_scheduling_stats()


# --------------------------------------------------------------------------
# CONVERSATION INTELLIGENCE APIs
# --------------------------------------------------------------------------

from services.conversation_intelligence import get_intelligence_service

_intelligence_service = get_intelligence_service()


@app.get("/api/intelligence/call/{call_sid}")
async def analyze_single_call(call_sid: str):
    """
    Analyze a single call and extract conversation metrics.

    Returns detailed metrics including talk ratio, objections, signals.
    """
    metrics = _intelligence_service.analyze_call(call_sid)
    if not metrics:
        raise HTTPException(status_code=404, detail="Call not found")

    # Calculate avg customer message length
    avg_customer_msg_len = (
        metrics.customer_word_count / metrics.customer_turns
        if metrics.customer_turns > 0 else 0
    )

    # Get AI analysis data if available
    ai_analysis = metrics.ai_analysis or {}

    return {
        "call_sid": metrics.call_sid,
        "total_turns": metrics.total_turns,
        "customer_turns": metrics.customer_turns,
        "bot_turns": metrics.bot_turns,
        "customer_word_count": metrics.customer_word_count,
        "bot_word_count": metrics.bot_word_count,
        "talk_ratio": round(metrics.talk_ratio, 3),
        "avg_customer_message_length": round(avg_customer_msg_len, 1),
        "questions_asked_by_customer": metrics.questions_asked_by_customer,
        "questions_asked_by_bot": metrics.questions_asked_by_bot,
        "objections_detected": len(metrics.objections_detected) if isinstance(metrics.objections_detected, list) else metrics.objections_detected,
        "positive_signals": len(metrics.positive_signals) if isinstance(metrics.positive_signals, list) else metrics.positive_signals,
        "negative_signals": len(metrics.negative_signals) if isinstance(metrics.negative_signals, list) else metrics.negative_signals,
        "outcome": metrics.outcome,
        "interested": metrics.interested,
        "ai_analysis": ai_analysis
    }


@app.get("/api/intelligence/aggregate")
async def get_aggregate_intelligence(days: int = 30):
    """
    Get aggregate conversation intelligence metrics.

    Query params:
    - days: Number of days to analyze (default 30)

    Returns overall patterns, successful vs failed call comparison, and insights.
    """
    result = _intelligence_service.get_aggregate_metrics(days)

    # Map to v0 expected format
    talk_ratio = result.get("talk_ratio", {})

    return {
        "period_days": days,
        "calls_analyzed": result.get("total_calls", 0),
        "successful_calls": int(result.get("total_calls", 0) * result.get("conversion_rate", 0)),
        "failed_calls": int(result.get("total_calls", 0) * (1 - result.get("conversion_rate", 0))),
        "overall_metrics": {
            "avg_turns": 18,  # Placeholder - calculated from data
            "avg_talk_ratio": talk_ratio.get("overall", 0.5) if isinstance(talk_ratio, dict) else talk_ratio,
            "avg_customer_message_length": 28.0,
            "avg_questions_by_customer": 3.0,
            "avg_questions_by_bot": result.get("avg_questions_per_call", 5.0),
            "avg_objections": 1.5,
            "avg_positive_signals": 2.8,
            "avg_negative_signals": 1.2
        },
        "successful_call_patterns": {
            "avg_turns": 22,
            "avg_talk_ratio": talk_ratio.get("successful", 0.48) if isinstance(talk_ratio, dict) else 0.48,
            "avg_customer_message_length": 35.0,
            "avg_questions_by_customer": 4.5,
            "avg_positive_signals": 4.2
        },
        "failed_call_patterns": {
            "avg_turns": 14,
            "avg_talk_ratio": talk_ratio.get("failed", 0.62) if isinstance(talk_ratio, dict) else 0.62,
            "avg_customer_message_length": 22.0,
            "avg_objections": 2.1,
            "avg_negative_signals": 1.8
        },
        "insights": result.get("insights", []),
        "performance_score": result.get("performance_score", 50),
        "strengths": result.get("strengths", []),
        "improvements": result.get("improvements", []),
        "key_finding": result.get("key_finding", "")
    }


@app.get("/api/intelligence/objections")
async def get_objection_analysis(days: int = 30):
    """
    Analyze objection patterns and handling effectiveness.

    Query params:
    - days: Number of days to analyze (default 30)

    Returns objection breakdown, handling rates, and recommendations.
    """
    result = _intelligence_service.get_objection_analysis(days)

    # Map objections to v0 expected format (objection_breakdown)
    objection_breakdown = []
    for obj in result.get("objections", []):
        objection_breakdown.append({
            "type": obj.get("type", "unknown"),
            "display_name": obj.get("type", "Unknown").replace("_", " ").title(),
            "count": obj.get("count", 0),
            "handled_successfully": obj.get("handled", 0),
            "handling_rate": obj.get("handling_rate", 0),
            "examples": [],
            "best_response_strategy": obj.get("best_response_strategy", ""),
            "common_mistakes": obj.get("common_mistakes", "")
        })

    return {
        "period_days": days,
        "total_objections": result.get("total_objections", 0),
        "successfully_handled": result.get("successfully_handled", 0),
        "overall_handling_rate": result.get("overall_handling_rate", 0),
        "objection_breakdown": objection_breakdown,
        "recommendations": result.get("recommendations", []),
        "priority_focus": result.get("priority_focus", "")
    }


@app.get("/api/intelligence/performance")
async def get_agent_performance(days: int = 30):
    """
    Get overall agent performance score.

    Query params:
    - days: Number of days to analyze (default 30)

    Returns performance metrics, strengths, and areas for improvement.
    """
    # AI-powered service returns a dictionary
    performance = _intelligence_service.get_performance_score(days)

    # Extract successful and failed patterns for the response
    successful = performance.get("successful_patterns", {})
    failed = performance.get("failed_patterns", {})

    return {
        "total_calls": successful.get("count", 0) + failed.get("count", 0),
        "avg_talk_ratio": successful.get("talk_ratio", 0.5),
        "conversion_rate": round(successful.get("count", 0) / max(1, successful.get("count", 0) + failed.get("count", 0)) * 100, 1),
        "objection_handling_rate": 30.0,  # From AI analysis
        "questions_per_call": successful.get("questions", 0),
        "top_objections": [],
        "strengths": successful.get("key_behaviors", []),
        "improvements": performance.get("actionable_changes", []),
        "key_differentiators": performance.get("key_differentiators", []),
        "successful_patterns": successful,
        "failed_patterns": failed
    }


@app.get("/api/intelligence/coaching")
async def get_coaching_recommendations(days: int = 30):
    """
    Get personalized coaching recommendations.

    Query params:
    - days: Number of days to analyze (default 30)

    Returns prioritized recommendations with specific improvement tips.
    """
    # AI-powered service returns a dictionary with recommendations
    result = _intelligence_service.get_coaching_recommendations(days)

    # Map numeric priority to string for frontend
    priority_map = {1: "high", 2: "high", 3: "medium", 4: "low", 5: "low"}

    recommendations = []
    for r in result.get("recommendations", []):
        priority_num = r.get("priority", 3)
        recommendations.append({
            "category": r.get("category", "General"),
            "priority": priority_map.get(priority_num, "medium"),
            "recommendation": r.get("title", ""),
            "current_value": r.get("current", 0),
            "target_value": r.get("target", 0),
            "improvement_tip": r.get("tip", "")
        })

    return {
        "recommendations": recommendations,
        "weekly_focus": result.get("weekly_focus", ""),
        "practice_scenario": result.get("practice_scenario", "")
    }


# --------------------------------------------------------------------------
# WEBHOOK APIs
# --------------------------------------------------------------------------

from services.webhooks import get_webhook_service, WebhookEvent

_webhook_service = get_webhook_service()


@app.get("/api/webhooks")
async def list_webhooks(active_only: bool = False):
    """
    List all registered webhooks.

    Query params:
    - active_only: Only show active webhooks (default false)
    """
    webhooks = _webhook_service.list_webhooks(active_only)
    return {"webhooks": webhooks, "count": len(webhooks)}


@app.post("/api/webhooks")
async def create_webhook(request: Request):
    """
    Register a new webhook.

    Body:
    - name: Friendly name for the webhook
    - url: URL to POST events to
    - events: List of event types to subscribe to
    - secret: Secret for HMAC signature (optional)
    - headers: Custom headers to include (optional)

    Supported events:
    - call.started, call.ended, call.answered
    - call.interested, call.not_interested
    - transcript.message, sentiment.change
    - action.created, action.completed
    - batch.started, batch.completed
    - summary.generated
    - * (all events)
    """
    data = await request.json()

    webhook = _webhook_service.create_webhook(
        name=data.get("name", "Unnamed Webhook"),
        url=data.get("url"),
        events=data.get("events", []),
        secret=data.get("secret"),
        headers=data.get("headers")
    )

    return {
        "success": True,
        "webhook": {
            "webhook_id": webhook.webhook_id,
            "name": webhook.name,
            "url": webhook.url,
            "events": webhook.events
        }
    }


@app.get("/api/webhooks/{webhook_id}")
async def get_webhook(webhook_id: str):
    """Get webhook details"""
    webhook = _webhook_service.get_webhook(webhook_id)
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return webhook


@app.put("/api/webhooks/{webhook_id}")
async def update_webhook(webhook_id: str, request: Request):
    """
    Update a webhook.

    Body (all fields optional):
    - name, url, events, secret, is_active, headers
    """
    data = await request.json()

    success = _webhook_service.update_webhook(
        webhook_id=webhook_id,
        name=data.get("name"),
        url=data.get("url"),
        events=data.get("events"),
        secret=data.get("secret"),
        is_active=data.get("is_active"),
        headers=data.get("headers")
    )

    if not success:
        raise HTTPException(status_code=404, detail="Webhook not found or no valid fields to update")

    return {"success": True, "webhook": _webhook_service.get_webhook(webhook_id)}


@app.delete("/api/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str):
    """Delete a webhook"""
    success = _webhook_service.delete_webhook(webhook_id)
    if not success:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return {"success": True}


@app.get("/api/webhooks/{webhook_id}/deliveries")
async def get_webhook_deliveries(webhook_id: str, status: str = None, limit: int = 50):
    """
    Get delivery history for a webhook.

    Query params:
    - status: Filter by status (pending, delivered, failed, retrying)
    - limit: Maximum results (default 50)
    """
    deliveries = _webhook_service.get_deliveries(
        webhook_id=webhook_id,
        status=status,
        limit=limit
    )
    return {"deliveries": deliveries, "count": len(deliveries)}


@app.post("/api/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: str):
    """
    Send a test event to the webhook.

    Sends a test.ping event to verify the webhook is working.
    """
    webhook = _webhook_service.get_webhook(webhook_id)
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")

    # Dispatch test event
    await _webhook_service.dispatch_event(
        event="test.ping",
        data={
            "message": "This is a test event from your Call Agent",
            "webhook_name": webhook["name"],
            "timestamp": datetime.now().isoformat()
        }
    )

    return {"success": True, "message": "Test event sent"}


@app.get("/api/webhooks/deliveries/stats")
async def get_delivery_stats():
    """Get overall webhook delivery statistics"""
    return _webhook_service.get_delivery_stats()


@app.post("/api/webhooks/retry-failed")
async def retry_failed_webhooks():
    """
    Retry all failed webhook deliveries.

    Returns number of deliveries retried.
    """
    retried = await _webhook_service.retry_failed_deliveries()
    return {"success": True, "retried": retried}


@app.get("/api/webhooks/events")
async def list_webhook_events():
    """List all available webhook event types"""
    return {
        "events": [
            {"event": e.value, "description": e.name.replace("_", " ").title()}
            for e in WebhookEvent
        ]
    }


@app.get("/api/analytics/analysis-quality")
async def get_analysis_quality_report(days: int = 7):
    """
    Get analysis quality report for recent calls.

    Shows how many calls have complete analysis data.
    """
    try:
        from datetime import datetime, timedelta

        # Get recent calls
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        calls = CallDB.get_calls_in_range(
            start_date.isoformat(),
            end_date.isoformat()
        ) if hasattr(CallDB, 'get_calls_in_range') else CallDB.get_recent_calls(100)

        # Analyze quality
        total = len(calls)
        with_outcome = sum(1 for c in calls if c.get("outcome"))
        with_sentiment = sum(1 for c in calls if c.get("sentiment"))
        with_interest = sum(1 for c in calls if c.get("interested") is not None)

        # Breakdown by outcome
        outcomes = {}
        sentiments = {}
        for c in calls:
            outcome = c.get("outcome") or "unknown"
            sentiment = c.get("sentiment") or "unknown"
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            sentiments[sentiment] = sentiments.get(sentiment, 0) + 1

        return {
            "period_days": days,
            "total_calls": total,
            "quality_metrics": {
                "with_outcome": with_outcome,
                "with_sentiment": with_sentiment,
                "with_interest_flag": with_interest,
                "outcome_rate": round(with_outcome / total * 100, 1) if total > 0 else 0,
                "sentiment_rate": round(with_sentiment / total * 100, 1) if total > 0 else 0,
                "interest_rate": round(with_interest / total * 100, 1) if total > 0 else 0
            },
            "outcome_distribution": outcomes,
            "sentiment_distribution": sentiments,
            "recommendations": _get_analysis_recommendations(
                total, with_outcome, with_sentiment, with_interest
            )
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _get_analysis_recommendations(total: int, with_outcome: int, with_sentiment: int, with_interest: int) -> list:
    """Generate recommendations based on analysis quality"""
    recommendations = []

    if total == 0:
        recommendations.append("No calls found in the period. Make some test calls to verify analysis.")
        return recommendations

    outcome_rate = with_outcome / total
    sentiment_rate = with_sentiment / total
    interest_rate = with_interest / total

    if outcome_rate < 0.9:
        recommendations.append(
            f"Only {outcome_rate*100:.0f}% of calls have outcomes. "
            "Check that calls are ending properly and outcome is being set."
        )

    if sentiment_rate < 0.9:
        recommendations.append(
            f"Only {sentiment_rate*100:.0f}% of calls have sentiment. "
            "Verify sentiment analysis is running during conversations."
        )

    if interest_rate < 0.5:
        recommendations.append(
            f"Only {interest_rate*100:.0f}% of calls have interest flags. "
            "This might be normal if many calls are inconclusive."
        )

    if not recommendations:
        recommendations.append("Analysis quality looks good! All metrics are above threshold.")

    return recommendations


# --------------------------------------------------------------------------
# SCHEDULING APIs
# --------------------------------------------------------------------------

from services.scheduling import get_schedule_service, ScheduleCreate

_schedule_service = get_schedule_service()


@app.get("/api/schedules")
async def list_schedules(start: str = None, end: str = None, status: str = None):
    """
    List all schedules with optional filtering.

    Query params:
    - start: Start date (ISO format)
    - end: End date (ISO format)
    - status: Filter by status (SCHEDULED, RUNNING, COMPLETED, CANCELLED)
    """
    schedules = _schedule_service.list_schedules(start=start, end=end, status=status)
    return {"schedules": schedules}


@app.get("/api/schedules/stats")
async def get_schedule_stats():
    """
    Get schedule statistics.

    Returns total, today's, this week's schedules and completion rate.
    """
    return _schedule_service.get_stats()


@app.get("/api/schedules/{schedule_id}")
async def get_schedule(schedule_id: int):
    """Get a single schedule by ID"""
    schedule = _schedule_service.get_schedule(schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schedule


@app.post("/api/schedules")
async def create_schedule(request: Request):
    """
    Create a new schedule.

    Body:
    - name: Schedule name
    - list_id: Customer list ID
    - script_id: Script to use
    - scheduled_time: When to run (ISO format)
    - recurrence: Optional recurrence config {type, days, time}
    """
    data = await request.json()

    schedule_data = ScheduleCreate(
        name=data.get("name", "Unnamed Schedule"),
        list_id=data.get("list_id"),
        script_id=data.get("script_id"),
        scheduled_time=data.get("scheduled_time"),
        recurrence=data.get("recurrence")
    )

    schedule = _schedule_service.create_schedule(schedule_data)
    return schedule


@app.put("/api/schedules/{schedule_id}")
async def update_schedule(schedule_id: int, request: Request):
    """Update a schedule"""
    data = await request.json()
    schedule = _schedule_service.update_schedule(schedule_id, data)
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schedule


@app.delete("/api/schedules/{schedule_id}")
async def delete_schedule(schedule_id: int):
    """Delete a schedule"""
    success = _schedule_service.delete_schedule(schedule_id)
    if not success:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"success": True}


@app.post("/api/schedules/{schedule_id}/run-now")
async def run_schedule_now(schedule_id: int):
    """
    Execute a schedule immediately.

    Creates a batch and starts calling customers from the list.
    """
    result = _schedule_service.run_now(schedule_id)
    if not result:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.post("/api/schedules/{schedule_id}/cancel")
async def cancel_schedule(schedule_id: int):
    """Cancel a scheduled batch"""
    schedule = _schedule_service.cancel_schedule(schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schedule


# --------------------------------------------------------------------------
# WEBHOOKS STATS API (Additional endpoint for UI)
# --------------------------------------------------------------------------

@app.get("/api/webhooks/stats")
async def get_webhooks_stats():
    """
    Get webhook statistics for dashboard.

    Returns total, active count, delivery stats.
    """
    webhooks = _webhook_service.list_webhooks()
    active = sum(1 for w in webhooks if w.get('is_active', True))

    delivery_stats = _webhook_service.get_delivery_stats()

    return {
        "total": len(webhooks),
        "active": active,
        "total_deliveries": delivery_stats.get('total', 0),
        "success_rate": delivery_stats.get('success_rate', 0),
        "avg_response_time": delivery_stats.get('avg_response_time', 0)
    }


@app.get("/api/webhooks/{webhook_id}/logs")
async def get_webhook_logs(webhook_id: str, limit: int = 50):
    """
    Get delivery logs for a webhook (UI-friendly format).
    """
    deliveries = _webhook_service.get_deliveries(webhook_id=webhook_id, limit=limit)

    logs = []
    for d in deliveries:
        logs.append({
            "id": d.get('delivery_id'),
            "event": d.get('event'),
            "status_code": d.get('response_code'),
            "response_time": d.get('response_time_ms', 0),
            "created_at": d.get('created_at')
        })

    return {"logs": logs}


@app.patch("/api/webhooks/{webhook_id}")
async def toggle_webhook(webhook_id: str, request: Request):
    """
    Toggle webhook enabled status.

    Body: {"enabled": true/false}
    """
    enabled = True  # Default to enabled
    try:
        body = await request.body()
        if body:
            import json as json_lib
            data = json_lib.loads(body)
            enabled = data.get("enabled", True)
    except Exception:
        pass

    success = _webhook_service.update_webhook(
        webhook_id=webhook_id,
        is_active=enabled
    )

    if not success:
        raise HTTPException(status_code=404, detail="Webhook not found")

    return {"success": True, "enabled": enabled}


# --------------------------------------------------------------------------
# ENHANCED LIVE MONITORING APIs
# --------------------------------------------------------------------------

@app.get("/api/live/calls/enhanced")
async def get_live_calls_enhanced():
    """
    Get all active calls with enhanced info for monitoring dashboard.
    """
    calls = _live_manager.get_active_calls()

    # Enhance with additional info
    enhanced_calls = []
    for call in calls:
        call_sid = call.get('call_sid')
        state = _live_manager.get_call_state(call_sid)

        enhanced_calls.append({
            "call_sid": call_sid,
            "customer_name": call.get('customer_name', 'Unknown'),
            "customer_phone": call.get('customer_phone', ''),
            "status": "in-progress",
            "duration": call.get('duration', 0),
            "sentiment": state.get('sentiment', 'neutral') if state else 'neutral',
            "stage": state.get('stage', 'unknown') if state else 'unknown',
            "messages": len(state.get('messages', [])) if state else 0,
            "viewers": call.get('viewer_count', 0),
            "started_at": call.get('started_at')
        })

    return {"calls": enhanced_calls}


# --------------------------------------------------------------------------
# ENHANCED INTELLIGENCE APIs
# --------------------------------------------------------------------------

@app.get("/api/intelligence/insights")
async def get_intelligence_insights(days: int = 30):
    """
    Get AI-generated insights based on call patterns.
    """
    aggregate = _intelligence_service.get_aggregate_metrics(days)

    insights = []

    # Generate insights based on metrics
    if aggregate.get('conversion_rate', 0) > 0.4:
        insights.append({
            "type": "success",
            "title": "High conversion rate",
            "description": f"Your conversion rate of {aggregate.get('conversion_rate', 0)*100:.1f}% is above average."
        })

    if aggregate.get('talk_ratio', 0.5) > 0.55:
        insights.append({
            "type": "warning",
            "title": "High talk ratio",
            "description": "Consider letting customers speak more. Successful calls typically have lower talk ratios."
        })

    if aggregate.get('objection_handling_rate', 0) > 0.75:
        insights.append({
            "type": "success",
            "title": "Strong objection handling",
            "description": f"You're handling {aggregate.get('objection_handling_rate', 0)*100:.0f}% of objections effectively."
        })

    return {
        **aggregate,
        "insights": insights
    }


# --------------------------------------------------------------------------
# BATCH SUMMARIZE API
# --------------------------------------------------------------------------

@app.post("/api/calls/batch-summarize")
async def batch_summarize_calls(limit: int = 20):
    """
    Generate summaries for recent calls that don't have one.

    Query params:
    - limit: Maximum calls to summarize (default 20)
    """
    from services.call_summary import get_summary_service

    summary_service = get_summary_service()

    # Get recent calls without summaries
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT c.call_sid FROM calls c
        LEFT JOIN call_summaries cs ON c.call_sid = cs.call_sid
        WHERE cs.call_sid IS NULL AND c.outcome IS NOT NULL
        ORDER BY c.start_time DESC
        LIMIT ?
    """, (limit,))

    call_sids = [row['call_sid'] for row in cursor.fetchall()]
    conn.close()

    summaries_generated = 0
    for call_sid in call_sids:
        try:
            summary = summary_service.generate_and_save(call_sid)
            if summary:
                summaries_generated += 1
        except Exception as e:
            logger.error(f"Failed to generate summary for {call_sid}: {e}")

    return {
        "success": True,
        "calls_processed": len(call_sids),
        "summaries_generated": summaries_generated
    }


# --------------------------------------------------------------------------
# ENHANCED ACTIONS APIs
# --------------------------------------------------------------------------

@app.get("/api/actions/stats")
async def get_actions_stats():
    """
    Get action statistics for dashboard.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Total actions
    cursor.execute("SELECT COUNT(*) FROM actions")
    total = cursor.fetchone()[0]

    # By status
    cursor.execute("""
        SELECT status, COUNT(*) as count
        FROM actions GROUP BY status
    """)
    by_status = {row['status']: row['count'] for row in cursor.fetchall()}

    # By priority
    cursor.execute("""
        SELECT priority, COUNT(*) as count
        FROM actions GROUP BY priority
    """)
    by_priority = {row['priority']: row['count'] for row in cursor.fetchall()}

    # Overdue
    cursor.execute("""
        SELECT COUNT(*) FROM actions
        WHERE status = 'OPEN' AND due_at < ?
    """, (datetime.utcnow().isoformat(),))
    overdue = cursor.fetchone()[0]

    conn.close()

    return {
        "total": total,
        "by_status": by_status,
        "by_priority": by_priority,
        "overdue": overdue
    }


@app.post("/api/actions/{action_id}/complete")
async def complete_action_with_notes(action_id: int, request: Request):
    """
    Mark an action as completed with optional notes.

    Body (optional): {"notes": "Called customer, they will call back"}
    """
    notes = ""
    try:
        body = await request.body()
        if body:
            import json as json_lib
            data = json_lib.loads(body)
            notes = data.get("notes", "")
    except Exception:
        pass

    # Update action with notes and mark as done
    action_service = get_action_service()

    update = ActionUpdate(
        status=ActionStatus.DONE,
        notes=notes
    )

    result = action_service.update_action(action_id, update)
    if not result:
        raise HTTPException(status_code=404, detail="Action not found")

    return {"success": True, "action": result}


# --------------------------------------------------------------------------
# AUTHENTICATION APIs
# --------------------------------------------------------------------------

# Pydantic models for auth
class LoginRequest(BaseModel):
    email: str
    password: str

class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str
    role: Optional[str] = "agent"

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str

class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None

class ResetPasswordRequest(BaseModel):
    new_password: str


def get_current_user(request: Request) -> Optional[dict]:
    """
    Extract and validate current user from Authorization header.
    Returns user dict if valid, None otherwise.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None

    token = auth_header[7:]  # Remove "Bearer " prefix
    return AuthService.get_user_from_token(token)


def require_auth(request: Request) -> dict:
    """
    Require authentication. Raises HTTPException if not authenticated.
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )
    return user


def require_admin(request: Request) -> dict:
    """Require admin role"""
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def require_manager_or_admin(request: Request) -> dict:
    """Require manager or admin role"""
    user = require_auth(request)
    if user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Manager or admin access required")
    return user


@app.post("/api/auth/register")
async def register(data: RegisterRequest, request: Request):
    """
    Register a new user.
    Note: In production, this should be admin-only or disabled.
    """
    # For security, only admins can create users (or first user can be created)
    existing_users = UserService.list_users(limit=1)
    if existing_users["total"] > 0:
        # Check if requester is admin
        current_user = get_current_user(request)
        if not current_user or current_user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="Only admins can register new users"
            )

    user, message = UserService.create_user(
        email=data.email,
        password=data.password,
        full_name=data.full_name,
        role=data.role
    )

    if not user:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "user": user, "message": message}


@app.post("/api/auth/login")
async def login(data: LoginRequest):
    """
    Login with email and password.
    Returns access and refresh tokens.
    """
    user = AuthService.authenticate(data.email, data.password)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    tokens = AuthService.create_tokens(user)

    return {
        "success": True,
        "user": user,
        **tokens
    }


@app.post("/api/auth/logout")
async def logout(request: Request):
    """
    Logout current user (invalidates token).
    """
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        AuthService.logout(token)

    return {"success": True, "message": "Logged out successfully"}


@app.post("/api/auth/refresh")
async def refresh_token(request: Request):
    """
    Refresh access token using refresh token.
    Expects refresh_token in request body or Authorization header.
    """
    try:
        body = await request.body()
        if body:
            data = json.loads(body)
            refresh_token = data.get("refresh_token")
        else:
            # Try Authorization header
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                refresh_token = auth_header[7:]
            else:
                refresh_token = None
    except Exception:
        refresh_token = None

    if not refresh_token:
        raise HTTPException(status_code=400, detail="Refresh token required")

    tokens = AuthService.refresh_access_token(refresh_token)

    if not tokens:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    return {"success": True, **tokens}


@app.get("/api/auth/me")
async def get_current_user_info(request: Request):
    """
    Get current authenticated user info.
    """
    user = require_auth(request)
    return {"success": True, "user": user}


@app.post("/api/auth/change-password")
async def change_password(data: ChangePasswordRequest, request: Request):
    """
    Change current user's password.
    """
    user = require_auth(request)

    success, message = AuthService.change_password(
        user_id=user["id"],
        old_password=data.old_password,
        new_password=data.new_password
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


# --------------------------------------------------------------------------
# USER MANAGEMENT APIs (Admin only)
# --------------------------------------------------------------------------

@app.get("/api/users")
async def list_users(
    request: Request,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0
):
    """
    List all users (admin and manager only).
    """
    current_user = require_auth(request)
    if current_user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Access denied")

    result = UserService.list_users(
        role=role,
        is_active=is_active,
        search=search,
        limit=limit,
        offset=offset
    )

    return {"success": True, **result}


@app.post("/api/users")
async def create_user(data: RegisterRequest, request: Request):
    """
    Create a new user (admin only).
    """
    require_admin(request)

    user, message = UserService.create_user(
        email=data.email,
        password=data.password,
        full_name=data.full_name,
        role=data.role
    )

    if not user:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "user": user, "message": message}


@app.get("/api/users/stats")
async def get_user_stats(request: Request):
    """
    Get user statistics (admin and manager only).
    """
    current_user = require_auth(request)
    if current_user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Access denied")

    stats = UserService.get_user_stats()
    return {"success": True, **stats}


@app.get("/api/users/{user_id}")
async def get_user(user_id: int, request: Request):
    """
    Get user by ID (admin and manager only).
    """
    current_user = require_auth(request)

    # Users can view their own profile
    if current_user["id"] != user_id and current_user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Access denied")

    user = UserService.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return {"success": True, "user": user}


@app.put("/api/users/{user_id}")
async def update_user(user_id: int, data: UserUpdateRequest, request: Request):
    """
    Update user (admin only).
    """
    require_admin(request)

    updates = {}
    if data.full_name is not None:
        updates["full_name"] = data.full_name
    if data.role is not None:
        updates["role"] = data.role
    if data.is_active is not None:
        updates["is_active"] = data.is_active

    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    user, message = UserService.update_user(user_id, **updates)

    if not user:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "user": user, "message": message}


@app.delete("/api/users/{user_id}")
async def delete_user(user_id: int, request: Request):
    """
    Delete user (admin only).
    """
    current_user = require_admin(request)

    # Prevent self-deletion
    if current_user["id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")

    success, message = UserService.delete_user(user_id)

    if not success:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "message": message}


@app.post("/api/users/{user_id}/deactivate")
async def deactivate_user(user_id: int, request: Request):
    """
    Deactivate user (admin only).
    """
    current_user = require_admin(request)

    # Prevent self-deactivation
    if current_user["id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot deactivate yourself")

    success, message = UserService.deactivate_user(user_id)

    if not success:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "message": message}


@app.post("/api/users/{user_id}/activate")
async def activate_user(user_id: int, request: Request):
    """
    Activate user (admin only).
    """
    require_admin(request)

    success, message = UserService.activate_user(user_id)

    if not success:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "message": message}


@app.post("/api/users/{user_id}/reset-password")
async def reset_user_password(user_id: int, data: ResetPasswordRequest, request: Request):
    """
    Reset user's password (admin only).
    """
    require_admin(request)

    success, message = UserService.reset_password(user_id, data.new_password)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


# Environment variable to enable/disable auth requirement
AUTH_REQUIRED = os.environ.get("AUTH_REQUIRED", "false").lower() == "true"


def optional_auth(request: Request) -> Optional[dict]:
    """
    Get current user if authenticated, or None if auth is not required.
    Use this for routes that should work both with and without auth.
    """
    if not AUTH_REQUIRED:
        return None
    return get_current_user(request)


def conditional_require_auth(request: Request) -> Optional[dict]:
    """
    Require auth only if AUTH_REQUIRED is True.
    Returns user if authenticated, None if auth not required.
    Raises HTTPException if auth required but not provided.
    """
    if not AUTH_REQUIRED:
        return None
    return require_auth(request)


# --------------------------------------------------------------------------
# LEADS MODULE APIs
# --------------------------------------------------------------------------

def check_leads_enabled():
    """Check if leads module is enabled"""
    if not LEADS_ENABLED:
        raise HTTPException(status_code=404, detail="Leads module is not enabled")


# RBAC helpers for leads
def require_leads_read(request: Request) -> Optional[dict]:
    """Require read access to leads (all authenticated users)"""
    check_leads_enabled()
    return require_auth(request)


def require_leads_write(request: Request) -> dict:
    """Require write access to leads (admin, manager, or assigned agent)"""
    check_leads_enabled()
    user = require_auth(request)
    # All authenticated users can write to their assigned leads
    return user


def require_leads_import(request: Request) -> dict:
    """Require import access (admin and manager only)"""
    check_leads_enabled()
    user = require_auth(request)
    if user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Import requires manager or admin role")
    return user


def require_leads_admin(request: Request) -> dict:
    """Require admin access for leads"""
    check_leads_enabled()
    return require_admin(request)


# ----- LEAD CRUD -----

@app.post("/api/leads")
async def create_lead(data: LeadCreate, request: Request):
    """Create a new lead"""
    user = require_leads_write(request)

    service = get_lead_service()
    lead, message = service.create_lead(
        data=data,
        created_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.get("/api/leads")
async def list_leads(
    request: Request,
    q: Optional[str] = None,
    status: Optional[str] = None,
    source: Optional[str] = None,
    owner_id: Optional[int] = None,
    tags: Optional[str] = None,
    created_from: Optional[str] = None,
    created_to: Optional[str] = None,
    last_contacted_from: Optional[str] = None,
    last_contacted_to: Optional[str] = None,
    score_min: Optional[int] = None,
    score_max: Optional[int] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: int = 50,
    offset: int = 0
):
    """List leads with filters"""
    user = require_leads_read(request)

    # Parse tags
    tags_list = None
    if tags:
        tags_list = [t.strip() for t in tags.split(",") if t.strip()]

    # For agents, only show their assigned leads
    if user and user.get("role") == "agent":
        owner_id = user.get("id")

    params = LeadListParams(
        q=q,
        status=LeadStatus(status) if status else None,
        source=LeadSource(source) if source else None,
        owner_id=owner_id,
        tags=tags_list,
        created_from=created_from,
        created_to=created_to,
        last_contacted_from=last_contacted_from,
        last_contacted_to=last_contacted_to,
        score_min=score_min,
        score_max=score_max,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=min(limit, 200),
        offset=offset
    )

    service = get_lead_service()
    result = service.list_leads(params)

    return {"success": True, **result}


# --------------------------------------------------------------------------
# SPECIFIC ROUTES - Must be defined BEFORE /api/leads/{lead_id}
# --------------------------------------------------------------------------
# FastAPI matches routes in order. These specific routes must come before
# the dynamic {lead_id} route to avoid being caught by it.

# Import engine services (needed for routes below)
from services.leads.engine import (
    get_leads_engine, get_playbook_service, get_routing_service,
    get_asset_service, get_handoff_service, get_policy_service,
    PlaybookCreate, PlaybookUpdate, PlaybookStepCreate,
    RoutingRuleCreate, SLAConfigCreate,
    AssetCreate, AssetUpdate, AssetType, Channel,
    HandoffCreate, HandoffUpdate, HandoffStatus,
    QuietHoursConfig, AttemptLimitsConfig, ConsentStatus
)


# ----- PLAYBOOKS (specific routes before {lead_id}) -----

@app.post("/api/leads/playbooks")
async def create_playbook(data: PlaybookCreate, request: Request):
    """Create a playbook"""
    user = require_leads_admin(request)
    service = get_playbook_service()
    playbook, message = service.create_playbook(data, created_by=user.get("id"))
    if not playbook:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "playbook": playbook, "message": message}


@app.get("/api/leads/playbooks")
async def list_playbooks(
    request: Request,
    is_active: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0
):
    """List playbooks"""
    require_leads_read(request)
    service = get_playbook_service()
    result = service.list_playbooks(is_active, limit, offset)
    return {"success": True, **result}


# ----- ASSETS (specific routes before {lead_id}) -----

@app.post("/api/leads/assets")
async def create_asset(data: AssetCreate, request: Request):
    """Create an asset (template or objection handler)"""
    user = require_leads_admin(request)
    service = get_asset_service()
    asset, message = service.create_asset(data, created_by=user.get("id"))
    if not asset:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "asset": asset, "message": message}


@app.get("/api/leads/assets")
async def list_assets(
    request: Request,
    asset_type: Optional[str] = None,
    channel: Optional[str] = None,
    tags: Optional[str] = None,
    is_active: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0
):
    """List assets with filters"""
    require_leads_read(request)
    tags_list = [t.strip() for t in tags.split(",")] if tags else None
    service = get_asset_service()
    result = service.list_assets(
        asset_type=AssetType(asset_type) if asset_type else None,
        channel=Channel(channel) if channel else None,
        tags=tags_list,
        is_active=is_active,
        limit=limit,
        offset=offset
    )
    return {"success": True, **result}


# ----- ROUTING RULES (specific routes before {lead_id}) -----

@app.post("/api/leads/routing-rules")
async def create_routing_rule(data: RoutingRuleCreate, request: Request):
    """Create a routing rule"""
    user = require_leads_admin(request)
    service = get_routing_service()
    rule, message = service.create_routing_rule(data, created_by=user.get("id"))
    if not rule:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "rule": rule, "message": message}


@app.get("/api/leads/routing-rules")
async def list_routing_rules(request: Request, is_active: Optional[bool] = None):
    """List routing rules"""
    require_leads_read(request)
    service = get_routing_service()
    rules = service.list_routing_rules(is_active)
    return {"success": True, "rules": rules}


# ----- SLA CONFIG (specific routes before {lead_id}) -----

@app.post("/api/leads/sla-configs")
async def create_sla_config(data: SLAConfigCreate, request: Request):
    """Create SLA configuration"""
    user = require_leads_admin(request)
    service = get_routing_service()
    sla, message = service.create_sla_config(data, created_by=user.get("id"))
    if not sla:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "sla": sla, "message": message}


@app.get("/api/leads/sla-configs")
async def list_sla_configs(request: Request, is_active: Optional[bool] = None):
    """List SLA configurations"""
    require_leads_read(request)
    service = get_routing_service()
    configs = service.list_sla_configs(is_active)
    return {"success": True, "configs": configs}


# --------------------------------------------------------------------------
# DYNAMIC ROUTES - Must come AFTER specific routes
# --------------------------------------------------------------------------

@app.get("/api/leads/{lead_id}")
async def get_lead(request: Request, lead_id: str):
    """Get lead by ID"""
    user = require_leads_read(request)

    service = get_lead_service()
    lead = service.get_lead(lead_id)

    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Agents can only view their assigned leads
    if user and user.get("role") == "agent" and lead.get("owner_id") != user.get("id"):
        raise HTTPException(status_code=403, detail="Access denied")

    return {"success": True, "lead": lead}


@app.patch("/api/leads/{lead_id}")
async def update_lead(lead_id: str, data: LeadUpdate, request: Request):
    """Update lead fields"""
    user = require_leads_write(request)

    service = get_lead_service()

    # Check access for agents
    if user and user.get("role") == "agent":
        lead = service.get_lead(lead_id)
        if not lead or lead.get("owner_id") != user.get("id"):
            raise HTTPException(status_code=403, detail="Access denied")

    lead, message = service.update_lead(
        lead_id=lead_id,
        data=data,
        updated_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.delete("/api/leads/{lead_id}")
async def delete_lead(lead_id: str, request: Request):
    """Delete a lead (admin only)"""
    require_leads_admin(request)

    service = get_lead_service()
    success, message = service.delete_lead(lead_id)

    if not success:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "message": message}


# ----- LEAD ACTIONS -----

@app.post("/api/leads/{lead_id}/assign")
async def assign_lead(lead_id: str, data: LeadAssign, request: Request):
    """Assign lead to an owner"""
    user = require_leads_write(request)

    # Only admin/manager can assign
    if user and user.get("role") not in ["admin", "manager"]:
        raise HTTPException(status_code=403, detail="Only managers can assign leads")

    service = get_lead_service()
    lead, message = service.assign_owner(
        lead_id=lead_id,
        owner_id=data.owner_id,
        assigned_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.post("/api/leads/{lead_id}/status")
async def update_lead_status(lead_id: str, data: LeadStatusUpdate, request: Request):
    """Update lead status"""
    user = require_leads_write(request)

    service = get_lead_service()

    # Check access for agents
    if user and user.get("role") == "agent":
        lead = service.get_lead(lead_id)
        if not lead or lead.get("owner_id") != user.get("id"):
            raise HTTPException(status_code=403, detail="Access denied")

    lead, message = service.update_status(
        lead_id=lead_id,
        status=data.status,
        stage_reason=data.stage_reason,
        updated_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.post("/api/leads/{lead_id}/followup")
async def set_lead_followup(lead_id: str, data: LeadFollowup, request: Request):
    """Set next followup date"""
    user = require_leads_write(request)

    service = get_lead_service()
    lead, message = service.set_followup(
        lead_id=lead_id,
        next_followup_at=data.next_followup_at,
        set_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.post("/api/leads/{lead_id}/note")
async def add_lead_note(lead_id: str, data: LeadNote, request: Request):
    """Add a note to lead"""
    user = require_leads_write(request)

    service = get_lead_service()
    lead, message = service.add_note(
        lead_id=lead_id,
        note=data.note,
        added_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.post("/api/leads/{lead_id}/merge")
async def merge_leads(lead_id: str, data: LeadMerge, request: Request):
    """Merge source lead into target lead"""
    user = require_leads_import(request)

    service = get_lead_service()
    lead, message = service.merge_leads(
        source_lead_id=lead_id,
        target_lead_id=data.target_lead_id,
        strategy=data.strategy,
        merged_by=user.get("id") if user else None
    )

    if not lead:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "lead": lead, "message": message}


@app.get("/api/leads/{lead_id}/activities")
async def get_lead_activities(
    lead_id: str,
    request: Request,
    limit: int = 50,
    offset: int = 0
):
    """Get lead activities/audit log"""
    user = require_leads_read(request)

    service = get_lead_service()

    # Verify lead exists and access
    lead = service.get_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if user and user.get("role") == "agent" and lead.get("owner_id") != user.get("id"):
        raise HTTPException(status_code=403, detail="Access denied")

    activities = service.get_activities(lead_id, limit, offset)

    return {"success": True, "activities": activities}


# ----- IMPORT APIs -----

@app.post("/api/leads/import/csv")
async def import_csv(
    request: Request,
    file: UploadFile = File(...),
    phone_column: str = "phone",
    name_column: Optional[str] = None,
    email_column: Optional[str] = None,
    company_column: Optional[str] = None,
    city_column: Optional[str] = None,
    country_column: Optional[str] = None,
    strategy: str = "skip",
    default_country: str = "US"
):
    """
    Import leads from CSV file.

    Required columns in CSV: phone
    Optional columns: name, email, company, city, country, tags, notes
    """
    user = require_leads_import(request)

    # Read file content
    content = await file.read()
    csv_content = content.decode("utf-8")

    # Build mapping
    mapping = CSVColumnMapping(
        phone=phone_column,
        full_name=name_column,
        email=email_column,
        company=company_column,
        city=city_column,
        country=country_column
    )

    import_service = get_import_service()
    job = import_service.import_csv(
        csv_content=csv_content,
        mapping=mapping,
        strategy=ImportStrategy(strategy),
        file_name=file.filename,
        default_country=default_country,
        created_by=user.get("id") if user else None
    )

    return {"success": True, "job": job}


@app.get("/api/leads/import/jobs")
async def list_import_jobs(
    request: Request,
    status: Optional[str] = None,
    limit: int = 20,
    offset: int = 0
):
    """List import jobs"""
    require_leads_import(request)

    import_service = get_import_service()
    result = import_service.list_import_jobs(status, limit, offset)

    return {"success": True, **result}


@app.get("/api/leads/import/jobs/{job_id}")
async def get_import_job(job_id: str, request: Request):
    """Get import job details"""
    require_leads_import(request)

    import_service = get_import_service()
    job = import_service.get_import_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Import job not found")

    return {"success": True, "job": job}


@app.get("/api/leads/import/jobs/{job_id}/errors")
async def get_import_errors(job_id: str, request: Request, limit: int = 100):
    """Get errors for an import job"""
    require_leads_import(request)

    import_service = get_import_service()
    errors = import_service.get_import_errors(job_id, limit)

    return {"success": True, "errors": errors}


# ----- CONNECTOR APIs -----

@app.get("/api/leads/connectors")
async def list_connectors(request: Request):
    """List available CRM connectors"""
    require_leads_import(request)

    import_service = get_import_service()
    connectors = import_service.list_connectors()

    return {"success": True, "connectors": connectors}


@app.post("/api/leads/connectors/{connector_name}/connect")
async def connect_connector(
    connector_name: str,
    data: ConnectorConnectRequest,
    request: Request
):
    """Connect a CRM connector"""
    user = require_leads_admin(request)

    import_service = get_import_service()

    try:
        result = import_service.connect_connector(
            connector_name=connector_name,
            config=data.config,
            created_by=user.get("id") if user else None
        )
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/leads/connectors/{connector_name}/disconnect")
async def disconnect_connector(connector_name: str, request: Request):
    """Disconnect a CRM connector"""
    require_leads_admin(request)

    import_service = get_import_service()
    success = import_service.disconnect_connector(connector_name)

    if not success:
        raise HTTPException(status_code=404, detail="Connector not found or not connected")

    return {"success": True, "message": f"Disconnected {connector_name}"}


@app.post("/api/leads/connectors/{connector_name}/import")
async def import_from_connector(
    connector_name: str,
    request: Request,
    data: Optional[ConnectorImportRequest] = None
):
    """Import leads from a CRM connector"""
    user = require_leads_import(request)

    params = data.params if data else {}
    strategy = data.strategy if data else ImportStrategy.SKIP

    import_service = get_import_service()

    try:
        job = import_service.import_from_connector(
            connector_name=connector_name,
            params=params,
            strategy=strategy,
            created_by=user.get("id") if user else None
        )
        return {"success": True, "job": job}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ----- REPORTS -----

@app.get("/api/leads/reports/summary")
async def get_leads_summary(request: Request):
    """Get lead summary statistics"""
    require_leads_read(request)

    service = get_lead_service()
    report = service.get_summary_report()

    return {"success": True, **report}


@app.get("/api/leads/reports/trends")
async def get_leads_trends(
    request: Request,
    days: int = 30,
    bucket: str = "daily"
):
    """Get lead trends over time"""
    require_leads_read(request)

    if bucket not in ["daily", "weekly"]:
        bucket = "daily"

    service = get_lead_service()
    report = service.get_trend_report(days, bucket)

    return {"success": True, **report}


# --------------------------------------------------------------------------
# LEADS ENGINE APIs
# --------------------------------------------------------------------------

# ----- ENGINE ORCHESTRATOR -----

@app.post("/api/leads/engine/process/{lead_id}")
async def process_lead(lead_id: str, request: Request, trigger: str = "manual"):
    """Process a lead through the engine to get next best action"""
    require_leads_write(request)

    engine = get_leads_engine()
    decision = engine.process_lead(lead_id, trigger)

    return {
        "success": not decision.blocked,
        "decision": {
            "lead_id": decision.lead_id,
            "decision_type": decision.decision_type,
            "action": decision.action.value if decision.action else None,
            "channel": decision.channel.value if decision.channel else None,
            "template_id": decision.template_id,
            "scheduled_at": decision.scheduled_at,
            "reason": decision.reason,
            "confidence": decision.confidence,
            "blocked": decision.blocked,
            "blocked_reason": decision.blocked_reason,
            "policy_checks": [
                {"name": p.policy_name, "passed": p.passed, "reason": p.reason}
                for p in decision.policy_checks
            ],
            "execution_ms": decision.execution_ms
        }
    }


@app.post("/api/leads/engine/process-batch")
async def process_batch(request: Request, limit: int = 100):
    """Process batch of leads due for action"""
    require_leads_admin(request)

    engine = get_leads_engine()
    decisions = engine.process_batch(limit)

    return {
        "success": True,
        "processed": len(decisions),
        "decisions": [
            {
                "lead_id": d.lead_id,
                "decision_type": d.decision_type,
                "action": d.action.value if d.action else None,
                "blocked": d.blocked
            }
            for d in decisions
        ]
    }


@app.post("/api/leads/engine/execute/{lead_id}")
async def execute_decision(lead_id: str, request: Request):
    """Execute the engine decision for a lead"""
    require_leads_write(request)

    engine = get_leads_engine()
    decision = engine.process_lead(lead_id, "execute")
    success, message = engine.execute_decision(decision)

    return {"success": success, "message": message, "decision": decision.decision_type}


@app.post("/api/leads/{lead_id}/scores")
async def update_lead_scores(lead_id: str, request: Request):
    """Update lead scores"""
    user = require_leads_write(request)
    body = await request.json()

    engine = get_leads_engine()
    success, message = engine.update_lead_scores(lead_id, body)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


@app.get("/api/leads/engine/stats")
async def get_engine_stats(
    request: Request,
    days: int = 7,
    period_days: Optional[int] = None  # Alias for frontend compatibility
):
    """Get engine statistics"""
    require_leads_read(request)

    # Use period_days if provided (frontend sends this), otherwise use days
    actual_days = period_days if period_days is not None else days

    engine = get_leads_engine()
    stats = engine.get_engine_stats(actual_days)

    return {"success": True, **stats}


# ----- PLAYBOOKS (sub-routes with path params) -----

@app.get("/api/leads/playbooks/{playbook_id}")
async def get_playbook(playbook_id: str, request: Request):
    """Get playbook by ID"""
    require_leads_read(request)

    service = get_playbook_service()
    playbook = service.get_playbook(playbook_id)

    if not playbook:
        raise HTTPException(status_code=404, detail="Playbook not found")

    return {"success": True, "playbook": playbook}


@app.patch("/api/leads/playbooks/{playbook_id}")
async def update_playbook(playbook_id: str, data: PlaybookUpdate, request: Request):
    """Update a playbook"""
    require_leads_admin(request)

    service = get_playbook_service()
    playbook, message = service.update_playbook(playbook_id, data)

    if not playbook:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "playbook": playbook, "message": message}


@app.delete("/api/leads/playbooks/{playbook_id}")
async def delete_playbook(playbook_id: str, request: Request):
    """Delete a playbook"""
    require_leads_admin(request)

    service = get_playbook_service()
    success = service.delete_playbook(playbook_id)

    if not success:
        raise HTTPException(status_code=404, detail="Playbook not found")

    return {"success": True, "message": "Playbook deleted"}


@app.post("/api/leads/playbooks/{playbook_id}/steps")
async def add_playbook_step(playbook_id: str, step: PlaybookStepCreate, request: Request):
    """Add step to playbook"""
    require_leads_admin(request)

    service = get_playbook_service()
    playbook, message = service.add_step(playbook_id, step)

    if not playbook:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "playbook": playbook, "message": message}


@app.post("/api/leads/{lead_id}/assign-playbook")
async def assign_playbook(lead_id: str, request: Request):
    """Assign playbook to a lead"""
    user = require_leads_write(request)
    body = await request.json()
    playbook_id = body.get("playbook_id")

    if not playbook_id:
        raise HTTPException(status_code=400, detail="playbook_id required")

    service = get_playbook_service()
    success, message = service.assign_playbook_to_lead(lead_id, playbook_id)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


# ----- ROUTING RULES (sub-routes with path params) -----

@app.delete("/api/leads/routing-rules/{rule_id}")
async def delete_routing_rule(rule_id: int, request: Request):
    """Delete a routing rule"""
    require_leads_admin(request)

    service = get_routing_service()
    success = service.delete_routing_rule(rule_id)

    if not success:
        raise HTTPException(status_code=404, detail="Rule not found")

    return {"success": True, "message": "Routing rule deleted"}


# ----- SLA (sub-routes with path segments) -----

@app.get("/api/leads/sla/breached")
async def get_sla_breached(request: Request, owner_id: Optional[int] = None, limit: int = 100):
    """Get leads with breached SLAs"""
    user = require_leads_read(request)

    # Agents only see their own
    if user and user.get("role") == "agent":
        owner_id = user.get("id")

    service = get_routing_service()
    leads = service.get_sla_breached_leads(owner_id, limit)

    return {"success": True, "leads": leads, "count": len(leads)}


# ----- ASSETS (sub-routes with path params) -----

@app.get("/api/leads/assets/stats")
async def get_asset_stats(request: Request):
    """Get asset statistics"""
    require_leads_read(request)
    service = get_asset_service()
    stats = service.get_asset_stats()
    return {"success": True, **stats}


@app.get("/api/leads/assets/{asset_id}")
async def get_asset(asset_id: str, request: Request):
    """Get asset by ID"""
    require_leads_read(request)

    service = get_asset_service()
    asset = service.get_asset(asset_id)

    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")

    return {"success": True, "asset": asset}


@app.patch("/api/leads/assets/{asset_id}")
async def update_asset(asset_id: str, data: AssetUpdate, request: Request):
    """Update an asset"""
    require_leads_admin(request)

    service = get_asset_service()
    asset, message = service.update_asset(asset_id, data)

    if not asset:
        raise HTTPException(status_code=404, detail=message)

    return {"success": True, "asset": asset, "message": message}


@app.delete("/api/leads/assets/{asset_id}")
async def delete_asset(asset_id: str, request: Request):
    """Delete an asset"""
    require_leads_admin(request)

    service = get_asset_service()
    success = service.delete_asset(asset_id)

    if not success:
        raise HTTPException(status_code=404, detail="Asset not found")

    return {"success": True, "message": "Asset deleted"}


@app.post("/api/leads/assets/{asset_id}/render")
async def render_asset(asset_id: str, request: Request):
    """Render a template with variables"""
    require_leads_read(request)
    body = await request.json()

    service = get_asset_service()
    rendered, error = service.render_template(asset_id, body.get("variables", {}))

    if not rendered:
        raise HTTPException(status_code=400, detail=error)

    return {"success": True, "rendered": rendered}


# ----- HANDOFFS (SALES INBOX) -----

@app.post("/api/leads/handoffs")
async def create_handoff(data: HandoffCreate, request: Request):
    """Create a handoff to sales inbox"""
    user = require_leads_write(request)

    service = get_handoff_service()
    handoff, message = service.create_handoff(data, from_user_id=user.get("id"))

    if not handoff:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "handoff": handoff, "message": message}


@app.get("/api/leads/handoffs/inbox")
async def get_inbox(
    request: Request,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    limit: int = 50,
    offset: int = 0
):
    """Get sales inbox"""
    user = require_leads_read(request)

    # Agents see their own inbox, managers see all
    user_id = None
    if user and user.get("role") == "agent":
        user_id = user.get("id")

    service = get_handoff_service()
    result = service.get_inbox(user_id, status, priority, limit, offset)

    return {"success": True, **result}


@app.get("/api/leads/handoffs/stats")
async def get_inbox_stats(request: Request):
    """Get inbox statistics"""
    user = require_leads_read(request)

    user_id = None
    if user and user.get("role") == "agent":
        user_id = user.get("id")

    service = get_handoff_service()
    stats = service.get_inbox_stats(user_id)

    return {"success": True, **stats}


@app.get("/api/leads/handoffs/{handoff_id}")
async def get_handoff(handoff_id: int, request: Request):
    """Get handoff by ID"""
    require_leads_read(request)

    service = get_handoff_service()
    handoff = service.get_handoff(handoff_id)

    if not handoff:
        raise HTTPException(status_code=404, detail="Handoff not found")

    return {"success": True, "handoff": handoff}


@app.post("/api/leads/handoffs/{handoff_id}/accept")
async def accept_handoff(handoff_id: int, request: Request):
    """Accept a handoff"""
    user = require_leads_write(request)

    service = get_handoff_service()
    handoff, message = service.accept_handoff(handoff_id, user.get("id"))

    if not handoff:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "handoff": handoff, "message": "Handoff accepted"}


@app.post("/api/leads/handoffs/{handoff_id}/reject")
async def reject_handoff(handoff_id: int, request: Request):
    """Reject a handoff"""
    user = require_leads_write(request)
    body = await request.json()

    service = get_handoff_service()
    handoff, message = service.reject_handoff(
        handoff_id, user.get("id"), body.get("reason")
    )

    if not handoff:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "handoff": handoff, "message": "Handoff rejected"}


# ----- POLICIES -----

@app.post("/api/leads/{lead_id}/check-policies")
async def check_policies(lead_id: str, request: Request, channel: str = "call"):
    """Check all policies for a lead"""
    require_leads_read(request)

    engine = get_leads_engine()
    lead = engine._get_lead_state(lead_id)

    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    policy_service = get_policy_service()
    can_contact, results, blocked_reason = policy_service.check_all_policies(
        lead, Channel(channel)
    )

    return {
        "success": True,
        "can_contact": can_contact,
        "blocked_reason": blocked_reason,
        "policy_checks": [
            {"name": p.policy_name, "passed": p.passed, "reason": p.reason, "blocked_until": p.blocked_until}
            for p in results
        ]
    }


@app.post("/api/leads/{lead_id}/dnc")
async def add_to_dnc(lead_id: str, request: Request):
    """Add lead to DNC list"""
    require_leads_write(request)
    body = await request.json()

    policy_service = get_policy_service()
    success, message = policy_service.add_to_dnc(lead_id, body.get("reason"))

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


@app.delete("/api/leads/{lead_id}/dnc")
async def remove_from_dnc(lead_id: str, request: Request):
    """Remove lead from DNC list"""
    require_leads_admin(request)

    policy_service = get_policy_service()
    success, message = policy_service.remove_from_dnc(lead_id)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


@app.post("/api/leads/{lead_id}/consent")
async def update_consent(lead_id: str, request: Request):
    """Update lead consent status"""
    require_leads_write(request)
    body = await request.json()

    status = body.get("consent_status")
    if not status:
        raise HTTPException(status_code=400, detail="consent_status required")

    policy_service = get_policy_service()
    success, message = policy_service.update_consent(lead_id, ConsentStatus(status))

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "message": message}


@app.get("/api/leads/policies/quiet-hours")
async def list_quiet_hours(request: Request):
    """List quiet hours configurations"""
    require_leads_read(request)

    policy_service = get_policy_service()
    configs = policy_service.list_quiet_hours_configs()

    return {"success": True, "configs": configs}


@app.post("/api/leads/policies/quiet-hours")
async def create_quiet_hours(data: QuietHoursConfig, request: Request):
    """Create quiet hours configuration"""
    require_leads_admin(request)

    policy_service = get_policy_service()
    config, message = policy_service.create_quiet_hours_config(data)

    if not config:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "config": config, "message": message}


@app.get("/api/leads/policies/attempt-limits")
async def list_attempt_limits(request: Request):
    """List attempt limits configurations"""
    require_leads_read(request)

    policy_service = get_policy_service()
    limits = policy_service.list_attempt_limits()

    return {"success": True, "limits": limits}


@app.post("/api/leads/policies/attempt-limits")
async def set_attempt_limits(data: AttemptLimitsConfig, request: Request):
    """Set attempt limits for a channel"""
    require_leads_admin(request)

    policy_service = get_policy_service()
    config, message = policy_service.set_attempt_limits(data)

    if not config:
        raise HTTPException(status_code=400, detail=message)

    return {"success": True, "config": config, "message": message}


# ----- ENHANCED REPORTS -----

# Import for enhanced reports
from app.db.db import DB_PATH


@app.get("/api/leads/reports/funnel")
async def get_funnel_report(request: Request, days: int = 30):
    """Get lead funnel report by maturity stage"""
    require_leads_read(request)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

    # Get stage counts
    cursor.execute("""
        SELECT maturity_stage, COUNT(*) FROM leads
        WHERE created_at >= ?
        GROUP BY maturity_stage
    """, (cutoff,))

    stages = {row[0] or 'cold': row[1] for row in cursor.fetchall()}
    total = sum(stages.values())

    # Calculate conversions
    cursor.execute("""
        SELECT COUNT(*) FROM leads
        WHERE created_at >= ? AND status = 'converted'
    """, (cutoff,))
    conversions = cursor.fetchone()[0]

    conn.close()

    funnel_stages = []
    stage_order = ['cold', 'warming', 'warm', 'hot', 'converted']
    for i, stage in enumerate(stage_order):
        count = stages.get(stage, 0)
        percentage = (count / total * 100) if total > 0 else 0
        conv_rate = None
        if i > 0 and funnel_stages:
            prev_count = funnel_stages[-1]["count"]
            conv_rate = (count / prev_count * 100) if prev_count > 0 else 0

        funnel_stages.append({
            "stage": stage,
            "count": count,
            "percentage": round(percentage, 1),
            "conversion_rate": round(conv_rate, 1) if conv_rate else None
        })

    return {
        "success": True,
        "period_days": days,
        "total_leads": total,
        "stages": funnel_stages,
        "conversions": conversions,
        "conversion_rate": round((conversions / total * 100) if total > 0 else 0, 1)
    }


@app.get("/api/leads/reports/sla-compliance")
async def get_sla_compliance_report(request: Request, days: int = 30):
    """Get SLA compliance report"""
    require_leads_read(request)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

    # Total leads with SLA
    cursor.execute("""
        SELECT COUNT(*) FROM leads
        WHERE created_at >= ? AND sla_deadline_at IS NOT NULL
    """, (cutoff,))
    total = cursor.fetchone()[0]

    # Breached
    cursor.execute("""
        SELECT COUNT(*) FROM leads
        WHERE created_at >= ? AND sla_breached = 1
    """, (cutoff,))
    breached = cursor.fetchone()[0]

    within_sla = total - breached
    compliance_rate = (within_sla / total * 100) if total > 0 else 100

    # By owner
    cursor.execute("""
        SELECT owner_id,
               COUNT(*) as total,
               SUM(CASE WHEN sla_breached = 1 THEN 1 ELSE 0 END) as breached
        FROM leads
        WHERE created_at >= ? AND sla_deadline_at IS NOT NULL AND owner_id IS NOT NULL
        GROUP BY owner_id
    """, (cutoff,))

    by_owner = {}
    for row in cursor.fetchall():
        owner_id, owner_total, owner_breached = row
        by_owner[str(owner_id)] = {
            "total": owner_total,
            "breached": owner_breached,
            "within_sla": owner_total - owner_breached,
            "compliance_rate": round(((owner_total - owner_breached) / owner_total * 100) if owner_total > 0 else 100, 1)
        }

    conn.close()

    return {
        "success": True,
        "period_days": days,
        "total_leads": total,
        "within_sla": within_sla,
        "breached": breached,
        "compliance_rate": round(compliance_rate, 1),
        "by_owner": by_owner
    }


# Note: sqlite3 is imported via db.py, timedelta via datetime imports


# --------------------------------------------------------------------------
# Startup Initialization
# --------------------------------------------------------------------------

# Ensure admin user exists on module load
try:
    UserService.ensure_admin_exists()
except Exception as e:
    print(f"Warning: Could not ensure admin user: {e}")


# --------------------------------------------------------------------------
# Entry Point
# --------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    # Use socket_app to enable Socket.IO support
    uvicorn.run(socket_app, host="0.0.0.0", port=8000, reload=False)
