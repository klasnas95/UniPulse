# Этап 1: сборка React/Tailwind фронтенда
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Этап 2: Python-сервер UniPulse (поддерживает профили lite и full)
FROM python:3.12-slim
ARG UNIPULSE_PROFILE=lite
ENV UNIPULSE_PROFILE=${UNIPULSE_PROFILE} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/tmp/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/tmp/huggingface \
    PORT=8000

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# В профиле full можно подключить llama-cpp-python для встроенной GGUF-модели
RUN if [ "$UNIPULSE_PROFILE" = "full" ]; then \
      pip install --no-cache-dir llama-cpp-python || true; \
    fi

COPY backend/ ./backend/
COPY data/ ./data/
COPY scripts/ ./scripts/
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

EXPOSE 8000
CMD ["sh", "-c", "if [ -n \"$TELEGRAM_BOT_TOKEN\" ] && [ \"${RUN_TELEGRAM_BOT:-0}\" = \"1\" ]; then UNIPULSE_API_URL=http://127.0.0.1:${PORT:-8000} python -m backend.app.telegram_bot & fi; exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
