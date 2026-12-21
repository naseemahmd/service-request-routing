"""
Live checks used by the portal and admin pages.
- asks the RabbitMQ management API how the complaint queue is doing
- pings /health on every service
"""

import os
import httpx

RABBITMQ_API_URL = os.getenv("RABBITMQ_API_URL", "http://localhost:15672")
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASS = os.getenv("RABBITMQ_PASS", "guest")
QUEUE_NAME = "complaint_queue"

SERVICES = {
    "api-gateway": os.getenv("GATEWAY_URL", "http://localhost:8000"),
    "validation-service": os.getenv("VALIDATION_SERVICE_URL", "http://localhost:8001"),
    "nlp-service": os.getenv("NLP_SERVICE_URL", "http://localhost:8002"),
    "routing-service": os.getenv("ROUTING_SERVICE_URL", "http://localhost:8003"),
}


# get the numbers for complaint_queue from RabbitMQ
# (%2F is the default "/" vhost)
async def get_queue_stats():
    url = RABBITMQ_API_URL + "/api/queues/%2F/" + QUEUE_NAME
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(url, auth=(RABBITMQ_USER, RABBITMQ_PASS))
    except Exception:
        return {"reachable": False}

    if r.status_code != 200:
        return {"reachable": False, "error": "RabbitMQ answered " + str(r.status_code)}

    data = r.json()
    stats = data.get("message_stats", {})
    return {
        "reachable": True,
        "waiting": data.get("messages_ready", 0),
        "being_processed": data.get("messages_unacknowledged", 0),
        "consumers": data.get("consumers", 0),
        "total_published": stats.get("publish", 0),
        "total_done": stats.get("ack", 0),
        "publish_rate": round(stats.get("publish_details", {}).get("rate", 0), 2),
        "done_rate": round(stats.get("ack_details", {}).get("rate", 0), 2),
    }


# call /health on each service, "up" or "down"
async def check_services():
    results = {}
    async with httpx.AsyncClient(timeout=1.0) as client:
        for name in SERVICES:
            try:
                r = await client.get(SERVICES[name] + "/health")
                if r.status_code == 200:
                    results[name] = "up"
                else:
                    results[name] = "down"
            except Exception:
                results[name] = "down"
    return results
