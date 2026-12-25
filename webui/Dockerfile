FROM docker.io/library/python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

# Build context is the repo root (see docker-compose.yml) so the files shared
# with the bot can be copied in: one db.py, not two.
COPY webui/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY core/__init__.py core/redis_client.py core/safe_feed.py core/roles.py core/requester.py ./core/
COPY core/db/ ./core/db/
COPY webui/ .

VOLUME ["/app/data"]

# The app's own code stays owned by root, so a bug in the app can't be used to
# rewrite it. Only the data folder is writable by the user the app runs as.
RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data \
    && chown appuser:appuser /app/data

# Fix ownership of the mounted /app/data volume before dropping to appuser -
# it's mounted from the host and may not match appuser's UID (a fresh dir,
# a root-owned one, or a leftover UID from before this image added a
# non-root user), which would otherwise make every write inside it -
# webui_secret_key, bot.db - fail with PermissionError and crash-loop the
# container. Only this app's own files are touched (see the bot Dockerfile:
# ./data also holds redis/ and lavalink-plugins/ owned by other containers).
EXPOSE 8080
CMD ["sh", "-c", "chown appuser:appuser /app/data && find /app/data -maxdepth 1 -type f \\( -name 'bot.db*' -o -name webui_secret_key \\) -exec chown appuser:appuser {} + && { [ ! -d /app/data/logs ] || chown -R appuser:appuser /app/data/logs; } && exec gosu appuser uvicorn main:app --host 0.0.0.0 --port 8080"]
