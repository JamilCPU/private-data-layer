FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY ledger.py middleware.py server.py ./
USER 10001:10001
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn","server:app","--factory","--host","0.0.0.0","--port","8000"]
