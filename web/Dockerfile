FROM node:22-alpine AS builder

WORKDIR /app
ARG PUBLIC_ADS_ENABLED=false
ARG PUBLIC_CHIRP_EXPORT_PRO_GATE=false
ARG PUBLIC_SITE_URL=http://localhost:8080

ENV PUBLIC_ADS_ENABLED=$PUBLIC_ADS_ENABLED \
    PUBLIC_CHIRP_EXPORT_PRO_GATE=$PUBLIC_CHIRP_EXPORT_PRO_GATE \
    PUBLIC_SITE_URL=$PUBLIC_SITE_URL

COPY web/package.json ./
RUN npm install --no-audit --no-fund

COPY web/ ./
RUN npm run build

FROM nginx:1.27-alpine

COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
