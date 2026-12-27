# The web app, as Next's standalone build. It carries no domain: it calls core on its own origin.
#   docker build -f deploy/web.Dockerfile --platform linux/amd64 .

FROM node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS build
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY packages/api-client/package.json packages/api-client/package-lock.json packages/api-client/
COPY apps/web/package.json apps/web/package-lock.json apps/web/
COPY packages/design-tokens packages/design-tokens
RUN cd packages/api-client && npm ci --ignore-scripts
RUN cd apps/web && npm ci
COPY packages/api-client packages/api-client
COPY apps/web apps/web
RUN cd apps/web && npm run build

# no shell, no package manager: node and the built app
FROM gcr.io/distroless/nodejs24-debian13:nonroot@sha256:5fdb66b60fd1637afb585b529db7d4a3c58df77d6deecae93e6fb918844497fe
WORKDIR /app
COPY --from=build /app/apps/web/.next/standalone /app
COPY --from=build /app/apps/web/.next/static /app/apps/web/.next/static
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000 TZ=Europe/Dublin
USER 65532:65532
CMD ["apps/web/server.js"]
