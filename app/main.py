from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.static_mount import mount_static
from app.core.sessions import SessionManager
from app.core.config import load_env

from app.routes.root_routes import router as root_router
from app.routes.call_routes import router as call_router
from app.routes.websocket_routes import router as ws_router
from app.routes.update_routes import router as update_router
from app.routes.customer_routes import router as customer_router

# Load env variables
load_env()

# Global session manager
SESSIONS = SessionManager()

app = FastAPI(title="Twilio Voice Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static folder
mount_static(app)

# Routers
app.include_router(root_router)
app.include_router(call_router)
app.include_router(customer_router)
app.include_router(update_router)
app.include_router(ws_router)
