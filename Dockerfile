FROM rclone/rclone:1.76.1 AS rclone

FROM python:3.15-alpine
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_ROOT=/data CONFIG_DIR=/config \
    RCLONE_CONFIG=/config/rclone.conf RCLONE_CACHE_DIR=/tmp/rclone
WORKDIR /app
RUN apk add --no-cache ffmpeg
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY LICENSE requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y -q --root-user-action=ignore pip && \
    python -m compileall -q "$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
COPY app/ .
RUN python -m compileall -q . && chmod -R a+rX .
USER 1000:1000
EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=10s --start-period=3m \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/healthz', timeout=8)"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8765", "--no-access-log", "--no-server-header", "--no-proxy-headers"]
