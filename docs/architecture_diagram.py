# draws the system architecture diagram and saves it to docs/figures/architecture.png
# run it from the docs folder: python architecture_diagram.py

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle


# draw one box with a title and a smaller line of text under it
def box(x, y, w, h, title, text, colour):
    plt.gca().add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02",
                                       facecolor=colour, edgecolor="black"))
    plt.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=10, weight="bold")
    plt.text(x + w / 2, y + h * 0.3, text, ha="center", va="center", fontsize=8)


# draw an arrow from one point to another with a label next to it
def arrow(x1, y1, x2, y2, label, dashed=False):
    style = "--" if dashed else "-"
    plt.annotate("", xy=(x2, y2), xytext=(x1, y1),
                 arrowprops=dict(arrowstyle="->", linestyle=style, lw=1.3))
    plt.text((x1 + x2) / 2 + 0.1, (y1 + y2) / 2 + 0.12, label, ha="left", fontsize=7.5, style="italic")


plt.figure(figsize=(15, 7))
plt.xlim(0, 15.4)
plt.ylim(0, 7)
plt.axis("off")

# docker compose boundary
plt.gca().add_patch(Rectangle((2.2, 0.3), 13.0, 6.0, fill=False, linestyle="--", edgecolor="grey"))
plt.text(2.35, 6.05, "Docker Compose (7 containers)", fontsize=9, color="grey")

app = "#dbe8f5"
infra = "#fde9c8"
output = "#e2f0d9"

# top row, the request path
box(0.2, 4.3, 1.6, 1.1, "Citizen", "free text complaint", "white")
box(2.5, 4.3, 1.9, 1.1, "API Gateway", ":8000\nentry point, rate limit", app)
box(5.0, 4.3, 1.9, 1.1, "Validation", ":8001\ncheck + clean text", app)
box(7.5, 4.3, 1.9, 1.1, "RabbitMQ", ":5672\ncomplaint_queue", infra)
box(10.0, 4.3, 1.9, 1.1, "NLP Service", ":8002\nTF-IDF + LR", app)
box(12.5, 4.3, 2.1, 1.1, "Routing", ":8003\nrules + Circuit Breaker", app)

arrow(1.8, 4.85, 2.5, 4.85, "")
arrow(4.4, 4.85, 5.0, 4.85, "")
arrow(6.9, 4.85, 7.5, 4.85, "")
arrow(9.4, 4.85, 10.0, 4.85, "")
arrow(11.9, 4.85, 12.5, 4.85, "")

# the labels go above the boxes because the gaps are too small for them
plt.text(2.15, 5.55, "POST /submit", ha="center", fontsize=7.5, style="italic")
plt.text(4.7, 5.55, "POST /validate", ha="center", fontsize=7.5, style="italic")
plt.text(7.2, 5.55, "publish", ha="center", fontsize=7.5, style="italic")
plt.text(9.7, 5.55, "consume", ha="center", fontsize=7.5, style="italic")
plt.text(12.2, 5.55, "POST /route", ha="center", fontsize=7.5, style="italic")

# reply to the citizen comes back straight away, before the model runs
plt.text(3.5, 3.85, "returns complaint_id straight away (status: queued)", fontsize=7.5, ha="center")
plt.text(8.45, 5.9, "async from here on", fontsize=8, ha="center", color="darkred")

# right column, storage and monitoring under the routing service
box(12.5, 2.5, 2.1, 1.0, "Redis", ":6379\ndecisions + workload", infra)
box(12.5, 0.6, 2.1, 1.0, "Dashboard", ":8004\nworkload, SLA alerts", app)

arrow(13.55, 4.3, 13.55, 3.5, "save decision")
arrow(13.55, 2.5, 13.55, 1.6, "read")
arrow(14.9, 4.85, 14.9, 1.1, "", dashed=True)
plt.annotate("", xy=(14.62, 1.1), xytext=(14.9, 1.1), arrowprops=dict(arrowstyle="->", linestyle="--", lw=1.3))
plt.annotate("", xy=(14.9, 4.85), xytext=(14.62, 4.85), arrowprops=dict(arrowstyle="-", linestyle="--", lw=1.3))
plt.text(14.95, 3.0, "GET /health", fontsize=7.5, style="italic", rotation=90, va="center")

# where a complaint ends up, decided by the routing service
box(2.5, 0.6, 2.6, 1.0, "9 departments", "confidence >= 0.6", output)
box(5.5, 0.6, 2.6, 1.0, "Human Review Queue", "confidence < 0.6", output)
box(8.5, 0.6, 2.6, 1.0, "Keyword fallback", "Circuit Breaker open", output)
arrow(12.5, 4.4, 3.8, 1.62, "")
arrow(12.5, 4.4, 6.8, 1.62, "")
arrow(12.5, 4.4, 9.8, 1.62, "")
plt.text(8.0, 3.35, "routing decision", fontsize=8.5, ha="center", rotation=17)

plt.title("Citizen Service Request Routing - system architecture", fontsize=13)
plt.savefig("figures/architecture.png", dpi=200, bbox_inches="tight")
print("saved figures/architecture.png")
