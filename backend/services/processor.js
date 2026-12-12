import axios from "axios";
import { extractPageContent } from "./extractor.js";
import { splitText } from "./chunker.js";
import { addDocuments } from "./vectorStore.js";

export async function processPage({ url, sessionId, depth, config }) {
  const { data: html } = await axios.get(url, { timeout: 10000 });
  const { title, text, links } = extractPageContent(html, url, config.maxChars);

  if (!text) return { chunks: 0, links: [] };

  const chunks = splitText(text, config.chunkSize, config.overlap);
  if (chunks.length > 0) {
    await addDocuments(chunks, sessionId, { url, title, depth });
  }

  return { chunks: chunks.length, links };
}
