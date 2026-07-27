"""
AI Support Ticket Router — with Agent Workflow + Monitoring
==============================================================
This is an extended version of the original ticket router. It now includes:

1. ROUTING (as before): classify a ticket's type, priority, and queue.
2. AGENT WORKFLOW (new): a small 2-step chain of decision-making "agents":
     - Step 1: ClassifierAgent -> figures out ticket_type, priority, assigned_queue
     - Step 2: ActionAgent     -> decides what should happen NEXT
               (e.g. auto-reply with a template, or escalate to a human)
   Each step is a distinct function with a clear responsibility, and the
   output of Step 1 feeds directly into Step 2 -- this is a simple, honest
   example of an orchestrated multi-step agent workflow (no LLM calls are
   used here, to keep the project free, fast, and fully explainable, but
   the same pattern is exactly how LLM-based agent pipelines are built:
   one agent's output becomes the next agent's input).
3. MONITORING (new): every processed ticket is logged (in memory + to a
   CSV log file), and a /metrics endpoint exposes basic operational stats
   like tickets processed per type/priority/action and average requests.

Run locally with:
    uvicorn app.main:app --reload
"""

import csv
import os
from datetime import datetime, timezone

from fastapi import FastAPI
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# 1. Create the FastAPI app instance
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AI Support Ticket Router",
    description=(
        "Classifies support tickets by type, priority, and queue, then runs "
        "a simple agent workflow to recommend a next action. Includes basic "
        "monitoring via a /metrics endpoint."
    ),
    version="2.0.0",
)


# ---------------------------------------------------------------------------
# 2. Pydantic models (request/response schemas)
# ---------------------------------------------------------------------------
class Ticket(BaseModel):
    """What the client sends us: a raw support ticket."""
    subject: str = Field(..., example="Billing issue with my invoice")
    description: str = Field(
        ...,
        example="I was charged twice for my subscription this month, please help ASAP.",
    )


class RoutedTicket(BaseModel):
    """What we send back: the fully processed ticket."""
    subject: str
    description: str
    ticket_type: str
    priority: str
    assigned_queue: str
    recommended_action: str
    auto_reply_draft: str


# ---------------------------------------------------------------------------
# 3. Keyword lists used for classification
# ---------------------------------------------------------------------------
BILLING_KEYWORDS = [
    "invoice", "charge", "charged", "billing", "bill", "refund",
    "payment", "subscription", "credit card", "receipt", "overcharged",
    "renewal", "price", "plan upgrade", "downgrade",
]

TECHNICAL_KEYWORDS = [
    "not working", "error", "bug", "crash", "crashed", "broken",
    "can't login", "cannot login", "issue", "failed", "failure",
    "500 error", "404", "outage", "loading", "freeze", "frozen",
    "reset password", "won't load",
]

FEATURE_REQUEST_KEYWORDS = [
    "feature", "suggestion", "would be nice", "please add", "request",
    "enhancement", "improve", "could you add", "roadmap", "idea",
    "support for", "integration with",
]

# NOTE: keywords are matched as WHOLE WORDS (see contains_keyword() below),
# so short words like "down" won't accidentally match inside "downgraded".
URGENT_KEYWORDS = [
    "urgent", "asap", "immediately", "not working", "critical",
    "emergency", "right now", "down", "outage", "blocking", "severe",
    "still charged", "failed",
]

QUEUE_MAP = {
    "billing": "billing_team",
    "technical": "technical_team",
    "feature_request": "product_team",
}


def contains_keyword(text: str, keyword: str) -> bool:
    """
    Check whether `keyword` appears in `text` as a whole word/phrase match,
    not as a substring inside a longer, unrelated word.

    Example: contains_keyword("I downgraded my plan", "down") -> False
             contains_keyword("the site is down", "down")     -> True

    We do this by padding both text and keyword with spaces and checking
    for word boundaries -- a simple approach that avoids needing regex.
    """
    padded_text = f" {text} "
    if " " in keyword:
        return f" {keyword} " in padded_text
    return f" {keyword} " in padded_text


# ---------------------------------------------------------------------------
# 4. STEP 1 — ClassifierAgent: classify type + priority + queue
# ---------------------------------------------------------------------------
def classify_ticket_type(text: str) -> str:
    """Decide 'billing', 'technical', or 'feature_request' by keyword votes."""
    text_lower = text.lower()

    billing_score = sum(1 for kw in BILLING_KEYWORDS if contains_keyword(text_lower, kw))
    technical_score = sum(1 for kw in TECHNICAL_KEYWORDS if contains_keyword(text_lower, kw))
    feature_score = sum(1 for kw in FEATURE_REQUEST_KEYWORDS if contains_keyword(text_lower, kw))

    scores = {
        "billing": billing_score,
        "technical": technical_score,
        "feature_request": feature_score,
    }
    best_type = max(scores, key=scores.get)

    if scores[best_type] == 0:
        return "technical"  # sensible default
    return best_type


def determine_priority(text: str) -> str:
    """Return 'high' if any urgency keyword is found, else 'normal'."""
    text_lower = text.lower()
    for kw in URGENT_KEYWORDS:
        if contains_keyword(text_lower, kw):
            return "high"
    return "normal"


def get_assigned_queue(ticket_type: str) -> str:
    """Map a ticket_type to the team queue responsible for it."""
    return QUEUE_MAP.get(ticket_type, "technical_team")


