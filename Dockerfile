FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN useradd --create-home --uid 10001 app \
    && mkdir -p staticfiles var reports \
    && chown -R app staticfiles var reports
USER app

EXPOSE 8000
# Static files are collected at start because prod settings need runtime secrets. Migrations and
# the SOC tables load here too (over DIRECT_DATABASE_URL, see config/settings.py) so a deploy
# needs no separate step. load_soc replaces those tables in one transaction, so repeats are safe.
# Render sets $PORT; 1 worker x 4 threads stays inside a 512 MB free instance.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py load_soc && python manage.py load_roles && python manage.py load_pay && python manage.py collectstatic --noinput && gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4"]
