import csv
from io import StringIO
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import StreamingResponse

router = APIRouter()
CUSTOMERS = []

@router.post("/upload-customers")
async def upload(file: UploadFile = File(...)):
    text = (await file.read()).decode()
    reader = csv.DictReader(StringIO(text))

    required = ["name", "phone", "email", "company", "language"]
    if not all(field in reader.fieldnames for field in required):
        raise HTTPException(400, f"Missing {required}")

    CUSTOMERS.clear()
    for row in reader:
        CUSTOMERS.append({
            "name": row["name"], "phone": row["phone"],
            "email": row["email"], "company": row["company"],
            "language": row["language"]
        })

    return {"count": len(CUSTOMERS), "customers": CUSTOMERS}

@router.get("/customers")
def all_customers():
    return {"customers": CUSTOMERS}

@router.delete("/customers/{idx}")
def delete(idx: int):
    if 0 <= idx < len(CUSTOMERS):
        return {"deleted": CUSTOMERS.pop(idx)}
    raise HTTPException(404)

@router.get("/download-template")
def template():
    content = (
        "name,phone,email,company,language\n"
        "Ahmed,+971501234567,ahmed@example.com,Tech,en\n"
    )
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=customers_template.csv"}
    )
