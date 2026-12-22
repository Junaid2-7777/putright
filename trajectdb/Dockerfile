# TrajectDB v1.12.0, the official Linux build from Future AGI's GitHub release, checked against its published SHA-256.
FROM ubuntu:24.04
ADD --checksum=sha256:e7ba1e628add53450616b94f78d1e763bd42b2c7a728671a87030e819aedda61 https://github.com/future-agi/trajectdb/releases/download/v1.12.0/trajectdb-v1.12.0-linux-amd64.tar.gz /tmp/trajectdb.tar.gz
RUN tar -xzf /tmp/trajectdb.tar.gz -C /usr/local/bin trajectdb && rm /tmp/trajectdb.tar.gz && useradd --uid 10001 trajectdb && install -d -o trajectdb /data
USER trajectdb
WORKDIR /data
VOLUME /data
ENTRYPOINT ["trajectdb"]
