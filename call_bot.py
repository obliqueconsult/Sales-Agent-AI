"""
ElevenLabs Voice Agent WebSocket Proxy Server
Direct WebSocket connection - handles multiple concurrent users.
"""

import asyncio
import json
import uuid
from typing import Dict, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
import uvicorn
import websockets

# Configuration
ELEVENLABS_API_KEY = ""
AGENT_ID = ""
SERVER_HOST = "0.0.0.0"
SERVER_PORT = 8000
ELEVENLABS_WS_URL = f"wss://api.elevenlabs.io/v1/convai/conversation?agent_id={AGENT_ID}"

app = FastAPI(title="ElevenLabs Voice Agent Proxy")
active_sessions: Dict[str, "SessionManager"] = {}


class SessionManager:
    """Manages individual user session with ElevenLabs."""
    
    def __init__(self, session_id: str, client_ws: WebSocket, customer_name: str):
        self.session_id = session_id
        self.client_ws = client_ws
        self.customer_name = customer_name
        self.elevenlabs_ws: Optional[websockets.WebSocketClientProtocol] = None
        self.is_active = False
        
    async def connect_to_elevenlabs(self):
        """Connect to ElevenLabs WebSocket."""
        try:
            print(f"🔄 Session {self.session_id}: Connecting to {ELEVENLABS_WS_URL}")
            print(f"🔑 Using API key: {ELEVENLABS_API_KEY[:10]}...")
            
            headers = {"xi-api-key": ELEVENLABS_API_KEY}
            self.elevenlabs_ws = await websockets.connect(
                ELEVENLABS_WS_URL,
                additional_headers=headers,  # Changed from extra_headers
                ping_interval=20,
                ping_timeout=10
            )
            self.is_active = True
            print(f"✅ Session {self.session_id}: Connected to ElevenLabs")
            return True
        except websockets.exceptions.InvalidStatusCode as e:
            print(f"❌ Session {self.session_id}: Invalid status code {e.status_code}")
            print(f"   Response headers: {e.headers}")
            return False
        except Exception as e:
            print(f"❌ Session {self.session_id}: Failed to connect - {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    async def send_initiation_data(self):
        """Send conversation initiation with dynamic variables."""
        try:
            initiation_message = {
                "type": "conversation_initiation_client_data",
                "dynamic_variables": {
                    "customer_name": self.customer_name
                }
            }
            await self.elevenlabs_ws.send(json.dumps(initiation_message))
            print(f"✅ Session {self.session_id}: Sent customer_name={self.customer_name}")
        except Exception as e:
            print(f"❌ Session {self.session_id}: Error sending initiation - {e}")
    
    async def forward_client_to_elevenlabs(self):
        """Forward messages from client to ElevenLabs."""
        try:
            while self.is_active:
                data = await self.client_ws.receive_json()
                msg_type = data.get("type")
                
                if msg_type == "audio":
                    # Forward audio chunk
                    message = {"user_audio_chunk": data.get("data")}
                    await self.elevenlabs_ws.send(json.dumps(message))
                
                elif msg_type == "text":
                    # Forward text message
                    message = {"type": "user_message", "text": data.get("content")}
                    await self.elevenlabs_ws.send(json.dumps(message))
                
                elif msg_type == "pong":
                    # Forward pong response
                    await self.elevenlabs_ws.send(json.dumps(data))
                
                elif msg_type == "end_session":
                    self.is_active = False
                    break
                    
        except WebSocketDisconnect:
            self.is_active = False
        except Exception as e:
            print(f"❌ Session {self.session_id}: Client forward error - {e}")
            self.is_active = False
    
    async def forward_elevenlabs_to_client(self):
        """Forward messages from ElevenLabs to client."""
        try:
            async for message in self.elevenlabs_ws:
                if not self.is_active:
                    break
                
                data = json.loads(message)
                
                # Handle different message types
                if "audio_event" in data:
                    # Agent audio response
                    audio_data = data["audio_event"].get("audio_base_64", "")
                    await self.client_ws.send_json({
                        "type": "audio",
                        "data": audio_data
                    })
                
                elif data.get("type") == "conversation_initiation_metadata":
                    conv_id = data.get("conversation_initiation_metadata_event", {}).get("conversation_id")
                    print(f"🎬 Session {self.session_id}: Conversation {conv_id}")
                    await self.client_ws.send_json({
                        "type": "conversation_started",
                        "conversation_id": conv_id
                    })
                
                elif data.get("type") == "agent_response":
                    text = data.get("agent_response_event", {}).get("agent_response", "")
                    print(f"🤖 Agent ({self.session_id}): {text}")
                    await self.client_ws.send_json({
                        "type": "agent_response",
                        "text": text
                    })
                
                elif data.get("type") == "user_transcript":
                    text = data.get("user_transcription_event", {}).get("user_transcript", "")
                    print(f"👤 User ({self.session_id}): {text}")
                    await self.client_ws.send_json({
                        "type": "user_transcript",
                        "text": text
                    })
                
                elif data.get("type") == "interruption":
                    print(f"⚠️  Session {self.session_id}: Interrupted")
                    await self.client_ws.send_json({"type": "interruption"})
                
                elif data.get("type") == "ping":
                    # Respond to ping
                    event_id = data.get("ping_event", {}).get("event_id")
                    pong = {"type": "pong", "event_id": event_id}
                    await self.elevenlabs_ws.send(json.dumps(pong))
                
        except websockets.exceptions.ConnectionClosed:
            self.is_active = False
        except Exception as e:
            print(f"❌ Session {self.session_id}: ElevenLabs forward error - {e}")
            self.is_active = False
    
    async def cleanup(self):
        """Clean up session resources."""
        self.is_active = False
        if self.elevenlabs_ws:
            await self.elevenlabs_ws.close()
        print(f"🧹 Session {self.session_id}: Cleaned up")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, name: Optional[str] = Query(default="James")):
    """
    WebSocket endpoint for voice agent connection.
    Query params: ?name=CustomerName
    """
    session_id = str(uuid.uuid4())
    await websocket.accept()
    print(f"\n🔌 [CONNECT] {session_id} (name: {name})")
    
    session = SessionManager(session_id, websocket, name)
    active_sessions[session_id] = session
    
    try:
        # Connect to ElevenLabs
        if not await session.connect_to_elevenlabs():
            await websocket.send_json({"type": "error", "message": "Failed to connect to ElevenLabs"})
            return
        
        # Send initiation data with customer name
        await session.send_initiation_data()
        
        # Notify client
        await websocket.send_json({
            "type": "session_started",
            "session_id": session_id,
            "customer_name": name
        })
        
        # Start bidirectional forwarding
        client_task = asyncio.create_task(session.forward_client_to_elevenlabs())
        elevenlabs_task = asyncio.create_task(session.forward_elevenlabs_to_client())
        
        # Wait for either to complete
        done, pending = await asyncio.wait(
            [client_task, elevenlabs_task],
            return_when=asyncio.FIRST_COMPLETED
        )
        
        # Cancel remaining
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
                
    except WebSocketDisconnect:
        print(f"🔌 [DISCONNECT] {session_id}")
    except Exception as e:
        print(f"❌ [ERROR] {session_id}: {e}")
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except:
            pass
    finally:
        await session.cleanup()
        active_sessions.pop(session_id, None)
        print(f"📊 Active sessions: {len(active_sessions)}")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "active_sessions": len(active_sessions)
    }


