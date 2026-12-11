FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/mission95 ./mission95
RUN pip install --no-cache-dir . && useradd --system --no-create-home mission95
COPY --from=web /web/dist /app/static
COPY samples ./samples
ENV MISSION95_STATIC_DIR=/app/static MISSION95_HOST=0.0.0.0 MISSION95_PORT=3010
USER mission95
EXPOSE 3010
CMD ["python", "-m", "mission95"]
