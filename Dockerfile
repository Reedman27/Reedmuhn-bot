FROM docker.io/library/python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# bot.db lives here via DB_PATH - mount this as a volume (see
# docker-compose.yml) so the database survives container recreation/updates.
VOLUME ["/app/data"]

# The app's own code stays owned by root, so a bug in the app can't be used to
# rewrite it. Only the data folder is writable by the user the app runs as.
RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data \
    && chown appuser:appuser /app/data

# Fix ownership of the mounted /app/data volume before dropping to appuser -
# it's mounted from the host and may not match appuser's UID (a fresh dir,
# a root-owned one, or a leftover UID from before this image added a
# non-root user), which would otherwise make every write inside it - bot.db,
# logs/ - fail with PermissionError and crash-loop the container.
#
# Only the files this app owns are touched. ./data also holds redis/ and
# lavalink-plugins/, which belong to those containers' own users; the old
# recursive `chown -R /app/data` re-owned them on every start and could break
# Redis AOF rewrites and Lavalink plugin downloads.
STOPSIGNAL SIGTERM
CMD ["sh", "-c", "chown appuser:appuser /app/data && find /app/data -maxdepth 1 -type f \\( -name 'bot.db*' -o -name webui_secret_key \\) -exec chown appuser:appuser {} + && { [ ! -d /app/data/logs ] || chown -R appuser:appuser /app/data/logs; } && exec gosu appuser python bot.py"]
