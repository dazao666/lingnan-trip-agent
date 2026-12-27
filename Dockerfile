FROM python:3.12-slim

# 运行时不依赖第三方包；仅使用标准库启动 HTTP 服务。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8765

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY --chown=appuser:appuser server.py ./
COPY --chown=appuser:appuser agent ./agent
COPY --chown=appuser:appuser data ./data
COPY --chown=appuser:appuser web ./web

USER appuser
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8765') + '/api/health', timeout=2)"]

CMD ["python", "-u", "server.py"]
