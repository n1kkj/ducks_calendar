FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt 'gunicorn>=23,<27' 'whitenoise>=6.8,<7'

COPY manage.py .
COPY ducks ./ducks
COPY calendar_app ./calendar_app
RUN DJANGO_DEBUG=1 python manage.py collectstatic --noinput \
    && useradd --uid 10001 --create-home calendar \
    && install -d -o calendar -g calendar /data \
    && touch /data/.keep \
    && chown calendar:calendar /data/.keep

USER calendar
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn --bind 0.0.0.0:8000 ducks.container_wsgi:application"]