@app.get("/stats")
async def get_stats():
    """Get server statistics."""
    sessions_info = [
        {
            "session_id": sid,
            "customer_name": session.customer_name,
            "is_active": session.is_active
        }
        for sid, session in active_sessions.items()
    ]
    return {
        "active_sessions": len(active_sessions),
        "sessions": sessions_info
    }


@app.on_event("startup")
async def startup_event():
    """Server startup."""
    print("\n" + "="*60)
    print("🚀 ElevenLabs Voice Agent Proxy Server")
    print("="*60)
    print(f"Agent ID: {AGENT_ID}")
    print(f"WebSocket: ws://{SERVER_HOST}:{SERVER_PORT}/ws")
    print(f"  • Default: ws://localhost:8000/ws")
    print(f"  • Custom: ws://localhost:8000/ws?name=Sarah")
    print(f"Health: http://localhost:8000/health")
    print(f"Stats: http://localhost:8000/stats")
    print("="*60 + "\n")


@app.on_event("shutdown")
async def shutdown_event():
    """Server shutdown."""
    print("\n🛑 Shutting down...")
    for session_id, session in list(active_sessions.items()):
        await session.cleanup()
    print("✅ All sessions cleaned up")


if __name__ == "__main__":
    # Validate configuration
    if ELEVENLABS_API_KEY == "your_api_key_here" or AGENT_ID == "your_agent_id_here":
        print("❌ Error: Configure ELEVENLABS_API_KEY and AGENT_ID")
        print("\nGet your credentials:")
        print("1. API Key: https://elevenlabs.io/app/settings/api-keys")
        print("2. Agent ID: https://elevenlabs.io/app/conversational-ai")
        exit(1)
    
    # Run server
    uvicorn.run(app, host=SERVER_HOST, port=SERVER_PORT, log_level="info")