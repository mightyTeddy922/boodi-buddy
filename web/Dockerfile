FROM python:3.10.20-slim-bookworm

WORKDIR /app/web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py auth.py game_api.py setup_auth.py start-web.sh index.html ./
COPY static/ ./static/

USER 10001:10001
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:5000/', timeout=2).status == 200"]
CMD ["/app/web/start-web.sh"]
