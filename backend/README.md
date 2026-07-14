# backend

Django project for backend services and workflow orchestration.

Structure:

```text
backend/
  manage.py
  core/
    settings.py
    urls.py
  workflow/
    models.py
    admin.py
    runner.py
    urls.py
```

Local commands:

```bash
cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Health check:

```bash
curl http://127.0.0.1:8000/workflow/health/
```

Start a service-orchestrated run:

```bash
curl -X POST http://127.0.0.1:8000/workflow/runs/ \
  -H 'Content-Type: application/json' \
  -d '{"text":"Paciente refere dor abdominal. Nega febre.","session_id":"demo"}'
```

The workflow app coordinates the nine Cloud Run packages through HTTP when
`PIPE_SERVICE_<SERVICE>_URL` is configured. Without those URLs it uses the local
FastAPI apps directly, which keeps development and tests self-contained.

Artifacts are referenced by `ArtifactReference` and stored under
`PIPE_ARTIFACT_ROOT` or `pipe/artifacts` by default.
