FROM registry.redhat.io/ubi9/python-312-minimal:latest

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

USER 0
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chown -R 1001:0 /app && chmod -R g=u /app

# Run as a non-root user.
USER 1001

EXPOSE 8000

# Host/port come from API_HOST / API_PORT (a specific internal IP, never 0.0.0.0).
CMD ["python", "-m", "app.run"]
