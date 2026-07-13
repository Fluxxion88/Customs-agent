FROM python:3.11-slim

WORKDIR /app

# Install system deps for Playwright
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright chromium with system deps
RUN playwright install --with-deps chromium

COPY . .

EXPOSE 8000

# Startup: run migrations, then start app
# If DATABASE_URL is missing, alembic skips gracefully (won't crash app)
CMD ["sh", "-c", "alembic upgrade head 2>&1 | tee /tmp/migrate.log; python app.py"]
