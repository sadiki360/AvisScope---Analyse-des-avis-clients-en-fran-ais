FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/avisscope
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app ./app

FROM base AS worker
COPY requirements-worker.txt .
RUN python -m pip install --no-cache-dir -r requirements-worker.txt
COPY worker ./worker
COPY ml/*.py ./ml/
ENV REVIEW_ANALYZER=worker.ml_analyzer:analyze
CMD ["python", "-m", "worker.run", "work"]

FROM base AS web
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
