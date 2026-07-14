# Ebers Workflow Next

Next.js frontend for the Django workflow orchestrator.

```bash
npm install
npm run dev
```

Configuration:

```bash
NEXT_PUBLIC_DJANGO_API_BASE=http://127.0.0.1:8000
```

The app talks to:

- `GET /workflow/runs/`
- `POST /workflow/runs/`
- `GET /workflow/runs/{run_id}/`

It is intentionally separate from the existing Vite frontend so the migration can
be compared safely.
