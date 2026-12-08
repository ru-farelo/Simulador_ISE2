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
# Los embeddings van con FastEmbed (onnxruntime). Si alguna dependencia vuelve
# a traer torch (cientos de MB), el build falla aquí.
RUN if pip show torch >/dev/null 2>&1; then echo "torch no debe estar en la imagen" && exit 1; fi

# El modelo de embeddings (~90 MB, ONNX) se descarga al construir, no al
# arrancar: en Render Free el contenedor se duerme y cada arranque en frío
# volvería a bajarlo. HF_HUB_OFFLINE=1 hace que, en ejecución, un modelo que no
# esté en la imagen falle en vez de descargarse a escondidas.
ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL} \
    FASTEMBED_CACHE_PATH=/srv/models
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'])"
ENV HF_HUB_OFFLINE=1

COPY --chown=app:app app ./app
RUN mkdir -p /srv/app/data && chown app:app /srv/app/data

USER app

EXPOSE 8000

# Docker (y docker compose) marcan el contenedor como "healthy" solo si la API
# responde. Se usa Python porque la imagen slim no trae curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
