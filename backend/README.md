# backend

Django project for backend services.

Structure:

```text
backend/
  manage.py
  core/
    settings.py
    urls.py
  control_review/
    models.py
    admin.py
    urls.py
```

Local commands:

```bash
cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8001
```

Health check:

```bash
curl http://127.0.0.1:8001/control-review/health/
```
