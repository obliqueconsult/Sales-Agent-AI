import json
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()
BANKING_PATH = Path("scripts/banking_agent.json")

@router.post("/update_banking_agent")
async def update_agent(request: Request):
    data = await request.json()

    if not BANKING_PATH.exists():
        raise HTTPException(404, "banking_agent.json missing")

    config = json.load(open(BANKING_PATH))
    config["customer_name"] = data.get("customer_name", config["customer_name"])
    config["customer_phone"] = data.get("customer_phone", config["customer_phone"])

    json.dump(config, open(BANKING_PATH, "w"), indent=2)
    return {"updated": config}
