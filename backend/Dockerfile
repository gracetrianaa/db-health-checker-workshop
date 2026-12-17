FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system sentinel && useradd --system --gid sentinel --home-dir /app --shell /usr/sbin/nologin sentinel

COPY pyproject.toml ./
COPY app ./app
RUN pip install .

COPY alembic.ini ./
COPY alembic ./alembic
COPY scripts ./scripts
RUN chmod +x /app/scripts/start.sh && chown -R sentinel:sentinel /app

USER sentinel

EXPOSE 8000

CMD ["/app/scripts/start.sh"]
