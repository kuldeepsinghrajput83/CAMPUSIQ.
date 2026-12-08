# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

FROM base AS builder
COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt

FROM base AS runtime
RUN useradd --system --create-home --uid 10001 app
COPY --from=builder /wheels /wheels
COPY requirements.txt .
RUN pip install --no-index --find-links=/wheels -r requirements.txt && rm -rf /wheels
COPY --chown=app:app . .
# Static files are collected at build time (WhiteNoise serves them); the throw-away env never reaches runtime.
RUN DJANGO_SECRET_KEY=build-only DJANGO_DEBUG=false DB_ENGINE=sqlite SECURE_SSL_REDIRECT=false \
    python manage.py collectstatic --noinput && chown -R app:app /app/staticfiles && chmod +x /app/docker-entrypoint.sh
USER app
EXPOSE 8000
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["gunicorn", "-c", "gunicorn.conf.py", "campusiq.wsgi:application"]

# `docker compose --profile test run --rm backend-test` builds this stage (adds pypdf/coverage)
FROM runtime AS test
USER root
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
USER app
CMD ["python", "manage.py", "test"]
