FROM python:3.11.7-alpine3.19

RUN apk add --no-cache libffi openssl

RUN adduser -D -s /bin/sh botuser

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt && \
    rm -rf /root/.cache/pip && \
    find /usr/local/lib/python3.11 -name "*.pyc" -delete && \
    find /usr/local/lib/python3.11 -type d -name "__pycache__" -exec rm -r {} + 2>/dev/null

COPY telemt-bot.py .
RUN mkdir -p /app/logs && chown -R botuser:botuser /app

USER botuser
CMD ["/bin/sh", "-c", "python3 -u telemt-bot.py"]
