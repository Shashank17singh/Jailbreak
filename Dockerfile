# Hugging Face Docker Space: public mode, visitors bring their own keys.
FROM python:3.12-slim

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    LAB_MODE=public \
    PORT=7860 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_HTTP_TIMEOUT=300 \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

# dependencies first, so code edits reuse this layer
COPY --chown=user pyproject.toml uv.lock .python-version ./
RUN pip install --user --no-cache-dir uv==0.13.7 \
    && uv sync --frozen --no-dev --no-install-project

COPY --chown=user . .
# Build the vector index and fetch Chroma's local embedding model now, not on the first visitor's request.
RUN uv sync --frozen --no-dev && uv run --no-sync python -m jailbreak.rag

EXPOSE 7860
CMD ["uv", "run", "--no-sync", "python", "-m", "jailbreak.app"]