# ---------------------------------------------------------------------------
# 5. STEP 2 — ActionAgent: decide what should happen next
#    This agent receives the OUTPUT of the ClassifierAgent (ticket_type +
#    priority) and decides on a recommended_action and a short draft reply.
#    This is the second "hop" in our agent workflow.
# ---------------------------------------------------------------------------
AUTO_REPLY_TEMPLATES = {
    "billing": (
        "Hi, thanks for reaching out about your billing concern. Our billing "
        "team has received your ticket and will review your account shortly."
    ),
    "technical": (
        "Hi, sorry you're running into trouble. Our technical team has been "
        "notified and will investigate the issue as soon as possible."
    ),
    "feature_request": (
        "Hi, thanks for the suggestion! We've logged your feature request "
        "and shared it with our product team for consideration."
    ),
}


def decide_action(ticket_type: str, priority: str) -> str:
    """
    The ActionAgent's decision logic:
      - high priority tickets   -> escalate immediately to a human agent
      - normal priority tickets -> safe to auto-reply with a template first

    This models a common real-world pattern: cheap/fast automation handles
    routine cases, while anything urgent gets a human involved right away.
    """
    if priority == "high":
        return "escalate_to_human"
    return "auto_reply"


def draft_auto_reply(ticket_type: str, action: str) -> str:
    """Generate a short draft reply based on the action decided above."""
    if action == "escalate_to_human":
        return (
            "This ticket has been flagged as HIGH PRIORITY and escalated "
            "to a human agent for immediate attention."
        )
    return AUTO_REPLY_TEMPLATES.get(
        ticket_type,
        "Hi, thanks for contacting support. We'll get back to you shortly.",
    )


# ---------------------------------------------------------------------------
# 6. MONITORING — log every processed ticket (in memory + to a CSV file)
# ---------------------------------------------------------------------------
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "ticket_log.csv")

# In-memory log for fast /metrics calculations while the app is running.
# (Resets when the app restarts -- the CSV file on disk is the durable copy.)
request_log = []


def log_ticket(subject: str, ticket_type: str, priority: str,
                assigned_queue: str, recommended_action: str) -> None:
    """Append a record of this request to memory and to a CSV file on disk."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "subject": subject,
        "ticket_type": ticket_type,
        "priority": priority,
        "assigned_queue": assigned_queue,
        "recommended_action": recommended_action,
    }
    request_log.append(entry)

    os.makedirs(LOG_DIR, exist_ok=True)
    file_exists = os.path.isfile(LOG_FILE)
    with open(LOG_FILE, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(entry.keys()))
        if not file_exists:
            writer.writeheader()
        writer.writerow(entry)


def build_metrics() -> dict:
    """Compute simple aggregate stats from the in-memory request log."""
    total = len(request_log)

    def count_by(field: str) -> dict:
        counts = {}
        for entry in request_log:
            counts[entry[field]] = counts.get(entry[field], 0) + 1
        return counts

    return {
        "total_tickets_processed": total,
        "by_ticket_type": count_by("ticket_type"),
        "by_priority": count_by("priority"),
        "by_recommended_action": count_by("recommended_action"),
        "by_assigned_queue": count_by("assigned_queue"),
        "most_recent_tickets": request_log[-5:],  # last 5, for a quick peek
    }


# ---------------------------------------------------------------------------
# 7. API routes
# ---------------------------------------------------------------------------
@app.get("/")
def read_root():
    """Simple health-check / welcome endpoint."""
    return {
        "message": "AI Support Ticket Router is running.",
        "docs": "Visit /docs for interactive API documentation.",
        "metrics": "Visit /metrics for monitoring stats.",
    }


@app.post("/route_ticket", response_model=RoutedTicket)
def route_ticket(ticket: Ticket):
    """
    Main endpoint. Runs the full 2-step agent workflow:
      Step 1 (ClassifierAgent) -> ticket_type, priority, assigned_queue
      Step 2 (ActionAgent)     -> recommended_action, auto_reply_draft
    Then logs the result for monitoring.
    """
    combined_text = f"{ticket.subject} {ticket.description}"

    # --- Step 1: ClassifierAgent ---
    ticket_type = classify_ticket_type(combined_text)
    priority = determine_priority(combined_text)
    assigned_queue = get_assigned_queue(ticket_type)

    # --- Step 2: ActionAgent (consumes Step 1's output) ---
    recommended_action = decide_action(ticket_type, priority)
    auto_reply_draft = draft_auto_reply(ticket_type, recommended_action)

    # --- Monitoring: log this request ---
    log_ticket(ticket.subject, ticket_type, priority, assigned_queue, recommended_action)

    return RoutedTicket(
        subject=ticket.subject,
        description=ticket.description,
        ticket_type=ticket_type,
        priority=priority,
        assigned_queue=assigned_queue,
        recommended_action=recommended_action,
        auto_reply_draft=auto_reply_draft,
    )


@app.get("/metrics")
def get_metrics():
    """
    Monitoring endpoint: returns aggregate stats about all tickets processed
    since the app last started (e.g. counts by type, priority, action).
    """
    return build_metrics()


# ---------------------------------------------------------------------------
# 8. Allow running with `python app/main.py` as an alternative to uvicorn CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
