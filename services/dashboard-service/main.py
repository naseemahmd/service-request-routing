"""
Dashboard & Monitoring Service
--------------------------------
Reads routing stats from Redis.
Exposes endpoints for live monitoring — department workload,
circuit breaker status, routing method breakdown, SLA alerts.

Port: 8004
"""

import os
import json
import logging
import redis.asyncio as aioredis
import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Dashboard Service", version="1.0.0")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
ROUTING_SERVICE_URL = os.getenv("ROUTING_SERVICE_URL", "http://localhost:8003")
SLA_ALERT_THRESHOLD = int(os.getenv("SLA_ALERT_THRESHOLD", "50"))  # alert if dept > 50 open requests


@app.get("/health")
def health():
    return {"status": "ok", "service": "dashboard-service"}


@app.get("/stats")
async def get_stats():
    """Returns live stats: department workload + circuit breaker status."""
    redis_client = aioredis.from_url(REDIS_URL)

    # Department workload
    keys = await redis_client.keys("workload:*")
    workload = {}
    alerts = []
    for key in keys:
        dept = key.decode().replace("workload:", "")
        count = int(await redis_client.get(key))
        workload[dept] = count
        if count > SLA_ALERT_THRESHOLD:
            alerts.append({"department": dept, "count": count, "message": "High workload — SLA risk"})

    await redis_client.aclose()

    # Circuit breaker status from routing service
    circuit_status = {"open": False, "nlp_failures": 0}
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{ROUTING_SERVICE_URL}/health")
            data = r.json()
            circuit_status = {
                "open": data.get("circuit_breaker_open", False),
                "nlp_failures": data.get("nlp_failures", 0),
            }
    except Exception:
        circuit_status["error"] = "Could not reach routing service"

    return {
        "department_workload": workload,
        "circuit_breaker": circuit_status,
        "sla_alerts": alerts,
        "total_routed": sum(workload.values()),
    }


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """HTML dashboard page, built from the same numbers as /stats."""
    stats = await get_stats()

    # circuit breaker card
    if "error" in stats["circuit_breaker"]:
        breaker_html = '<div class="card alert"><strong>Circuit Breaker:</strong> could not reach the routing service</div>'
    elif stats["circuit_breaker"]["open"]:
        breaker_html = '<div class="card open"><strong>Circuit Breaker: OPEN</strong> - NLP is failing, complaints are routed by keyword fallback</div>'
    else:
        breaker_html = '<div class="card ok"><strong>Circuit Breaker: closed</strong> - complaints are routed by the NLP model</div>'

    # one table row per department, busiest first
    rows = ""
    workload = stats["department_workload"]
    for dept in sorted(workload, key=workload.get, reverse=True):
        rows = rows + "<tr><td>" + dept + "</td><td>" + str(workload[dept]) + "</td></tr>"
    if rows == "":
        rows = '<tr><td colspan="2">No complaints routed yet</td></tr>'

    # SLA alerts
    alerts_html = ""
    for alert in stats["sla_alerts"]:
        alerts_html = alerts_html + '<div class="card alert">' + alert["department"] + ": " + str(alert["count"]) + " open requests - " + alert["message"] + "</div>"

    return """
    <html>
    <head>
        <title>Routing System Dashboard</title>
        <meta http-equiv="refresh" content="10">
        <style>
            body { font-family: Arial, sans-serif; padding: 2rem; background: #f5f5f5; }
            h1 { color: #1F3864; }
            .card { background: white; padding: 1rem 1.5rem; border-radius: 8px;
                    margin-bottom: 1rem; box-shadow: 0 1px 4px rgba(0,0,0,0.1); }
            .alert { background: #fff3cd; border-left: 4px solid #ffc107; }
            .ok { background: #d4edda; border-left: 4px solid #28a745; }
            .open { background: #f8d7da; border-left: 4px solid #dc3545; }
            table { border-collapse: collapse; background: white; }
            td, th { padding: 0.5rem 1.5rem; border-bottom: 1px solid #ddd; text-align: left; }
        </style>
    </head>
    <body>
        <h1>Citizen Service Request Routing Dashboard</h1>
        <p>Auto-refreshes every 10 seconds. <a href="/stats">View raw JSON stats</a></p>
        <div class="card"><strong>Total complaints routed:</strong> """ + str(stats["total_routed"]) + """</div>
        """ + breaker_html + alerts_html + """
        <h2>Workload per department</h2>
        <table>
            <tr><th>Department</th><th>Complaints</th></tr>
            """ + rows + """
        </table>
    </body>
    </html>
    """
