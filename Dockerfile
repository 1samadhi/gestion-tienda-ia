# Imagen de la app: slim, usuario sin privilegios, HEALTHCHECK.
# Sin torch: los embeddings del RAG van por fastembed (ONNX). El modelo y el
# índice se generan en el build, así el contenedor arranca sin bajar nada.
FROM python:3.13.9-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    CARPETA_MODELOS=/app/.modelos \
    RUTA_DB=/app/datos/tienda.db \
    MEMORIA_CREW=false \
    LOG_LEVEL=INFO

WORKDIR /app
RUN groupadd --system --gid 10001 tienda \
 && useradd --system --uid 10001 --gid tienda --home-dir /home/tienda --create-home tienda

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --no-install-project && rm -rf /root/.cache

COPY *.py logo.svg ./
COPY .streamlit ./.streamlit
COPY conocimiento ./conocimiento

# Modelo de embeddings + índice Chroma en la imagen. Luego todo offline.
RUN python rag.py --reindexar \
 && mkdir -p /app/datos /app/logs \
 && chown -R tienda:tienda /app/datos /app/logs /app/.indice_rag
ENV HF_HUB_OFFLINE=1

USER tienda
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "python db.py && exec streamlit run app.py --server.port=8501 --server.address=0.0.0.0 --server.headless=true --server.fileWatcherType=none --server.enableXsrfProtection=true --browser.gatherUsageStats=false"]
