import { splitText } from "./chunker.js";
import { addDocuments } from "./vectorStore.js";

export async function processText({
  text,
  sessionId,
  metadata = {},
  chunkSize,
  overlap,
}) {
  if (!text) return { chunkCount: 0 };

  const chunks = splitText(text, chunkSize, overlap);
  if (chunks.length === 0) return { chunkCount: 0 };

  await addDocuments(chunks, sessionId, metadata);

  return { chunkCount: chunks.length };
}
