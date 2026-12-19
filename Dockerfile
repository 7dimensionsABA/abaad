FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DEBUG=0 SECRET_KEY=build-only python manage.py collectstatic --noinput
EXPOSE 8000
# عند كل تشغيل: تحديث قاعدة البيانات، بنك المهارات (لا يكرر)، مدير المنصة (مرة واحدة)، ثم الخادم
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py seed_skills && python manage.py ensure_platform_admin && (python manage.py seed_trial_demo --backfill || true) && gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 3 --timeout 60 --access-logfile -"]
