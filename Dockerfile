FROM node:22-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/calendar.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ ./src/
COPY frontend/public/ ./public/
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/pulse/backend
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core ffmpeg libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 pulse \
 && useradd --uid 10001 --gid pulse --no-create-home --shell /usr/sbin/nologin pulse \
 && install -d -o pulse -g pulse -m 0700 /opt/pulse/backend/.runtime /opt/pulse/backend/.runtime/notify
COPY backend/requirements.txt backend/requirements-voice.txt backend/cabinet-postgres.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY backend/*.py backend/sber_events.json backend/events-document-demo.json backend/telegram-avatar.jpg ./
COPY backend/data/ ./data/
COPY backend/certs/russian_trusted_root_ca.crt ./certs/
COPY study/student.pdf /opt/pulse/study/student.pdf
COPY --from=ui /build/dist/ /opt/pulse/frontend/dist/
USER 10001:10001
EXPOSE 8783
ENTRYPOINT ["python", "container_start.py"]
CMD ["-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8783", "--workers", "1", "--no-access-log", "--no-proxy-headers"]
