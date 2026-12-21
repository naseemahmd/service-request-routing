"""
NLP Classification Service
---------------------------
Consumes complaints from RabbitMQ.
Classifies each complaint into a department using TF-IDF + Logistic Regression.
Sends result to the Routing Service.

Port: 8002
Model: trained TF-IDF + Logistic Regression (see notebooks/03_model_training.ipynb)
"""

import os
import json
import time
import logging
import joblib
import asyncio
import aio_pika
import httpx
from fastapi import FastAPI
from pydantic import BaseModel
from contextlib import asynccontextmanager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
ROUTING_SERVICE_URL = os.getenv("ROUTING_SERVICE_URL", "http://localhost:8003")
MODEL_PATH = os.getenv("MODEL_PATH", "./models/classifier.pkl")
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.6"))
QUEUE_NAME = "complaint_queue"

# Load model at startup
model = None
vectorizer = None
department_labels = None

# When this is True the service pretends the model is broken.
# I use it to demo the Circuit Breaker in the routing service.
fail_mode = False


def load_model():
    global model, vectorizer, department_labels
    try:
        bundle = joblib.load(MODEL_PATH)
        vectorizer = bundle["vectorizer"]
        model = bundle["classifier"]
        department_labels = bundle["labels"]
        logger.info(f"Model loaded. Departments: {department_labels}")
    except FileNotFoundError:
        logger.warning(f"Model file not found at {MODEL_PATH}. Run notebooks/03_model_training.ipynb first.")


def predict(text: str) -> dict:
    """
    Classify complaint text into a department.
    Returns department label + confidence score.
    If confidence < threshold, flags for human review.
    """
    # department = None tells the routing service that the NLP step failed
    if fail_mode:
        logger.warning("fail mode is on, not classifying")
        return {"department": None, "confidence": None, "needs_review": True}

    if model is None or vectorizer is None:
        return {"department": None, "confidence": None, "needs_review": True}

    try:
        features = vectorizer.transform([text])
        probabilities = model.predict_proba(features)[0]
    except Exception as e:
        logger.error(f"Model failed on this text: {e}")
        return {"department": None, "confidence": None, "needs_review": True}

    max_prob = float(probabilities.max())
    predicted_label = department_labels[probabilities.argmax()]

    needs_review = max_prob < CONFIDENCE_THRESHOLD

    return {
        "department": predicted_label,
        "confidence": round(max_prob, 4),
        "needs_review": needs_review,
        "all_scores": {
            label: round(float(prob), 4)
            for label, prob in zip(department_labels, probabilities)
        }
    }


async def process_message(message: aio_pika.IncomingMessage):
    """Consume one complaint from the queue, classify it, forward result."""
    async with message.process():
        data = json.loads(message.body.decode())
        logger.info(f"Processing complaint {data['complaint_id']}")

        prediction = predict(data["clean_text"])

        result = {**data, **prediction}
        result["classified_at"] = time.time()

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(f"{ROUTING_SERVICE_URL}/route", json=result)
        except Exception as e:
            logger.error(f"Failed to forward to routing service: {e}")


async def consume_queue():
    """Long-running queue consumer."""
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=5)
    queue = await channel.declare_queue(QUEUE_NAME, durable=True)
    await queue.consume(process_message)
    logger.info("NLP Service is consuming from queue...")
    await asyncio.Future()  # run forever


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_model()
    asyncio.create_task(consume_queue())
    yield


app = FastAPI(title="NLP Classification Service", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "nlp-service",
        "model_loaded": model is not None,
        "confidence_threshold": CONFIDENCE_THRESHOLD,
        "fail_mode": fail_mode,
    }


# Turn fail mode on or off, e.g. {"on": true}. Only for testing the Circuit Breaker.
@app.post("/fail-mode")
def set_fail_mode(body: dict):
    global fail_mode
    fail_mode = body.get("on", False)
    logger.warning(f"fail mode set to {fail_mode}")
    return {"fail_mode": fail_mode}


@app.post("/classify")
def classify(body: dict):
    """Direct classification endpoint (for testing, bypasses queue)."""
    text = body.get("text", "")
    return predict(text)
