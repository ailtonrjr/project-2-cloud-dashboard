# ── Base image ──────────────────────────────────────────────
FROM python:3.12-slim

# Set working directory inside container
WORKDIR /app

# Copy dependency file first (layer caching optimization)
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY app.py .

# Expose port 5000 to the host
EXPOSE 5000

# Use gunicorn as the production WSGI server
# Workers: 2 * CPU cores + 1 is the standard rule of thumb
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "app:app"]