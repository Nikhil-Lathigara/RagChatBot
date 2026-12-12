import "dotenv/config";
import { QdrantVectorStore } from "@langchain/qdrant";
import { QdrantClient } from "@qdrant/qdrant-js";
import { embeddings } from "./embeddings.js";

const COLLECTION_NAME = process.env.QDRANT_COLLECTION;
const VECTOR_SIZE = Number(process.env.QDRANT_VECTOR_SIZE || 4096);
const DISTANCE = process.env.QDRANT_DISTANCE || "Cosine";

const rawClient = new QdrantClient({
  url: process.env.QDRANT_URL,
  apiKey: process.env.QDRANT_API_KEY,
  checkCompatibility: false,
});

let vectorStore = null;

async function ensureCollection() {
  try {
    await rawClient.getCollection(COLLECTION_NAME);
  } catch {
    await rawClient.createCollection(COLLECTION_NAME, {
      vectors: { size: VECTOR_SIZE, distance: DISTANCE },
    });
  }
  try {
    await rawClient.createPayloadIndex(COLLECTION_NAME, {
      field_name: "sessionId",
      field_schema: "keyword",
    });
  } catch {
  }
}

async function getStore() {
  if (vectorStore) return vectorStore;
  await ensureCollection();
  vectorStore = await QdrantVectorStore.fromExistingCollection(embeddings, {
    client: rawClient,
    collectionName: COLLECTION_NAME,
  });
  return vectorStore;
}

export async function initializeVectorStore() {
  await ensureCollection();
}

export async function searchDocuments(query, sessionId, k = 5) {
  const store = await getStore();
  const filter = sessionId
    ? { must: [{ key: "sessionId", match: { value: sessionId } }] }
    : undefined;
  const results = await store.similaritySearch(query, k, filter);
  return results.map((r) => r.pageContent);
}

export async function searchDocumentsWithMetadata(query, sessionId, k = 5) {
  const store = await getStore();
  const filter = sessionId
    ? { must: [{ key: "sessionId", match: { value: sessionId } }] }
    : undefined;
  return store.similaritySearch(query, k, filter);
}

export async function addDocuments(texts, sessionId, metadata = {}) {
  const store = await getStore();
  const docs = texts.map((text, i) => ({
    pageContent: text,
    metadata: { sessionId, chunkIndex: i + 1, ...metadata },
  }));
  await store.addDocuments(docs);
}
