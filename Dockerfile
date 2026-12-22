FROM python:3.12-alpine3.25

RUN apk add --no-cache libffi openssl

RUN adduser -D -s /bin/sh botuser

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt && \
    rm -rf /root/.cache/pip && \
    find /usr/local/lib/python3.12 -name "*.pyc" -delete && \
    find /usr/local/lib/python3.12 -type d -name "__pycache__" -exec rm -r {} + 2>/dev/null

COPY telemt-bot.py .
COPY telemt_bot ./telemt_bot
RUN mkdir -p /app/logs && chown -R botuser:botuser /app

USER botuser
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
STOPSIGNAL SIGTERM
CMD ["/bin/sh", "-c", "python3 -u telemt-bot.py"]
