FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CHROME_BINARY=/usr/bin/chromium \
    CHROMEDRIVER_PATH=/usr/bin/chromedriver

RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium chromium-driver \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . .

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin portaria \
    && mkdir -p /var/lib/portaria/snapshots /var/lib/portaria/share \
    && chown -R portaria:portaria /app /var/lib/portaria

USER portaria
EXPOSE 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:1000/health/live', timeout=3)"

CMD ["gunicorn", "--bind", "0.0.0.0:1000", "--workers", "2", "--threads", "4", "--access-logfile", "-", "--error-logfile", "-", "proxy:app"]
