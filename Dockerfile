FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini main.py ./
COPY migrations ./migrations
COPY rodnik ./rodnik
COPY webapp ./webapp

EXPOSE 8000
CMD ["python", "-X", "faulthandler", "main.py"]
