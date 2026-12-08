# Written but not tested (no Docker on the development machine).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY frontend ./frontend
ENV PORT=8115
EXPOSE 8115
# Fetches WIOD (one 43 MB zip member), ports and countries on first start, then serves.
CMD ["sh", "-c", "python -m backend.ingest all; exec uvicorn backend.app:app --host 0.0.0.0 --port ${PORT}"]
