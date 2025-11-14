.PHONY: studio inbox run

# Backend (LangGraph Studio) com conda ativado
studio:
	powershell -NoExit -Command "conda activate ebers; cd backend; langgraph dev --allow-blocking"

# Frontend-inbox (Next.js)
inbox:
	powershell -NoExit -Command "cd frontend-inbox; yarn dev"

# Roda backend + frontend juntos (duas janelas — forma estável no Windows)
run:
	cmd /c start "" powershell -NoExit -Command "conda activate ebers; cd backend; langgraph dev --allow-blocking"
	cmd /c start "" powershell -NoExit -Command "cd frontend-inbox; yarn dev"
