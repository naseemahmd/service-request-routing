"""
API Gateway Service
-------------------
Single entry point for all citizen service requests.
Handles basic validation, rate limiting, and forwards to Validation Service.

Port: 8000
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
import os
import time
from collections import defaultdict

app = FastAPI(title="API Gateway", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

VALIDATION_SERVICE_URL = os.getenv("VALIDATION_SERVICE_URL", "http://localhost:8001")

# Simple in-memory rate limiter (per IP, max 10 requests per minute)
request_counts = defaultdict(list)
RATE_LIMIT = 10
RATE_WINDOW = 60  # seconds


class ComplaintRequest(BaseModel):
    complaint_text: str
    citizen_id: str | None = None
    region: str | None = None


def is_rate_limited(ip: str) -> bool:
    now = time.time()
    request_counts[ip] = [t for t in request_counts[ip] if now - t < RATE_WINDOW]
    if len(request_counts[ip]) >= RATE_LIMIT:
        return True
    request_counts[ip].append(now)
    return False


@app.get("/health")
def health():
    return {"status": "ok", "service": "api-gateway"}


@app.post("/submit")
async def submit_complaint(request: Request, body: ComplaintRequest):
    """
    Main endpoint. Citizens submit their complaint here.
    Returns an immediate acknowledgement — actual routing happens async.
    """
    client_ip = request.client.host

    # Rate limiting check
    if is_rate_limited(client_ip):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")

    # Basic input check before forwarding
    if not body.complaint_text or len(body.complaint_text.strip()) < 10:
        raise HTTPException(status_code=400, detail="Complaint text is too short. Please provide more detail.")

    # Forward to Validation Service
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{VALIDATION_SERVICE_URL}/validate",
                json=body.model_dump()
            )
            # validation said no (e.g. only numbers) - pass its reason back to the citizen
            if response.status_code == 422:
                raise HTTPException(status_code=422, detail=response.json().get("detail"))
            response.raise_for_status()
            return {
                "status": "received",
                "message": "Your complaint has been received and is being processed.",
                "data": response.json()
            }
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Validation service unavailable: {str(e)}")


@app.get("/")
def root():
    return {
        "service": "Citizen Service Request Routing System",
        "version": "1.0.0",
        "endpoints": {
            "submit": "POST /submit",
            "health": "GET /health"
        }
    }
