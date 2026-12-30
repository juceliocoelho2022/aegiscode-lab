FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends clang lld libc6-dev gcc tar ca-certificates curl && rm -rf /var/lib/apt/lists/*
# Official v0.0.26 Linux x86_64 archive, pinned to release SHA-256.
RUN curl -fsSL --retry 2 https://github.com/anomalyco/blood/releases/download/v0.0.26/blood-0.0.26-linux-x86_64.tar.gz -o /tmp/blood.tar.gz \
 && echo '48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6  /tmp/blood.tar.gz' | sha256sum -c - \
 && mkdir /opt/blood && tar -xzf /tmp/blood.tar.gz -C /opt/blood && rm /tmp/blood.tar.gz \
 && binary="$(find /opt/blood -type f -name blood -print -quit)" && test -n "$binary" \
 && chmod 755 "$binary" && ln -s "$binary" /usr/local/bin/blood \
 && store="$(find /opt/blood -name std-store -print -quit)" && test -n "$store" \
 && ln -s "$store" /opt/blood-store
ENV BLOOD_STD_STORE=/opt/blood-store
COPY entry.sh /usr/local/bin/aegis-sandbox-entry
RUN sed -i 's/\r$//' /usr/local/bin/aegis-sandbox-entry && chmod 755 /usr/local/bin/aegis-sandbox-entry && blood --version
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/aegis-sandbox-entry"]
