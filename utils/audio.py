# utils/audio.py
import base64
import audioop

def mulaw_to_pcm16(payload_b64: str) -> bytes:
    """Twilio sends audio/x-mulaw base64 frames → convert to PCM16 bytes."""
    mulaw = base64.b64decode(payload_b64)
    pcm16 = audioop.ulaw2lin(mulaw, 2)  # ← REMOVED ", _"
    return pcm16