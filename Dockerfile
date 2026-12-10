FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV PORT=8080

WORKDIR /app

# Install dependencies first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy runtime application files
COPY main.py index.html favicon.svg harbors_geo.json ./

# Run the web service on container startup
CMD uvicorn main:app --host 0.0.0.0 --port $PORT
