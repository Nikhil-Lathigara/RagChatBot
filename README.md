# RagChatBot

RagChatBot is a retrieval-augmented chatbot for asking questions about user-provided PDFs and webpages. The existing React/Vite interface is retained; the active API is implemented in Python with FastAPI, CrewAI, LangChain, and Qdrant.

## Features

- Upload PDFs, extract their text, split it into overlapping chunks, and index them.
- Submit a webpage URL for text extraction and same-origin linked-page crawling (up to 20 pages).
- Retrieve relevant chunks from Qdrant, scoped to the browser session.
- Use a CrewAI agent to answer questions from retrieved context, with a LangChain-backed knowledge-base search tool.
- Keep chat history and session IDs in browser `localStorage`.
- Run locally with Docker Compose or deploy the Python API to Render and the UI to Vercel.

## Technology

- **UI:** React, Vite, Tailwind CSS, Framer Motion
- **API:** Python 3.11+, FastAPI
- **Agent and retrieval:** CrewAI and LangChain with Gemini chat and embedding models
- **Vector database:** Qdrant

## Local development

Start Qdrant locally (or provide a remote Qdrant URL), then configure the Python API:

```powershell
Copy-Item python_backend\.env.example python_backend\.env
```

Set `GEMINI_API_KEY` and, if needed, `QDRANT_URL` and `QDRANT_API_KEY` in `python_backend\.env`. The Gemini key is used for both chat and embeddings.

Run the API:

```powershell
cd python_backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

Run the existing UI in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

The UI uses `http://localhost:5000` by default. To point it elsewhere, set `VITE_BACKEND_URL` in `frontend\.env`.

## Docker Compose

Copy the root environment template and set `GEMINI_API_KEY`, then run:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

The UI is available at `http://localhost`, the API at `http://localhost:5000`, and Qdrant at `http://localhost:6333`. Compose starts Qdrant with persistent local storage.

## Deployment

- **Render API:** The `render.yaml` service uses `python_backend` as its root. Set `GEMINI_API_KEY`, `QDRANT_URL`, and any required Qdrant credentials in the Render dashboard.
- **Vercel UI:** Deploy `frontend` as the project root and set `VITE_BACKEND_URL` to the deployed API base URL.
- Add the deployed UI origin to the API's comma-separated `FRONTEND_ORIGINS`.

## Configuration

See [python_backend/.env.example](python_backend/.env.example) for supported settings. The default `gemini-embedding-001` model produces 3072-dimensional vectors, matching the default `QDRANT_VECTOR_SIZE`. The Python service uses a separate `ragchatbot_gemini` collection by default so its embeddings do not conflict with vectors from the previous backend or earlier Python configuration.

The prior JavaScript backend remains in `backend/` and is not used by the updated Docker Compose or Render configuration.
