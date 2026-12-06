FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY cw_replay ./cw_replay
COPY web ./web
ENV PYTHONUNBUFFERED=1 CONTEST_DIR=/contests OUTPUT_DIR=/output
EXPOSE 8501
CMD ["python", "-m", "cw_replay.server"]
