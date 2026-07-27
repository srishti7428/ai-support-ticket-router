# ---------------------------------------------------------------------------
# Dockerfile for AI Support Ticket Router
# ---------------------------------------------------------------------------

# 1. Start from a small, official Python base image
FROM python:3.11-slim

# 2. Set the working directory inside the container
WORKDIR /code

# 3. Copy only the requirements file first (better Docker layer caching:
#    dependencies only get reinstalled if requirements.txt changes)
COPY requirements.txt .

# 4. Install dependencies
#    --no-cache-dir keeps the image smaller
RUN pip install --no-cache-dir -r requirements.txt

# 5. Copy the rest of the project into the container
COPY ./app ./app
COPY ./data ./data

# 6. Expose the port the app will run on
EXPOSE 8000

# 7. Command to run the app with uvicorn when the container starts
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
