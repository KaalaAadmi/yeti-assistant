# Core (and the worker, with another command), the Discord bot and the backup job. Build from the repo root:
#   docker build -f deploy/python.Dockerfile --target core --platform linux/amd64 .
# The repo's layout is kept under /app: core finds `prompts/` and its migrations beside its code.

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# the Bitwarden CLI, which reads YETI's collection; the checksum is the release's own
FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS bw
ADD --checksum=sha256:c03ed7f6612a39e9850b53db9154358e301679a162b06f31acd428be3fa6bd88 https://github.com/bitwarden/clients/releases/download/cli-v2026.11.2/bw-oss-linux-2026.11.2.zip /tmp/bw.zip
RUN python -m zipfile -e /tmp/bw.zip /out && chmod 0755 /out/bw

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS core-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /app/core
COPY core/pyproject.toml core/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY core/yeti ./yeti
RUN uv sync --frozen --no-dev

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS discord-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy UV_NO_CACHE=1
COPY core/pyproject.toml core/uv.lock /app/core/
COPY core/yeti /app/core/yeti
WORKDIR /app/discord
COPY discord/pyproject.toml discord/uv.lock ./
COPY discord/yeti_discord ./yeti_discord
RUN uv sync --frozen --no-dev

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS runtime
# nothing that installs stays
RUN rm -rf /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip /usr/local/bin/pip*
# the root is read-only; anything temporary writes under /tmp, which is memory
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Europe/Dublin
USER 10001:10001

FROM runtime AS core
COPY --from=bw /out/bw /usr/local/bin/bw
COPY --from=core-build /app/core /app/core
COPY core/migrations /app/core/migrations
COPY prompts /app/prompts
# the eval cases, run on the box against its own models (made-up data only)
COPY evals /app/evals
WORKDIR /app/core
ENV PATH=/app/core/.venv/bin:/usr/local/bin:/usr/bin:/bin
# --no-proxy-headers: core reads X-Forwarded-For itself, and only from Caddy
CMD ["uvicorn", "yeti.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]

# the nightly backup and the restore: core's code with Postgres's clients, and no vault client
FROM runtime AS backup
USER root
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client-17 && rm -rf /var/lib/apt/lists/*
USER 10001:10001
COPY --from=core-build /app/core /app/core
WORKDIR /app/core
ENV PATH=/app/core/.venv/bin:/usr/local/bin:/usr/bin:/bin
CMD ["python", "-m", "yeti.backup"]

FROM runtime AS discord
COPY --from=discord-build /app/core /app/core
COPY --from=discord-build /app/discord /app/discord
COPY prompts /app/prompts
WORKDIR /app/discord
ENV PATH=/app/discord/.venv/bin:/usr/local/bin:/usr/bin:/bin
CMD ["python", "-m", "yeti_discord"]
