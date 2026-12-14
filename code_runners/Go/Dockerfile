FROM golang:1.21

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv && \
    rm -rf /var/lib/apt/lists/* && \
    pip3 install --no-cache-dir --break-system-packages fastapi uvicorn awslambdaric

RUN GOCACHE=/opt/gocache go build std

COPY run.sh .
COPY server.py .
RUN chmod +x run.sh

EXPOSE 9000

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "9000"]
