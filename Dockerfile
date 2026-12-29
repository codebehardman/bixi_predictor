# One image for every Python program in the project. docker-compose.prod.yml picks the command.

FROM node:24-slim AS dashboard
WORKDIR /dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# LightGBM needs the OpenMP library.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./
COPY --from=dashboard /dashboard/dist ./dashboard/dist
USER 1000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
