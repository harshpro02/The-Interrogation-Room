FROM python:3.12-alpine

WORKDIR /app
COPY relay.py .

RUN adduser -D -H -s /sbin/nologin relay
USER relay

ENV PYTHONUNBUFFERED=1 PORT=8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"

CMD ["python", "-I", "relay.py"]
