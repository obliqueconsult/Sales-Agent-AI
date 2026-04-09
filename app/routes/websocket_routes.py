import json
import asyncio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.sessions import SessionManager
from app.core.sessions import CallSession
from app.services.call_processor import CallProcessor
from app.services.conversation_agent import CallType
from app.services.script_manager import ScriptManager

router = APIRouter()
SESSIONS = SessionManager()
SCRIPT_MANAGER = ScriptManager()

@router.websocket("/twilio-stream")
async def twilio_stream(ws: WebSocket):
    await ws.accept()

    session = None
    keepalive = True

    async def keepalive_loop():
        while keepalive:
            await asyncio.sleep(10)
            await ws.send_text(json.dumps({"event": "keepalive"}))

    task = asyncio.create_task(keepalive_loop())

    try:
        while True:
            raw = await ws.receive_text()
            data = json.loads(raw)
            event = data.get("event")

            if event == "start":
                call_sid = data["start"]["callSid"]
                stream_sid = data["start"]["streamSid"]

                processor = CallProcessor(CallType.OUTBOUND, {}, call_sid)
                session = CallSession(ws, stream_sid, call_sid, processor)
                SESSIONS.add(session)

            elif event == "media" and session:
                await session.handle_media(data["media"]["payload"])

            elif event == "stop":
                if session:
                    session.processor.close("completed")
                    SESSIONS.remove(session.stream_sid)
                break

    except WebSocketDisconnect:
        pass

    finally:
        keepalive = False
        task.cancel()
        if session:
            SESSIONS.remove(session.stream_sid)
