# Load test for the whole pipeline.
#
# It sends real complaints from the test set (data/processed/test.csv, made by notebook 02)
# into the system, waits until each one has a routing decision, and measures:
#   - submit time:      how long the validation service takes to answer
#   - pipeline latency: from entering the queue (queued_at) to the routing decision (timestamp)
#   - throughput:       complaints routed per second
#   - accuracy:         routed department vs the true department, at each load level
#   - human review rate and how many went to the keyword fallback
#
# It sends to the validation service (port 8001), not the gateway (port 8000),
# because the gateway only allows 10 requests a minute per IP.
#
# Run it from the project folder with all containers running:
#   python3 scripts/load_test.py            normal load test
#   python3 scripts/load_test.py breaker    circuit breaker test (turns NLP fail mode on, then off)
#
# Results are saved in docs/results/

import csv
import json
import os
import random
import sys
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor

VALIDATION_URL = "http://localhost:8001/validate"
STATUS_URL = "http://localhost:8003/status/"
ROUTING_HEALTH_URL = "http://localhost:8003/health"
NLP_FAIL_MODE_URL = "http://localhost:8002/fail-mode"

# how many complaints are sent at the same time, one run for each number
levels = [1, 5, 10, 20, 50]
# how many complaints to send in each run
per_level = 200

random.seed(42)


# send one POST request with a json body, return the json answer
def post_json(url, data):
    body = json.dumps(data).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    response = urllib.request.urlopen(request, timeout=30)
    return json.loads(response.read())


def get_json(url):
    response = urllib.request.urlopen(url, timeout=10)
    return json.loads(response.read())


# send one complaint to the validation service
def send_one(row):
    start = time.time()
    try:
        result = post_json(VALIDATION_URL, {"complaint_text": row["clean_text"]})
        submit_ms = (time.time() - start) * 1000
        return {"ok": True, "id": result["complaint_id"], "true": row["department"], "submit_ms": submit_ms}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "HTTP " + str(e.code), "true": row["department"]}
    except Exception as e:
        return {"ok": False, "error": str(e), "true": row["department"]}


# keep asking the routing service until every complaint has a decision (or we give up)
def wait_for_results(sent, max_wait):
    decisions = {}
    give_up_at = time.time() + max_wait
    while len(decisions) < len(sent) and time.time() < give_up_at:
        for s in sent:
            if s["id"] in decisions:
                continue
            try:
                answer = get_json(STATUS_URL + s["id"])
                if answer.get("status") != "not_found":
                    decisions[s["id"]] = answer
            except Exception:
                pass
        time.sleep(1)
    return decisions


# simple percentile, e.g. percentile(times, 95)
def percentile(numbers, p):
    if len(numbers) == 0:
        return 0
    numbers = sorted(numbers)
    index = int(len(numbers) * p / 100) - 1
    if index < 0:
        index = 0
    return numbers[index]


def average(numbers):
    if len(numbers) == 0:
        return 0
    return sum(numbers) / len(numbers)


