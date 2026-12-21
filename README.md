# Microservice-Based Citizen Service Request Routing System

**CS5998 Capstone Project** | MSc Data Science & AI
**Student:** M I N AHAMED

---

## Project Overview

This system automatically routes citizen service requests to the correct government department using a microservice architecture with an NLP classification component.

A citizen submits a complaint in text form. The system classifies it and routes it to the right department, and keeps working when parts of it fail.

| | |
|---|---|
| Problem type | Multi-class text classification (9 departments) |
| Data type | Text (complaint narratives) |
| Technique | NLP: TF-IDF + Logistic Regression, compared with a majority-class and a keyword-rules baseline |
| System context | Microservice pipeline (FastAPI, RabbitMQ, Redis, Docker) with a citizen portal and admin dashboard |

No LLM or external AI API is used.

---

## Architecture

![architecture](docs/figures/architecture.png)

```
Citizen Request
      ↓
[ API Gateway ]           ← single entry point, rate limiting (10 requests/min per IP)
      ↓
[ Validation Service ]    ← input checks, text preprocessing
      ↓
[ RabbitMQ Queue ]        ← async decoupling (event-driven)
      ↓
[ NLP Service ]           ← TF-IDF + Logistic Regression classifier
      ↓
[ Routing Service ]       ← business logic, Circuit Breaker, Redis cache
      ↓
[ Dashboard Service ]     ← citizen portal, admin live view, stats
```

---

## Services

| Service | Port | Tech | Purpose |
|---|---|---|---|
| api-gateway | 8000 | FastAPI | Entry point, rate limiting |
| validation-service | 8001 | FastAPI | Input validation, text preprocessing, publish to queue |
| nlp-service | 8002 | FastAPI + scikit-learn | Classifies complaints from the queue |
| routing-service | 8003 | FastAPI + Redis | Final routing decision, Circuit Breaker, cache |
| dashboard-service | 8004 | FastAPI | Citizen portal, admin live view, stats |
| RabbitMQ | 5672 / 15672 | RabbitMQ | Message queue |
| Redis | 6379 | Redis | Cache and department workload counters |

---

## Running the system

Needs Docker Desktop.

```bash
git clone https://github.com/naseemahmd/service-request-routing.git
cd service-request-routing
docker compose up --build -d
```

The trained model (`services/nlp-service/models/classifier.pkl`) is in the repo, so the system runs straight after cloning.
If the build fails on a network error, build the services one at a time (`docker compose build api-gateway`, and so on).

| What | URL |
|---|---|
| Citizen portal (submit a complaint, watch each step) | http://localhost:8004/portal |
| Admin live view | http://localhost:8004/admin |
| Dashboard stats | http://localhost:8004 |
| API Gateway | http://localhost:8000 (POST /submit) |
| RabbitMQ management | http://localhost:15672 (guest / guest) |

Send some demo complaints: `python3 scripts/send_test_data.py`

### Circuit Breaker demo

The routing service opens the Circuit Breaker after 3 NLP failures in a row and routes by keyword rules for 60 seconds. Then it tries NLP once more (half-open) and closes if it works.

```bash
# make the NLP service act broken
curl -X POST localhost:8002/fail-mode -H "Content-Type: application/json" -d '{"on": true}'
python3 scripts/send_test_data.py         # admin view shows "Circuit Breaker: OPEN"
# fix it again, wait 60 seconds, send one more complaint -> breaker closes
curl -X POST localhost:8002/fail-mode -H "Content-Type: application/json" -d '{"on": false}'
```

If the NLP service is stopped completely (`docker compose stop nlp-service`), complaints wait in RabbitMQ and are routed when it starts again.

---

## Reproducing the results

