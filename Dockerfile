# Single image: builds the dashboard, then serves it and the API from FastAPI.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 MPLBACKEND=Agg VRP_FRONTEND_DIST=/app/frontend/dist
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
# legacy algorithms (imported unchanged by the adapters)
COPY VRPTW_00.py Datos.txt Datos01.txt ./
COPY cvrp/ cvrp/
COPY backend/ backend/
COPY data/ data/
# Optional: 3D buildings for the offline basemap (~7 MB, downloaded from Overture Maps' public S3).
ARG WITH_BUILDINGS=1
RUN if [ "$WITH_BUILDINGS" = "1" ]; then cd backend && python -m vrpplatform.data.build_sevilla --only buildings || echo "buildings download failed; offline basemap will have no buildings"; fi
COPY --from=web /web/dist frontend/dist
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "vrpplatform.api:app", "--host", "0.0.0.0", "--port", "8000"]
