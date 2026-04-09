import os
import json
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from twilio.rest import Client
from pydantic import BaseModel
import requests

from app.db.db import CallDB
from services.script_manager import ScriptManager

router = APIRouter()
SCRIPT_MANAGER = ScriptManager()


class ConversationIdPayload(BaseModel):
    conversation_id: str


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

@router.get("/calls")
def get_calls(limit: int = 20):
    return {"calls": CallDB.get_recent_calls(limit)}

@router.get("/calls/{call_sid}")
def get_call(call_sid: str):
    call = CallDB.get_call(call_sid)
    if not call:
        return {"error": "Call not found"}
    return {"call": call, "messages": CallDB.get_messages(call_sid)}


@router.post("/calls/{call_sid}/conversation")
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


@router.get("/calls/{call_sid}/audio")
def get_call_audio(call_sid: str, conversation_id: Optional[str] = Query(default=None)):
    call = CallDB.get_call(call_sid)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    conv_id = conversation_id or _extract_conversation_id(call)
    if not conv_id:
        raise HTTPException(status_code=404, detail="Conversation ID not found for call")

    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="Missing ELEVENLABS_API_KEY")

    url = f"https://api.elevenlabs.io/v1/convai/conversations/{conv_id}/audio"
    headers = {
        "xi-api-key": api_key,
    }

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

@router.get("/stats")
def get_stats():
    return CallDB.get_call_stats()


@router.post("/start-call")
def start_call(script_id="banking_agent"):

    required_env = [
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_PHONE_NUMBER",
        "NGROK_URL"
    ]

    for key in required_env:
        if not os.getenv(key):
            return JSONResponse({"error": f"Missing env: {key}"}, 500)

    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_PHONE_NUMBER")
    ngrok_url = os.getenv("NGROK_URL")

    script_path = Path("scripts") / f"{script_id}.json"

    if not script_path.exists():
        return JSONResponse({"error": "Script not found"}, 404)

    script_data = json.load(open(script_path))
    to_number = script_data.get("customer_phone")

    ws_url = ngrok_url.replace("https://", "wss://")
    stream_url = f"{ws_url}/twilio-stream?script_id={script_id}"

    twiml = f"""
    <Response>
        <Connect>
            <Stream url="{stream_url}" />
        </Connect>
        <Pause length="60"/>
    </Response>
    """

    client = Client(account_sid, auth_token)
    try:
        call = client.calls.create(to=to_number, from_=from_number, twiml=twiml.strip())
    except Exception as e:
        return JSONResponse({"error": str(e)}, 500)

    return {"success": True, "call_sid": call.sid}
