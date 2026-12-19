FROM python:3.13-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY bot ./bot
COPY healthcheck.py ./healthcheck.py

HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
  CMD python healthcheck.py 180 || exit 1

CMD ["python", "-m", "bot"]
