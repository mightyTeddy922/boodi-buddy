FROM python:3.10.20-slim-bookworm

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ble_codec.py control.py index.html ./
COPY arduino/__init__.py arduino/device.py ./arduino/
COPY jetson/ ./jetson/
COPY static/ ./static/

USER 10001:10001
CMD ["gunicorn", "--bind", "0.0.0.0:5100", "--workers", "1", "app:app"]
