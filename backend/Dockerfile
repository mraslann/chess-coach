FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STOCKFISH_PATH=/usr/games/stockfish

# Native Debian stockfish supports both linux/amd64 and linux/arm64 cleanly.
RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 chesscoach \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin chesscoach

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic
COPY entrypoint.sh /app/entrypoint.sh

RUN pip install --no-cache-dir . \
    && chmod 755 /app/entrypoint.sh \
    && chown -R chesscoach:chesscoach /app

USER chesscoach

EXPOSE 8000

# Use CMD (never ENTRYPOINT) so worker, alembic, and auth_cli overrides stay clean.
CMD ["/app/entrypoint.sh"]
