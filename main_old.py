# app.py - COMPLETE VERSION WITH ALL APIs
"""
FastAPI Twilio integration with proper turn-taking and dynamic outbound number
"""

import os
import json
import asyncio
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request, Path as FastAPIPath
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from twilio.rest import Client
from dotenv import load_dotenv

# Load environment variables (override=True to always use .env file)
load_dotenv(override=True)

# Initialize database first
from app.db.db import init_db, CallDB
init_db()

# Core services
from call_session import CallSession, SessionManager
from services.call_processor import CallProcessor
from services.conversation_agent import CallType
from services.script_manager import ScriptManager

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

# Create Socket.IO server with CORS allowed
sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins='*',
    logger=False,
    engineio_logger=False
)

# Create FastAPI app
app = FastAPI(title="Twilio Voice Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Socket.IO event handlers
@sio.event
async def connect(sid, environ):
    print(f"[Socket.IO] Client connected: {sid}")

@sio.event
async def disconnect(sid):
    print(f"[Socket.IO] Client disconnected: {sid}")

@sio.event
async def subscribe_stats(sid):
    """Client subscribes to stats updates"""
    await sio.enter_room(sid, 'stats')
    print(f"[Socket.IO] {sid} subscribed to stats")

# Helper function to broadcast stats updates
async def broadcast_stats_update():
    """Broadcast updated stats to all subscribed clients"""
    try:
        stats = CallDB.get_call_stats()
        await sio.emit('stats_update', stats, room='stats')
    except Exception as e:
        print(f"[Socket.IO] Error broadcasting stats: {e}")

try:
    app.mount("/static", StaticFiles(directory="static"), name="static")
except Exception:
    print("⚠️ Static folder not found, dashboard won't be served")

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

        total_turns += metadata.get("turn_count", 0)
        total_questions += metadata.get("question_count", 0)
    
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

@app.delete("/api/customers/clear")
def clear_all_customers():
    """Clear all customers"""
    count = CallDB.clear_all_customers()
    return {"success": True, "deleted_count": count}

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
        script_id=request.get("script_id", "oblique_sales_english")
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
            "customer_phone": request.customer_phone
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"success": False, "error": str(e)}

@app.post("/start-call1")
def start_call1(script_id: str = "banking_agent"):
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

        script_path = Path(__file__).parent / "scripts" / f"{script_id}.json"
        print(f"📂 Loading script: {script_path.resolve()}")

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

        print(f"👤 Customer Name: {customer_name}")
        print(f"📞 Customer Phone: {to_number}")

        if not to_number:
            print("[ERROR] Missing customer_phone in JSON")
            return JSONResponse({"success": False, "error": "Missing 'customer_phone'"}, status_code=400)

        script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
        print(f"📜 Loaded script: {script_id}")

        ws_url = ngrok_url.replace("https://", "wss://")
        stream_url = f"{ws_url}/twilio-stream?script_id={script_id}"
        print("[DISCONNECTED] Stream URL:", stream_url)

        twiml = f"""
        <Response>
            <Connect>
                <Stream url="{stream_url}" />
            </Connect>
            <Pause length="60"/>
        </Response>
        """

        print("🧩 TwiML generated")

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
            print("[ERROR] Twilio API ERROR:", twilio_err)
            return JSONResponse(
                {"success": False, "error": f"Twilio API Error: {str(twilio_err)}"}, status_code=500
            )

        print(f"[OK] Twilio accepted call. Call SID: {call.sid}")
        print(f"[CALL] Outbound call initiated to {to_number}")
        print("=" * 80 + "\n")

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
        print("[FIRE] UNHANDLED ERROR in /start-call")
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
# WebSocket - Twilio Streaming
# --------------------------------------------------------------------------

@app.websocket("/twilio-stream")
async def twilio_stream(ws: WebSocket):
    await ws.accept()
    session = None
    script_id = "banking_agent"  # Default, will be updated from start event
    customer_name = "Customer"
    customer_phone = ""
    
    keepalive_running = True

    async def send_keepalive():
        while keepalive_running:
            try:
                await asyncio.sleep(10)
                await ws.send_text(json.dumps({"event": "keepalive"}))
            except Exception as e:
                print("[WARN] Keepalive error:", e)
                break

    keepalive_task = asyncio.create_task(send_keepalive())

    try:
        while True:
            try:
                raw = await ws.receive_text()
            except RuntimeError as re:
                print("[WARN] WebSocket runtime error:", re)
                break
            except Exception as e:
                print("[WARN] WebSocket receive error:", e)
                break

            try:
                data = json.loads(raw)
            except json.JSONDecodeError as jde:
                print("[WARN] JSON decode error:", jde)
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
                print("[WS] WebSocket connected")

            elif event == "start":
                call_sid = data["start"]["callSid"]
                stream_sid = data["start"]["streamSid"]
                print(f"📞 Call started: {call_sid}")

                SCRIPT_MANAGER.reload_scripts()
                script = SCRIPT_MANAGER.get_script(script_id) or SCRIPT_MANAGER.get_default_script()
                
                # Update script with customer info
                script["customer_name"] = customer_name
                script["customer_phone"] = customer_phone
                
                print(f"📋 Loaded script: {script.get('script_id', 'unknown')}")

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
                    'status': 'connected'
                })

                opening = processor.agent.get_opening_message(customer_name, customer_phone)
                await session.send_opening(opening)
                print(f"🗣 Opening sent: {opening[:60]}...")

            elif event == "media" and session:
                # DEBUG: Track audio reception
                if not hasattr(session, '_media_count'):
                    session._media_count = 0
                session._media_count += 1
                if session._media_count % 100 == 1:  # Log every 100 packets
                    print(f"[{session.call_sid}] 📥 Media #{session._media_count}, speaking={session.is_speaking()}")

                if session.is_speaking():
                    continue
                await session.handle_media(data["media"]["payload"])

            elif event == "stop":
                print("🛑 Call stopped")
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
        print("[DISCONNECTED] WebSocket disconnected")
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
        print("[ERROR] WebSocket error:", e)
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
        from db import ActionDB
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
        from pathlib import Path

        DB_PATH = Path(__file__).parent / "calls.db"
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
        from pathlib import Path
        from services.call_summary import get_summary_service

        DB_PATH = Path(__file__).parent / "calls.db"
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





# --------------------------------------------------------------------------
# Entry Point
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
