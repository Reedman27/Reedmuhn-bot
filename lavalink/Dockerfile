# Pre-configured Lavalink node for ReedMuhn's music feature. This bakes in
# application.yml (the youtube-source plugin, filters, etc.) so `docker
# compose up` gives you a working audio backend with no manual Lavalink
# setup - override the password via the LAVALINK_SERVER_PASSWORD env var
# (see docker-compose.yml) rather than editing the baked-in file.
#
# Lavalink is a separate project (https://github.com/lavalink-devs/Lavalink,
# MIT License) - this Dockerfile just packages it with ReedMuhn's config,
# it doesn't modify Lavalink itself.
FROM docker.io/library/eclipse-temurin:21-jre-jammy

ARG LAVALINK_VERSION=4.2.2
# SHA-256 of that version's Lavalink.jar: change both together. GitHub lists it
# next to the file on the release page.
ARG LAVALINK_SHA256=8cb801e591072c3689fafd71ccf571a95a4ead3cc35dfc045e157d763d89119a
WORKDIR /opt/Lavalink

ADD https://github.com/lavalink-devs/Lavalink/releases/download/${LAVALINK_VERSION}/Lavalink.jar /opt/Lavalink/Lavalink.jar
RUN echo "${LAVALINK_SHA256}  /opt/Lavalink/Lavalink.jar" | sha256sum -c -
COPY application.yml /opt/Lavalink/application.yml
COPY --chmod=755 entrypoint.sh /opt/Lavalink/entrypoint.sh

# Matches the uid/gid the official Lavalink image uses, so a mounted
# ./plugins volume with those ownership bits (see Lavalink's docs) works
# here too without extra chown steps.
RUN groupadd -g 322 lavalink \
    && useradd -u 322 -g 322 -m -s /usr/sbin/nologin lavalink \
    && chown -R lavalink:lavalink /opt/Lavalink
USER lavalink

EXPOSE 2333
ENTRYPOINT ["/opt/Lavalink/entrypoint.sh"]
