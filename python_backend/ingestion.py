import io
import ipaddress
import socket
from collections import deque
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from vector_store import add_texts

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
MAX_URL_PAGES = 20
MAX_PAGE_CHARS = 200_000
MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 25 * 1024 * 1024

splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
)


def _index_text(text: str, session_id: str, metadata: dict) -> int:
    chunks = splitter.split_text(text)
    add_texts(chunks, session_id, metadata)
    return len(chunks)


def process_pdf(pdf_bytes: bytes, session_id: str) -> int:
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="No PDF file was uploaded.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds the 25 MB limit.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = " ".join(page.extract_text() or "" for page in reader.pages).strip()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not read the PDF.") from exc
    if not text:
        raise HTTPException(
            status_code=400,
            detail="The PDF contains no readable text. This may be a scanned document.",
        )

    return _index_text(text, session_id, {"source": "pdf"})


def _validate_public_http_url(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
    ):
        raise HTTPException(status_code=400, detail="Enter a valid HTTP or HTTPS URL.")

    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        addresses = socket.getaddrinfo(parts.hostname, port)
    except (socket.gaierror, ValueError) as exc:
        raise HTTPException(status_code=400, detail="The URL host could not be resolved.") from exc

    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise HTTPException(status_code=400, detail="The URL must point to a public host.")

    normalized = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))
    return normalized, parts.netloc.lower()


def _extract_page(html: str, page_url: str) -> tuple[str, list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    meta_parts: list[str] = []
    for meta in soup.find_all("meta"):
        content = (meta.get("content") or "").strip()
        if not content:
            continue
        key = (meta.get("name") or meta.get("property") or "").strip().lower()
        if key in {"description", "og:description", "og:title", "twitter:description", "twitter:title", "keywords", "author"}:
            meta_parts.append(content)
    for element in soup(["script", "style", "noscript", "iframe", "svg", "canvas"]):
        element.decompose()

    body = soup.body or soup
    text = " ".join(body.get_text(" ", strip=True).split())[:MAX_PAGE_CHARS]
    same_origin_links = set()
    origin = urlsplit(page_url).netloc.lower()
    for anchor in soup.select("a[href]"):
        candidate = urljoin(page_url, anchor.get("href", ""))
        parts = urlsplit(candidate)
        if parts.scheme in {"http", "https"} and parts.netloc.lower() == origin:
            same_origin_links.add(urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, "")))
            if len(same_origin_links) >= MAX_URL_PAGES:
                break
    parts_out = [p for p in [title, " ".join(meta_parts), text] if p]
    content = "\n".join(parts_out).strip()
    if content:
        content = f"Source URL: {page_url}\n{content}"
    return content, list(same_origin_links)


def _fetch_page(client: httpx.Client, page_url: str) -> tuple[str, str, str]:
    redirect_url = page_url
    for _ in range(6):
        normalized_url, origin = _validate_public_http_url(redirect_url)
        try:
            with client.stream(
                "GET",
                normalized_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; RagChatBot/1.0; +https://localhost)"},
                follow_redirects=False,
            ) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise HTTPException(status_code=502, detail="Webpage returned an invalid redirect.")
                    redirect_url = urljoin(normalized_url, location)
                    continue
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length:
                    try:
                        declared_size = int(content_length)
                    except ValueError as exc:
                        raise HTTPException(status_code=502, detail="Webpage returned an invalid content length.") from exc
                    if declared_size > MAX_HTML_BYTES:
                        raise HTTPException(status_code=413, detail="Webpage exceeds the 5 MB limit.")
                body = bytearray()
                for part in response.iter_bytes():
                    body.extend(part)
                    if len(body) > MAX_HTML_BYTES:
                        raise HTTPException(status_code=413, detail="Webpage exceeds the 5 MB limit.")
                html = bytes(body).decode(response.encoding or "utf-8", errors="replace")
                return html, normalized_url, origin
        except HTTPException:
            raise
        except httpx.HTTPStatusError as exc:
            # Fallback: use MCP fetch_webpage tool for single-page extraction when direct fetch is blocked.
            try:
                from tools.mcp_server import fetch_webpage as mcp_fetch
                mcp_result = mcp_fetch(normalized_url)
                if isinstance(mcp_result, dict) and mcp_result.get("text"):
                    title = mcp_result.get("title", "")
                    text = (title + "\n" + mcp_result["text"]).strip()
                    html = f"<html><head><title>{title}</title></head><body><p>{text}</p></body></html>"
                    return html, normalized_url, origin
            except Exception:
                pass
            status = exc.response.status_code if exc.response is not None else "error"
            raise HTTPException(status_code=502, detail=f"Could not fetch webpage ({status}): {normalized_url}") from exc
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Could not fetch webpage: {normalized_url}") from exc

    raise HTTPException(status_code=502, detail="Webpage redirected too many times.")


def process_url(start_url: str, session_id: str) -> dict[str, int]:
    start_url, origin = _validate_public_http_url(start_url)
    queue = deque([(start_url, 0)])
    visited: set[str] = set()
    total_chunks = 0
    pages_processed = 0

    with httpx.Client(timeout=10, follow_redirects=False) as client:
        while queue and pages_processed < MAX_URL_PAGES:
            current_url, depth = queue.popleft()
            if current_url in visited:
                continue
            visited.add(current_url)
            html, final_url, final_origin = _fetch_page(client, current_url)
            visited.add(final_url)
            if depth == 0:
                origin = final_origin

            text, links = _extract_page(html, final_url)
            if text:
                total_chunks += _index_text(
                    text,
                    session_id,
                    {"source": "url", "url": final_url, "depth": depth},
                )
            pages_processed += 1

            if depth == 0:
                for link in links:
                    if urlsplit(link).netloc.lower() == origin and link not in visited:
                        queue.append((link, 1))

    return {"pagesProcessed": pages_processed, "totalChunks": total_chunks}
