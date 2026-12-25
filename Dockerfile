# Kosha in a container:   docker compose up --build    then open http://localhost:8001
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN SECRET_KEY=only-for-building python manage.py collectstatic --noinput -v0
# Runs as a normal user, not root. Kosha's own secret keys live in /data (a Docker volume), so they survive updates.
RUN useradd --create-home kosha && mkdir -p /data && chown kosha /data
USER kosha
VOLUME ["/data"]
EXPOSE 8000
CMD ["gunicorn", "config.wsgi"]
