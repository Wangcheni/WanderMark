ARG PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.12-slim-bookworm

FROM ${PYTHON_IMAGE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WANDERMARK_DATA_DIR=/data
ARG PYPI_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
COPY requirements.txt ./
RUN python -m pip install --disable-pip-version-check --no-cache-dir --timeout 15 --retries 1 \
      --index-url "$PYPI_INDEX" -r requirements.txt \
    && install -d -o 10001 -g 10001 -m 0700 /data \
    && install -o 10001 -g 10001 -m 0600 /dev/null /data/.keep

ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY package-lock.json ./
COPY scripts/install_map_assets.py scripts/install_map_assets.py
RUN python scripts/install_map_assets.py "$NPM_REGISTRY"

COPY manage.py ./
COPY wandermark/ wandermark/
COPY templates/ templates/
COPY static/ static/
COPY tests/ tests/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/login/', timeout=2).close()"]
CMD ["sh", "-c", "python manage.py migrate --noinput && exec python -m wandermark --host 0.0.0.0"]
