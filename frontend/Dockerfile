FROM node:22-alpine AS build
WORKDIR /app
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
RUN printf 'map $http_upgrade $connection_upgrade {\n  default upgrade;\n  "" close;\n}\n' \
    > /etc/nginx/conf.d/upgrade.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
