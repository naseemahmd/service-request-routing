"""
Validation & Preprocessing Service
------------------------------------
Cleans and validates incoming complaint text.
Publishes validated requests to RabbitMQ for async processing.

Port: 8001
"""

import re
import time
import uuid
import json
import os
import logging
import aio_pika
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Validation Service", version="1.0.0")

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
QUEUE_NAME = "complaint_queue"


class ComplaintRequest(BaseModel):
    complaint_text: str
    citizen_id: str | None = None
    region: str | None = None


def preprocess_text(text: str) -> str:
    """Clean complaint text for NLP processing."""
    text = text.lower()
    text = re.sub(r'x{2,}', ' ', text)         # drop CFPB-style redactions (xxxx)
    text = re.sub(r'[^a-z0-9\s]', '', text)    # remove punctuation
    text = re.sub(r'\s+', ' ', text).strip()   # collapse whitespace
    return text


def validate_complaint(text: str) -> tuple[bool, str]:
    """Check if the complaint text is usable."""
    if len(text.strip()) < 10:
        return False, "Complaint is too short."
    if len(text.strip()) > 5000:
        return False, "Complaint exceeds maximum length of 5000 characters."
    if text.strip().isdigit():
        return False, "Complaint must contain actual text, not just numbers."
    return True, "OK"


async def publish_to_queue(message: dict):
    """Send validated complaint to RabbitMQ."""
    try:
        connection = await aio_pika.connect_robust(RABBITMQ_URL)
        async with connection:
            channel = await connection.channel()
            queue = await channel.declare_queue(QUEUE_NAME, durable=True)
            await channel.default_exchange.publish(
                aio_pika.Message(
                    body=json.dumps(message).encode(),
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=QUEUE_NAME,
            )
        logger.info(f"Published complaint {message['complaint_id']} to queue.")
    except Exception as e:
        logger.error(f"Failed to publish to RabbitMQ: {e}")
        raise


@app.get("/health")
def health():
    return {"status": "ok", "service": "validation-service"}


@app.post("/validate")
async def validate(body: ComplaintRequest):
    """
    Validates and preprocesses the complaint, then pushes to RabbitMQ.
    Returns a complaint_id for tracking.
    """
    # Validate
    is_valid, reason = validate_complaint(body.complaint_text)
    if not is_valid:
        raise HTTPException(status_code=422, detail=reason)

    # Preprocess
    clean_text = preprocess_text(body.complaint_text)

    # Build message
    complaint_id = str(uuid.uuid4())
    message = {
        "complaint_id": complaint_id,
        "original_text": body.complaint_text,
        "clean_text": clean_text,
        "citizen_id": body.citizen_id,
        "region": body.region,
        "queued_at": time.time(),  # so the portal can show how long it waited in the queue
    }

    # Publish to queue
    await publish_to_queue(message)

    return {
        "complaint_id": complaint_id,
        "status": "queued",
        "clean_text_preview": clean_text[:100] + "..." if len(clean_text) > 100 else clean_text,
    }
