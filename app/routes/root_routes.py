from fastapi import APIRouter
from fastapi.responses import FileResponse
from app.core.sessions import SessionManager

router = APIRouter()
SESSIONS = SessionManager()

@router.get("/")
def root():
    try:
        return FileResponse("static/login.html")
    except:
        return {"status": "running"}

@router.get("/health")
def health():
    return {"ok": True, "sessions": SESSIONS.count()}