# one run: send 'count' complaints with 'workers' at the same time and measure everything
def run_level(rows, workers, count):
    sample = random.sample(rows, count)

    print("\nsending", count, "complaints,", workers, "at a time ...")
    start = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(send_one, sample))
    send_seconds = time.time() - start

    sent = [r for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]
    print("sent", len(sent), "failed", len(failed), "in", round(send_seconds, 1), "s")
    for f in failed[:5]:
        print("  failed:", f["error"])

    print("waiting for routing decisions ...")
    decisions = wait_for_results(sent, max_wait=120)
    print("got", len(decisions), "of", len(sent))

    submit_times = [s["submit_ms"] for s in sent]
    latencies = []
    first_queued = None
    last_routed = None
    correct = 0
    auto_routed = 0
    human_review = 0
    fallback = 0

    for s in sent:
        if s["id"] not in decisions:
            continue
        d = decisions[s["id"]]
        if d.get("queued_at"):
            latencies.append((d["timestamp"] - d["queued_at"]) * 1000)
            if first_queued is None or d["queued_at"] < first_queued:
                first_queued = d["queued_at"]
        if last_routed is None or d["timestamp"] > last_routed:
            last_routed = d["timestamp"]

        if d["routing_method"] == "nlp_classifier":
            auto_routed = auto_routed + 1
            if d["routed_to"] == s["true"]:
                correct = correct + 1
        elif d["routing_method"] == "low_confidence_flagged":
            human_review = human_review + 1
        elif d["routing_method"] == "keyword_fallback":
            fallback = fallback + 1

    routed = len(decisions)
    throughput = 0
    if first_queued and last_routed and last_routed > first_queued:
        throughput = routed / (last_routed - first_queued)

    accuracy = 0
    if auto_routed > 0:
        accuracy = correct / auto_routed

    review_rate = 0
    if routed > 0:
        review_rate = human_review / routed

    return {
        "workers": workers,
        "sent": len(sent),
        "failed": len(failed),
        "routed": routed,
        "lost": len(sent) - routed,
        "submit_avg_ms": round(average(submit_times), 1),
        "submit_p95_ms": round(percentile(submit_times, 95), 1),
        "latency_avg_ms": round(average(latencies), 1),
        "latency_p95_ms": round(percentile(latencies, 95), 1),
        "latency_max_ms": round(max(latencies) if latencies else 0, 1),
        "throughput_per_s": round(throughput, 1),
        "auto_routed": auto_routed,
        "accuracy_auto_routed": round(accuracy, 3),
        "human_review_rate": round(review_rate, 3),
        "keyword_fallback": fallback,
    }


def save_results(results, filename):
    os.makedirs("docs/results", exist_ok=True)
    path = "docs/results/" + filename
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        for r in results:
            writer.writerow(r)
    print("\nsaved", path)


def print_table(results):
    print()
    columns = ["workers", "sent", "routed", "lost", "submit_avg_ms", "latency_avg_ms",
               "latency_p95_ms", "throughput_per_s", "accuracy_auto_routed", "human_review_rate",
               "keyword_fallback"]
    print(" | ".join(columns))
    for r in results:
        print(" | ".join(str(r[c]) for c in columns))


# ---------------------------------------------------------------

# read the test set, keep only texts the validation service will accept
rows = []
with open("data/processed/test.csv") as f:
    for row in csv.DictReader(f):
        if 10 <= len(row["clean_text"]) <= 5000:
            rows.append(row)
print("test complaints available:", len(rows))

# make sure the breaker is closed before we start, an open breaker would change the results
health = get_json(ROUTING_HEALTH_URL)
print("routing service:", health)
if health["circuit_breaker_open"]:
    print("circuit breaker is open, wait 60 seconds and run again")
    sys.exit(1)

if len(sys.argv) > 1 and sys.argv[1] == "breaker":
    # circuit breaker test:
    # 1. normal, 2. NLP fail mode on, 3. fail mode off and wait for the breaker to close
    results = []
    phase = "1 normal"
    r = run_level(rows, 5, 30)
    r["phase"] = phase
    r["breaker_open_after"] = get_json(ROUTING_HEALTH_URL)["circuit_breaker_open"]
    results.append(r)

    post_json(NLP_FAIL_MODE_URL, {"on": True})
    r = run_level(rows, 5, 30)
    r["phase"] = "2 nlp failing"
    r["breaker_open_after"] = get_json(ROUTING_HEALTH_URL)["circuit_breaker_open"]
    results.append(r)

    post_json(NLP_FAIL_MODE_URL, {"on": False})
    print("\nfail mode off, waiting 65 seconds for the breaker to go half-open ...")
    time.sleep(65)
    r = run_level(rows, 5, 30)
    r["phase"] = "3 nlp back"
    r["breaker_open_after"] = get_json(ROUTING_HEALTH_URL)["circuit_breaker_open"]
    results.append(r)

    print()
    for r in results:
        print(r["phase"], "| routed", r["routed"], "| keyword_fallback", r["keyword_fallback"],
              "| nlp auto-routed", r["auto_routed"], "| breaker open after:", r["breaker_open_after"])
    save_results(results, "circuit_breaker_test.csv")
else:
    results = []
    for workers in levels:
        results.append(run_level(rows, workers, per_level))
        time.sleep(5)  # short pause between runs
    print_table(results)
    save_results(results, "load_test_results.csv")
