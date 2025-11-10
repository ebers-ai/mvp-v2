## backend:
uvicorn pipe.server.webapp:fastapi_app --host 0.0.0.0 --port 2024 --reload
## frontend
npm run dev