# syntax=docker/dockerfile:1
# Multi-stage production build for NetPilot React + Vite frontend served via Nginx.

FROM node:22-alpine AS builder

WORKDIR /app

# Install exact dependencies from lockfile first for layer caching.
COPY package.json package-lock.json ./
RUN npm ci

# Copy application source and Vite config (production build uses relative /api and /healthz paths).
COPY index.html vite.config.js ./
COPY public ./public
COPY src ./src

RUN npm run build

FROM nginx:1.27-alpine AS runtime

# Replace default Nginx site config with NetPilot SPA + controller reverse-proxy configuration.
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Serve compiled Vite assets from Nginx web root.
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
