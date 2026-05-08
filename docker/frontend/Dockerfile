FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY frontend_proxy_server.py /app/frontend_proxy_server.py
COPY frontend/ /app/frontend/

EXPOSE 8080

ENTRYPOINT ["python", "/app/frontend_proxy_server.py"]
