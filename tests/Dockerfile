FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
ENV UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --group dev
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY schema ./schema
COPY tests ./tests
CMD ["pytest", "-q", "-ra", "-p", "no:cacheprovider", "tests"]
