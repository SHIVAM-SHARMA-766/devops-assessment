FROM node:22-alpine AS build
WORKDIR /app
# The lockfile as well as the manifest, and `npm ci` rather than `npm install`:
# the same commit has to produce the same bundle. Without it a transitive
# dependency publishing a new version changes what an exam is served from, and
# nobody would know which build a given drive actually ran.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
RUN printf 'map $http_upgrade $connection_upgrade {\n  default upgrade;\n  "" close;\n}\n' \
    > /etc/nginx/conf.d/upgrade.conf
COPY security-headers.inc /etc/nginx/conf.d/security-headers.inc
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
