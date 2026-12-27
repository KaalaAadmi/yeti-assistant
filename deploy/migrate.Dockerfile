# Applies the migrations with the owner's login, then exits. Core waits for it.
FROM ghcr.io/amacneil/dbmate:2.39.0@sha256:cf738768465232029c7f74bf0512f8e7d3a50e074ee59dcdc36843b5916b46a4
COPY core/migrations /db/migrations
USER 10001:10001
ENTRYPOINT ["dbmate", "--migrations-dir", "/db/migrations", "--no-dump-schema", "--wait", "migrate"]
