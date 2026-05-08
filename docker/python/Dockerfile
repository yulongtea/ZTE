FROM python:3.10-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
     bash \
     build-essential \
     ca-certificates \
     curl \
     libasound2 \
     libglib2.0-0 \
     libgl1 \
     libportaudio2 \
     libportaudiocpp0 \
     portaudio19-dev \
  && rm -rf /var/lib/apt/lists/*

COPY algorithm/python/requirements.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip \
  && python -m pip install -r /tmp/requirements.txt

COPY algorithm/python/ /app/
COPY configs/ /app/configs/
COPY docker/python/start.sh /app/start.sh

RUN chmod +x /app/start.sh

EXPOSE 8000

ENTRYPOINT ["/app/start.sh"]
