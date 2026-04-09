from fastapi.staticfiles import StaticFiles

def mount_static(app):
    try:
        app.mount("/static", StaticFiles(directory="static"), name="static")
    except Exception:
        print("[WARN] Static folder not found.")
