FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.13.14 && uv sync --frozen --no-dev
COPY config config
COPY kairo kairo
COPY manage.py .
USER 10001
CMD ["gunicorn","--no-control-socket","--bind","0.0.0.0:8000","--workers","2","config.wsgi:application"]
