from functools import lru_cache

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

import config


@lru_cache(maxsize=1)
def get_vector_store() -> QdrantVectorStore:
    if not config.GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY to enable Gemini embeddings.")
    if not config.QDRANT_URL:
        raise RuntimeError("Set QDRANT_URL to enable the vector database.")
    if "your-qdrant-instance" in config.QDRANT_URL.lower():
        raise RuntimeError("Replace the placeholder QDRANT_URL with a deployed Qdrant URL.")

    distance_names = {
        "cosine": models.Distance.COSINE,
        "dot": models.Distance.DOT,
        "euclid": models.Distance.EUCLID,
        "manhattan": models.Distance.MANHATTAN,
    }
    distance = distance_names.get(config.QDRANT_DISTANCE.lower())
    if distance is None:
        raise ValueError(f"Unsupported QDRANT_DISTANCE: {config.QDRANT_DISTANCE}")

    client = QdrantClient(
        url=config.QDRANT_URL,
        api_key=config.QDRANT_API_KEY,
    )
    if not client.collection_exists(config.QDRANT_COLLECTION):
        client.create_collection(
            collection_name=config.QDRANT_COLLECTION,
            vectors_config=models.VectorParams(
                size=config.QDRANT_VECTOR_SIZE,
                distance=distance,
            ),
        )
    else:
        collection = client.get_collection(config.QDRANT_COLLECTION)
        vectors = collection.config.params.vectors
        existing_size = vectors.size if hasattr(vectors, "size") else None
        if existing_size and existing_size != config.QDRANT_VECTOR_SIZE:
            points_count = collection.points_count or 0
            if points_count == 0:
                client.delete_collection(config.QDRANT_COLLECTION)
                client.create_collection(
                    collection_name=config.QDRANT_COLLECTION,
                    vectors_config=models.VectorParams(
                        size=config.QDRANT_VECTOR_SIZE,
                        distance=distance,
                    ),
                )
            else:
                raise RuntimeError(
                    f"Qdrant collection '{config.QDRANT_COLLECTION}' uses {existing_size}-dim vectors but "
                    f"QDRANT_VECTOR_SIZE={config.QDRANT_VECTOR_SIZE}. Use a new collection or matching embedding size."
                )

    client.create_payload_index(
        collection_name=config.QDRANT_COLLECTION,
        field_name="metadata.sessionId",
        field_schema=models.PayloadSchemaType.KEYWORD,
    )

    embeddings = GoogleGenerativeAIEmbeddings(
        model=config.GEMINI_EMBEDDING_MODEL,
        google_api_key=config.GEMINI_API_KEY,
    )
    return QdrantVectorStore(
        client=client,
        collection_name=config.QDRANT_COLLECTION,
        embedding=embeddings,
    )


def add_texts(chunks: list[str], session_id: str, metadata: dict) -> None:
    if not chunks:
        return
    documents = [
        Document(
            page_content=chunk,
            metadata={"sessionId": session_id, "chunkIndex": index, **metadata},
        )
        for index, chunk in enumerate(chunks, start=1)
    ]
    get_vector_store().add_documents(documents)


def search_documents(
    query: str, session_id: str, limit: int = 5
) -> list[Document]:
    session_filter = models.Filter(
        must=[
            models.FieldCondition(
                key="metadata.sessionId",
                match=models.MatchValue(value=session_id),
            )
        ]
    )
    return get_vector_store().similarity_search(
        query,
        k=limit,
        filter=session_filter,
    )