### 1. Data
Download the [Kaggle Consumer Complaint Database](https://www.kaggle.com/datasets/selener/consumer-complaint-database) and save the CSV as `data/raw/complaints.csv` (about 700 MB, 1,282,355 rows). The `data/` folder is not in git because of its size.

### 2. Notebooks
```bash
pip install -r notebooks/requirements.txt
```
Run them in order:

| Notebook | What it does | Output |
|---|---|---|
| 01_data_exploration | EDA on the raw data | figures in `docs/figures/` |
| 02_preprocessing | cleaning, 18 products → 9 departments, 100k sample, 80/20 stratified train/test split | `data/processed/train.csv`, `test.csv` |
| 03_model_training | TF-IDF + Logistic Regression | `services/nlp-service/models/classifier.pkl` |
| 04_baseline_comparison | majority class vs keyword rules vs TF-IDF + LR | `docs/figures/04_baseline_comparison.png` |

Random seed: `random_state=42` everywhere (sampling, split, model, load test).

Model settings: `TfidfVectorizer(max_features=20000, ngram_range=(1, 2), stop_words="english", min_df=3)`, `LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000)`, confidence threshold 0.6 (below that the complaint goes to human review).

Full reproducibility checklist: [docs/reproducibility_checklist.md](docs/reproducibility_checklist.md)

### 3. Load test
With the system running and `data/processed/test.csv` created by notebook 02:
```bash
python3 scripts/load_test.py            # -> docs/results/load_test_results.csv
python3 scripts/load_test.py breaker    # -> docs/results/circuit_breaker_test.csv
```
The load test sends to the validation service (port 8001) because the gateway only allows 10 requests a minute.

### Hardware used
Apple M2 MacBook (8 cores, 8 GB RAM), macOS 26.2, Docker Desktop with 8 CPUs and 4 GB memory, Python 3.11 in the containers.

---

## Results

### NLP model (test set, 20,000 complaints)

| Method | Weighted F1 |
|---|---|
| Majority class | 0.158 |
| Keyword rules | 0.558 |
| TF-IDF + Logistic Regression | 0.821 |

Per-department scores: `docs/figures/03_classification_report.txt`

### Load test (200 complaints per level, from the test set)

| Sent at the same time | Routed | Lost | Submit avg (ms) | Pipeline latency avg (ms) | p95 (ms) | Throughput (/s) | Accuracy (auto-routed) | Human review rate |
|---|---|---|---|---|---|---|---|---|
| 1 | 200 | 0 | 6.5 | 308 | 523 | 110 | 0.887 | 0.205 |
| 5 | 200 | 0 | 16.3 | 776 | 1266 | 104 | 0.886 | 0.210 |
| 10 | 200 | 0 | 25.4 | 838 | 1381 | 106 | 0.925 | 0.265 |
| 20 | 200 | 0 | 48.9 | 785 | 1305 | 110 | 0.898 | 0.215 |
| 50 | 200 | 0 | 137.2 | 915 | 1426 | 102 | 0.935 | 0.235 |

Pipeline latency is from entering the queue to the routing decision. Throughput stays around 105 complaints per second at every level, so the NLP consumer is the limit, and extra load waits in the queue instead of failing.

### Circuit Breaker test (30 complaints per phase)

| Phase | Keyword fallback | Routed by NLP | Breaker open after |
|---|---|---|---|
| NLP normal | 0 | 24 | no |
| NLP failing (fail mode on) | 30 | 0 | yes |
| NLP back (after 60 s) | 0 | 24 | no |

---

## Repository layout

```
services/          the five FastAPI services (one folder each, with Dockerfile)
notebooks/         01-04, data exploration to baseline comparison
scripts/           send_test_data.py, load_test.py
docs/figures/      charts and architecture diagram
docs/results/      load test and circuit breaker results
docs/reproducibility_checklist.md
data/              raw and processed data (not in git)
config/rabbitmq/   RabbitMQ config
```

---

## Dataset

[Kaggle — Consumer Complaint Database](https://www.kaggle.com/datasets/selener/consumer-complaint-database) (US CFPB complaints). The products are grouped into 9 departments to stand in for government departments.
