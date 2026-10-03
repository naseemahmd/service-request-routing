# Microservice-Based Citizen Service Request Routing System

**CS5998 Capstone Project** | MSc Data Science & AI 
**Student:** M I N AHAMED 

---

## Project Overview

This system automatically routes citizen service requests to the correct government department using a microservice architecture with an NLP classification component.

A citizen submits a complaint in text form. The system classifies it and routes it to the right department — reliably, at scale, and with fault tolerance built in.

---

## Architecture

```
Citizen Request
      ↓
[ API Gateway ]           ← single entry point, rate limiting
      ↓
[ Validation Service ]    ← input cleaning, text preprocessing
      ↓
[ RabbitMQ Queue ]        ← async decoupling (event-driven)
      ↓
[ NLP Service ]           ← TF-IDF + Logistic Regression classifier
      ↓
[ Routing Service ]       ← business logic, Circuit Breaker, Redis cache
      ↓
[ Dashboard Service ]     ← monitoring, alerts, live stats
```

---

## Services

| Service | Port | Tech | Purpose |
|---|---|---|---|
| api-gateway | 8000 | FastAPI | Entry point, auth, rate limiting |
| validation-service | 8001 | FastAPI | Input validation, text preprocessing |
| nlp-service | 8002 | FastAPI + scikit-learn | TF-IDF classification |
| routing-service | 8003 | FastAPI + Redis | Business logic, Circuit Breaker |
| dashboard-service | 8004 | FastAPI | Monitoring, stats, alerts |
| RabbitMQ | 5672 / 15672 | RabbitMQ | Message queue (infrastructure) |
| Redis | 6379 | Redis | Caching (infrastructure) |

---

## Tech Stack

- **Language:** Python 3.11
- **Framework:** FastAPI
- **ML:** scikit-learn (TF-IDF + Logistic Regression)
- **Queue:** RabbitMQ
- **Cache:** Redis
- **Containers:** Docker + Docker Compose

---

## Getting Started

```bash
# Clone the repo
git clone <your-repo-url>
cd capstone-routing-system

# Start all services
docker-compose up --build

# API Gateway is at:
http://localhost:8000
```

---

## Dataset

**Primary:** [Kaggle — Consumer Complaint Database](https://www.kaggle.com/datasets/selener/consumer-complaint-database)  

**Supplementary:** data.gov.lk — Sri Lanka administrative data (context only)

---
