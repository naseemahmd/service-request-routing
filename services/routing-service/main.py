"""
Routing & Business Logic Service
----------------------------------
Receives classified complaints from the NLP Service.
Applies business rules + Circuit Breaker + Redis caching.
Makes the final routing decision.

Port: 8003

Key patterns:
- Circuit Breaker: if NLP fails 3x, switch to keyword fallback routing
- Redis: cache recent routing decisions + track department workload
- Separation of Concerns: ML prediction (NLP Service) is separate from business logic (here)
"""

import os
import json
import time
import logging
import redis.asyncio as aioredis
from fastapi import FastAPI
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Routing Service", version="1.0.0")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
CIRCUIT_BREAKER_THRESHOLD = int(os.getenv("CIRCUIT_BREAKER_THRESHOLD", "3"))
CACHE_TTL = 300  # seconds

# Circuit breaker state (in-memory for simplicity)
# closed    = normal, use the NLP result
# open      = NLP failed 3 times in a row, use keyword fallback for 60 seconds
# half_open = 60 seconds are up, give NLP one more try
circuit_state = {
    "failures": 0,
    "open": False,
    "half_open": False,
    "opened_at": None,
    "reset_timeout": 60,  # try again after 60 seconds
}

# Keyword fallback routing (used when Circuit Breaker is open).
KEYWORD_RULES = {
    "credit report": "Credit Reporting",
    "credit bureau": "Credit Reporting",
    "student loan": "Student Loans",
    "payday loan": "Payday & Personal Loans",
    "title loan": "Payday & Personal Loans",
    "money transfer": "Money Transfers",
    "wire transfer": "Money Transfers",
    "debt collector": "Debt Collection",
    "mortgage": "Mortgage",
    "escrow": "Mortgage",
    "foreclosure": "Mortgage",
    "credit card": "Credit Card",
    "prepaid card": "Credit Card",
    "car loan": "Consumer & Vehicle Loans",
    "auto loan": "Consumer & Vehicle Loans",
    "vehicle": "Consumer & Vehicle Loans",
    "checking account": "Banking",
    "savings account": "Banking",
    "bank account": "Banking",
    "overdraft": "Banking",
    "collection": "Debt Collection",
    "debt": "Debt Collection",
    "loan": "Consumer & Vehicle Loans",
}


def keyword_fallback(text: str) -> str:
    """Simple keyword-based routing used when NLP service is down."""
    text_lower = text.lower()
    for keyword, department in KEYWORD_RULES.items():
        if keyword in text_lower:
            return department
    return "General Enquiries"


def check_circuit_breaker() -> bool:
    """Returns True if circuit is open (NLP unavailable)."""
    if not circuit_state["open"]:
        return False
    # After the timeout, go half-open and let the next complaint try NLP again
    if time.time() - circuit_state["opened_at"] > circuit_state["reset_timeout"]:
        logger.info("Circuit Breaker: half-open, trying NLP again")
        circuit_state["open"] = False
        circuit_state["half_open"] = True
        return False
    return True


def record_nlp_failure():
    circuit_state["failures"] += 1
    # in half-open one failure is enough to open it again
    if circuit_state["half_open"] or circuit_state["failures"] >= CIRCUIT_BREAKER_THRESHOLD:
        circuit_state["open"] = True
        circuit_state["half_open"] = False
        circuit_state["opened_at"] = time.time()
        logger.warning(f"Circuit Breaker OPEN after {circuit_state['failures']} failures. Using fallback routing.")


def record_nlp_success():
    if circuit_state["half_open"]:
        logger.info("Circuit Breaker: NLP worked again, closing")
    circuit_state["failures"] = 0
    circuit_state["open"] = False
    circuit_state["half_open"] = False


class RoutingInput(BaseModel):
    complaint_id: str
    clean_text: str
    department: str | None = None
    confidence: float | None = None
    needs_review: bool = False
    citizen_id: str | None = None
    region: str | None = None
    original_text: str | None = None
    queued_at: float | None = None
    classified_at: float | None = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "routing-service",
        "circuit_breaker_open": circuit_state["open"],
        "circuit_breaker_half_open": circuit_state["half_open"],
        "nlp_failures": circuit_state["failures"],
    }


@app.post("/route")
async def route_complaint(body: RoutingInput):
    """
    Makes the final routing decision.
    Uses NLP result if confidence is good, keyword fallback if circuit is open.
    """
    redis_client = aioredis.from_url(REDIS_URL)

    # Determine routing method
    if check_circuit_breaker():
        # Circuit Breaker is open - do not trust NLP, use fallback.
        # No failure is counted here, so the 60 second timer keeps running.
        final_department = keyword_fallback(body.clean_text)
        routing_method = "keyword_fallback"
    elif body.department is None:
        # NLP failed on this complaint - count it and use fallback
        record_nlp_failure()
        final_department = keyword_fallback(body.clean_text)
        routing_method = "keyword_fallback"
    elif body.needs_review:
        # NLP confidence too low
        final_department = "Human Review Queue"
        routing_method = "low_confidence_flagged"
        record_nlp_success()
    else:
        # Normal NLP routing
        final_department = body.department
        routing_method = "nlp_classifier"
        record_nlp_success()

    result = {
        "complaint_id": body.complaint_id,
        "routed_to": final_department,
        "routing_method": routing_method,
        "nlp_confidence": body.confidence,
        "nlp_department": body.department,
        "timestamp": time.time(),
        "queued_at": body.queued_at,
        "classified_at": body.classified_at,
    }

    # Cache the routing decision
    await redis_client.setex(
        f"routing:{body.complaint_id}",
        CACHE_TTL,
        json.dumps(result)
    )

    # Keep the last 50 decisions for the admin page
    recent = dict(result)
    if body.original_text:
        recent["text_preview"] = body.original_text[:120]
    else:
        recent["text_preview"] = body.clean_text[:120]
    await redis_client.lpush("recent_routes", json.dumps(recent))
    await redis_client.ltrim("recent_routes", 0, 49)

    # Increment department workload counter
    await redis_client.incr(f"workload:{final_department}")

    await redis_client.aclose()

    logger.info(f"Routed {body.complaint_id} → {final_department} via {routing_method}")
    return result


@app.get("/status/{complaint_id}")
async def get_routing_status(complaint_id: str):
    """Look up a routing decision by complaint ID (from cache)."""
    redis_client = aioredis.from_url(REDIS_URL)
    cached = await redis_client.get(f"routing:{complaint_id}")
    await redis_client.aclose()

    if not cached:
        return {"status": "not_found", "complaint_id": complaint_id}
    return json.loads(cached)


@app.get("/workload")
async def get_department_workload():
    """Returns current request count per department (from Redis)."""
    redis_client = aioredis.from_url(REDIS_URL)
    keys = await redis_client.keys("workload:*")
    workload = {}
    for key in keys:
        dept = key.decode().replace("workload:", "")
        count = await redis_client.get(key)
        workload[dept] = int(count)
    await redis_client.aclose()
    return workload
