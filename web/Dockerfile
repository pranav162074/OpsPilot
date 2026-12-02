# syntax=docker/dockerfile:1.7
#
# The OpsPilot dashboard (Next.js), as a standalone Node server.
#
#   docker build -t opspilot-web ./web
#
# deps → build → a runtime with only Next's traced server files, as an unprivileged user.
# OPSPILOT_API_URL is read at runtime (server-side only), so one image serves any cluster.

ARG NODE_VERSION=22

FROM node:${NODE_VERSION}-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund

FROM node:${NODE_VERSION}-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:${NODE_VERSION}-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3100 \
    HOSTNAME=0.0.0.0
# server.js and the node_modules it needs, then the static assets it serves
COPY --from=build --chown=10001:10001 /app/.next/standalone ./
COPY --from=build --chown=10001:10001 /app/.next/static ./.next/static
USER 10001:10001
EXPOSE 3100
CMD ["node", "server.js"]
