FROM python:3.12-slim

# Sin .pyc, logs sin buffer y sin caché de pip dentro de la imagen.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Usuario sin privilegios: si alguien explota la app, no es root dentro del
# contenedor. UID 1000 = el usuario habitual en Linux, para que pueda escribir
# en el volumen montado en /srv/app/data (ver docker-compose.yml).
RUN useradd --create-home --uid 1000 app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=app:app app ./app
RUN mkdir -p /srv/app/data && chown app:app /srv/app/data

USER app

EXPOSE 8000

# Docker (y docker compose) marcan el contenedor como "healthy" solo si la API
# responde. Se usa Python porque la imagen slim no trae curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
