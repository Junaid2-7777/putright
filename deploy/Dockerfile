# The desk for a service with pages. Answers about code need a machine that runs Docker itself: see README.md.
FROM ghcr.io/astral-sh/uv:0.9-python3.12-trixie-slim
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY data data
COPY evidence evidence
COPY docker docker
COPY deploy/start.sh deploy/
RUN uv sync --frozen --no-dev && useradd --create-home putright && mkdir -p /keep .cache && chown -R putright /keep .cache
USER putright
ENV PORT=8080 PUTRIGHT_SERVICE=docker-hub PUTRIGHT_OPTIONS=""
# What it does stands in the script: it takes the pages and the past answers from /keep, if they are there.
CMD ["sh", "deploy/start.sh", "/keep"]
