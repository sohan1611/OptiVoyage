FROM node:26-alpine AS build
WORKDIR /app
COPY web/package.json web/pnpm-lock.yaml ./web/
RUN npm install --global "$(node -p 'require("./web/package.json").packageManager')"
RUN pnpm -C web install --frozen-lockfile --store-dir /pnpm/store
COPY web/index.html web/vite.config.ts web/tsconfig*.json web/playwright.config.ts ./web/
COPY web/src ./web/src
COPY web/public ./web/public
COPY web/e2e ./web/e2e
ENV VITE_API_MOCKS=false
ARG VITE_API_BASE_URL=/api/v1
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN pnpm -C web build

FROM nginx:alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/web/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
