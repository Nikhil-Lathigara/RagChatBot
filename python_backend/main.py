import logging
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import config
from ingestion import MAX_PDF_BYTES, process_pdf, process_url
from rag_agent import answer_question
from vector_store import search_documents

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="RagChatBot API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UrlUpload(BaseModel):
    url: str
    sessionId: str


class ChatRequest(BaseModel):
    query: str | None = None
    question: str | None = None
    message: str | None = None
    sessionId: str
    urlContext: str | None = None


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "configuration": {
            "gemini": bool(config.GEMINI_API_KEY),
            "qdrantUrl": bool(
                config.QDRANT_URL
                and "your-qdrant-instance" not in config.QDRANT_URL.lower()
            ),
        },
    }


@app.post("/upload/pdf")
async def upload_pdf(
    file: UploadFile = File(...),
    sessionId: str = Form(..., min_length=1, max_length=128),
):
    try:
        pdf_bytes = await file.read(MAX_PDF_BYTES + 1)
        chunk_count = await run_in_threadpool(process_pdf, pdf_bytes, sessionId)
        return {"message": "PDF processed successfully", "chunkCount": chunk_count}
    except HTTPException:
        raise
    except RuntimeError as exc:
        logger.exception("PDF processing configuration failed")
        raise HTTPException(
            status_code=503,
            detail=f"Backend configuration error: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("PDF processing failed")
        raise HTTPException(status_code=500, detail="Failed to process PDF.") from exc


@app.post("/upload/url")
async def upload_url(request: UrlUpload):
    if not request.url.strip() or not request.sessionId.strip():
        raise HTTPException(status_code=400, detail="URL and sessionId are required.")
    try:
        result = await run_in_threadpool(
            process_url, request.url.strip(), request.sessionId.strip()
        )
        return {"success": True, **result}
    except HTTPException:
        raise
    except RuntimeError as exc:
        logger.exception("URL processing configuration failed")
        raise HTTPException(
            status_code=503,
            detail=f"Backend configuration error: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("URL processing failed")
        detail = str(exc) or "Failed to process URL."
        raise HTTPException(status_code=500, detail=f"Failed to process URL: {detail}") from exc


@app.post("/chat")
async def chat(request: ChatRequest):
    query = request.query or request.question or request.message
    session_id = request.sessionId
    if not isinstance(query, str) or not query.strip():
        raise HTTPException(status_code=400, detail="Query is required.")
    if not isinstance(session_id, str) or not session_id.strip():
        raise HTTPException(status_code=400, detail="sessionId is required.")

    session_id = session_id.strip()
    try:
        documents = await run_in_threadpool(search_documents, query, session_id)
        manual_context = request.urlContext
        context_parts = []
        for document in documents:
            source = document.metadata.get("source", "source")
            url = document.metadata.get("url")
            label = f"[Source: {source}{f' | {url}' if url else ''}]"
            context_parts.append(f"{label}\n{document.page_content}")
        if isinstance(manual_context, str) and manual_context.strip():
            context_parts.append(manual_context.strip())
        context = "\n\n".join(context_parts)[:12_000]

        if not context:
            fallback = (
                "I could not find indexed context for this session yet. "
                "Please upload a PDF/URL first, then ask again."
            )
            return {
                "success": True,
                "answer": fallback,
                "reply": fallback,
                "contextChunks": 0,
            }

        reply = await run_in_threadpool(
            answer_question, query.strip(), session_id, context
        )
        return {
            "success": True,
            "answer": reply,
            "reply": reply,
            "contextChunks": len(documents),
        }
    except HTTPException:
        raise
    except RuntimeError as exc:
        logger.exception("Chat configuration failed")
        raise HTTPException(
            status_code=503,
            detail=f"Backend configuration error: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("Chat request failed")
        raise HTTPException(status_code=500, detail="Chat request failed.") from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
