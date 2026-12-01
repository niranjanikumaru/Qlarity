# ==========================================
# Stage 1: Build Modern React UI
# ==========================================
FROM node:22-alpine AS ui-builder

WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci

COPY ui/ ./
RUN npm run build

# ==========================================
# Stage 2: Qlarity-Yield Python Backend + UI
# ==========================================
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ALLOW_REMOTE=true \
    HOST=0.0.0.0 \
    PORT=8000 \
    ALLOWED_HOSTS="*"

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install locked dependencies
COPY qlarity-yield/requirements-lock.txt .
RUN pip install --no-cache-dir -r requirements-lock.txt

# Copy qlarity-yield application, built UI bundle, output charts, and wafer data
COPY qlarity-yield/ ./qlarity-yield/
COPY --from=ui-builder /ui/dist ./ui/dist/
COPY output_charts/ ./output_charts/
COPY synthetic_wafer_*.csv ./

WORKDIR /app/qlarity-yield

RUN useradd -m -u 1001 appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/api/model || exit 1

ENTRYPOINT ["python", "-m", "uvicorn", "backend.serve:app"]
CMD ["--host", "0.0.0.0", "--port", "8000"]
