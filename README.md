# AI Support Ticket Router

A FastAPI service that automatically classifies support tickets, routes them
to the correct team, and runs a small 2-step agent workflow to recommend a
next action — with basic monitoring built in. Built as a capstone project for
**AI Deployment, Automation & Real-World Applications**.

## What it does

Given a ticket's `subject` and `description`, the API runs a 2-step agent
workflow and returns:

- **`ticket_type`** — one of `billing`, `technical`, `feature_request`
- **`priority`** — `high` or `normal`, based on urgency keywords (e.g. "urgent", "ASAP", "not working")
- **`assigned_queue`** — the team the ticket is routed to:
  - `billing` → `billing_team`
  - `technical` → `technical_team`
  - `feature_request` → `product_team`
- **`recommended_action`** — `escalate_to_human` (if high priority) or `auto_reply` (if normal priority)
- **`auto_reply_draft`** — a short draft message appropriate to the decision above

### Agent workflow

This project uses a simple, honest 2-agent pipeline (no LLM calls, to keep
it free and fully explainable — but the same "agent A's output feeds agent
B's input" pattern is exactly how LLM-based agent systems are built):

1. **ClassifierAgent** — reads the raw ticket text and decides `ticket_type`, `priority`, and `assigned_queue` using keyword matching.
2. **ActionAgent** — receives Step 1's output and decides `recommended_action` + drafts a reply. High-priority tickets are escalated to a human; normal-priority tickets get an auto-reply.

### Monitoring

Every processed ticket is logged (in memory, and durably to `logs/ticket_log.csv`).
Visit the **`/metrics`** endpoint to see aggregate stats: total tickets
processed, breakdowns by type/priority/action/queue, and the 5 most recent
tickets — a simple but real example of operational monitoring.

## Project structure

```
ai-support-ticket-router/
├── app/
│   ├── __init__.py
│   └── main.py              # FastAPI app + routing/classification logic
├── data/
│   └── support_tickets.csv  # Synthetic example ticket dataset
├── notebooks/
│   └── eda.ipynb            # Placeholder notebook for data exploration
├── requirements.txt         # Python dependencies
├── Dockerfile                # Container build instructions
└── README.md
```

## 1. Install dependencies

It's recommended to use a virtual environment.

```bash
# Create and activate a virtual environment
python -m venv venv
source venv/bin/activate      # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## 2. Run the app locally

From the project root directory, run:

```bash
uvicorn app.main:app --reload
```

- `app.main` = the file `app/main.py`
- `app` = the FastAPI instance inside that file
- `--reload` = auto-restarts the server when you edit code (great for development)

The API will be available at:
- App: http://127.0.0.1:8000
- Interactive docs (Swagger UI): http://127.0.0.1:8000/docs

## 3. Call the `/route_ticket` endpoint

### Using the interactive docs
Go to http://127.0.0.1:8000/docs, expand `POST /route_ticket`, click
**"Try it out"**, paste in a JSON body, and click **Execute**.

### Using `curl`

```bash
curl -X POST "http://127.0.0.1:8000/route_ticket" \
  -H "Content-Type: application/json" \
  -d '{
        "subject": "App keeps crashing",
        "description": "The app is not working and crashes every time I open it, please help ASAP"
      }'
```

**Example response:**

```json
{
  "subject": "App keeps crashing",
  "description": "The app is not working and crashes every time I open it, please help ASAP",
  "ticket_type": "technical",
  "priority": "high",
  "assigned_queue": "technical_team",
  "recommended_action": "escalate_to_human",
  "auto_reply_draft": "This ticket has been flagged as HIGH PRIORITY and escalated to a human agent for immediate attention."
}
```

### Check the monitoring endpoint

After sending a few tickets, view aggregate stats:

```bash
curl http://127.0.0.1:8000/metrics
```

```json
{
  "total_tickets_processed": 3,
  "by_ticket_type": {"technical": 2, "billing": 1},
  "by_priority": {"high": 2, "normal": 1},
  "by_recommended_action": {"escalate_to_human": 2, "auto_reply": 1},
  "by_assigned_queue": {"technical_team": 2, "billing_team": 1},
  "most_recent_tickets": ["..."]
}
```

### Using Python (`requests`)

```python
import requests

response = requests.post(
    "http://127.0.0.1:8000/route_ticket",
    json={
        "subject": "Question about my invoice",
        "description": "I was charged twice this month, can I get a refund?"
    },
)
print(response.json())
```

## 4. Build and run with Docker

Build the Docker image (run this from the project root, where the `Dockerfile` is):

```bash
docker build -t ai-support-ticket-router .
```

Run the container, mapping container port 8000 to your local port 8000:

```bash
docker run -p 8000:8000 ai-support-ticket-router
```

The API will now be available at http://127.0.0.1:8000/docs, same as running
it locally.

## 5. Deploy to the cloud (free, no Docker install needed)

For a live, publicly accessible URL (useful for a capstone submission), you
can deploy this app for free using [Render](https://render.com) — it builds
and runs your `Dockerfile` for you in the cloud, so you don't need Docker
installed on your own machine.

1. Push this project to a GitHub repository (see step 6 below if you haven't already).
2. Go to https://render.com and sign up (free tier available, no credit card needed for basic web services).
3. Click **New +** → **Web Service**.
4. Connect your GitHub account and select this repository.
5. Render will detect the `Dockerfile` automatically. Leave the default settings, or set:
   - **Environment**: Docker
   - **Instance type**: Free
6. Click **Create Web Service**. Render will build and deploy your app — this takes a few minutes.
7. Once deployed, Render gives you a public URL like `https://ai-support-ticket-router.onrender.com`.
8. Test it by visiting `https://<your-app>.onrender.com/docs`.

**Note:** Free-tier Render services "spin down" after periods of inactivity,
so the first request after a while may take ~30-60 seconds to wake up — this
is normal and worth mentioning in your report if it comes up during a demo.

## 6. Push this project to GitHub

```bash
git init
git add .
git commit -m "Initial commit: AI Support Ticket Router"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

Make sure `venv/` and `logs/` are excluded from version control — see the
included `.gitignore` file.

## 7. Explore the dataset

Open `notebooks/eda.ipynb` in Jupyter to explore `data/support_tickets.csv`:

```bash
jupyter notebook notebooks/eda.ipynb
```

## Notes for extending this project

- The classification logic lives in three small functions in `app/main.py`:
  `classify_ticket_type()`, `determine_priority()`, and `get_assigned_queue()`.
- To make this "smarter," you could replace the keyword-based
  `classify_ticket_type()` function with a trained ML model (e.g. scikit-learn
  `TfidfVectorizer` + `LogisticRegression` trained on `data/support_tickets.csv`),
  or call an LLM API to do the classification — without changing any other
  part of the app.
- The `data/support_tickets.csv` file includes labeled examples so you can
  measure how well the rule-based classifier matches the "ground truth"
  labels, which is a great addition to a capstone report.
