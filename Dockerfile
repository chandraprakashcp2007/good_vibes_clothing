FROM python:3.12-slim
RUN useradd -m good-vibes && mkdir /data && chown good-vibes /data
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY server.py db_adapter.py seed.json ./
COPY storage_adapter.py ./
COPY migrations ./migrations
COPY scripts ./scripts
COPY web ./web
ENV GV_DB=/data/good-vibes.db GV_STORAGE_DIR=/data GV_HOST=0.0.0.0 GV_SECURE=1 GV_TRUST_PROXY=1 PYTHONUNBUFFERED=1
VOLUME /data
USER good-vibes
EXPOSE 8000
HEALTHCHECK --interval=30s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/healthz'%os.environ.get('PORT','8000'))"
CMD ["python", "server.py"]
