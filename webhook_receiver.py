"""
Local webhook receiver for testing llmgate alerts.
Run: python webhook_receiver.py
"""
import json
from datetime import datetime
from fastapi import FastAPI, Request
import uvicorn

app = FastAPI()

@app.post("/alert")
async def receive_alert(request: Request):
    payload = await request.json()
    print("\n" + "=" * 50)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] ALERT RECEIVED")
    print("=" * 50)
    print(json.dumps(payload, indent=2))
    print("=" * 50)
    return {"status": "received"}

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9090, log_level="warning")
