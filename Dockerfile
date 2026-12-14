FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY src ./src
COPY app.py .
COPY data ./data

EXPOSE 8000 8501

CMD ["uvicorn", "flowguard.api:app", "--host", "0.0.0.0", "--port", "8000"]
