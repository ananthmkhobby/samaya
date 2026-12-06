FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=config.settings.prod
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --create-home --uid 10001 app
COPY --chown=app:app . .
# Collect admin static files at build time (read-only root filesystem at run time). Dummy values are for the build step only.
RUN DJANGO_SETTINGS_MODULE=config.settings.base DJANGO_SECRET_KEY=build-only-not-a-secret POSTGRES_DB=build POSTGRES_USER=build POSTGRES_PASSWORD=build python manage.py collectstatic --noinput \
    && chown -R app:app /app/static
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import os,sys,urllib.request as u;h=(os.environ.get('DJANGO_ALLOWED_HOSTS') or 'localhost').split(',')[0].strip();r=u.Request('http://127.0.0.1:8000/health/live',headers={'Host':h});sys.exit(0 if u.urlopen(r,timeout=2).status==200 else 1)"
CMD ["gunicorn","config.wsgi:application","--bind","0.0.0.0:8000","--workers","3","--timeout","30","--max-requests","1000","--max-requests-jitter","100","--access-logfile","-"]
