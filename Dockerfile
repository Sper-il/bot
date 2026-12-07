# =====================================================================
# Bot VN30F1M Supertrend — đa người dùng, chạy 24/7
# Multi-stage build: nhẹ, chạy non-root, có HEALTHCHECK
# =====================================================================
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# --- Stage 1: build dependency ---
FROM base AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt


# --- Stage 2: runtime ---
FROM base AS runtime

# thư viện runtime tối thiểu
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /wheels /wheels
COPY requirements.txt .
RUN pip install --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels

# ---- Code ----
COPY src/ ./src/
COPY web/ ./web/
COPY migrations/ ./migrations/
COPY scripts/ ./scripts/ 2>/dev/null || true

# Thư mục dữ liệu (cache nến, log, queue file)
RUN mkdir -p /app/data /app/out && chown -R bot:bot /app

# ---- User không phải root ----
RUN useradd --create-home --shell /usr/sbin/nologin --uid 10001 bot \
    && chown -R bot:bot /app
USER bot

ENV PYTHONPATH=/app/src \
    WEB_DIR=/app/web \
    DATA_DIR=/app/data \
    OUT_DIR=/app/out

EXPOSE 8000

# Healthcheck: gọi /healthz của web app
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

# Mặc định chạy web app; bot worker được chạy bằng service riêng trong compose
CMD ["python", "src/vn30_supertrend_bot.py", "ui", \
     "--source", "fireant", "--host", "0.0.0.0", "--port", "8000"]
