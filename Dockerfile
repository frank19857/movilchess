# MovilChess — imagen para Render / Railway / Fly.io / cualquier host con Docker.
# Un solo proceso (uvicorn) porque las partidas viven en memoria.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend

EXPOSE 8000

# --proxy-headers + --forwarded-allow-ips para que detrás del proxy HTTPS
# el QR y las URLs se generen con https:// y no con http://.
CMD uvicorn backend.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips="*"
