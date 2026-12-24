# The desk for a service with pages. Answers about code need a machine that runs Docker itself: see README.md.
FROM ghcr.io/astral-sh/uv:0.9-python3.12-trixie-slim
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY data data
COPY evidence evidence
COPY docker docker
RUN uv sync --frozen --no-dev && useradd --create-home putright && mkdir -p /keep .cache && chown -R putright /keep .cache
USER putright
ENV PORT=8080 PUTRIGHT_SERVICE=docker-hub PUTRIGHT_OPTIONS=""
# The pages live beside the ledger, because the ledger remembers which version it stands on.
CMD ["sh", "-c", "[ -d /keep/$PUTRIGHT_SERVICE ] || cp -r data/pages/$PUTRIGHT_SERVICE /keep/; exec uv run --no-sync putright serve --host 0.0.0.0 --port $PORT --pages /keep/$PUTRIGHT_SERVICE --answers /keep/$PUTRIGHT_SERVICE/past-answers.csv --db /keep/ledger.db $PUTRIGHT_OPTIONS"]
