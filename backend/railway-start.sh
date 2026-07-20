set -e

python backend/manage.py migrate
exec uvicorn core.asgi:application --app-dir backend --host 0.0.0.0 --port "${PORT:-8000}"
