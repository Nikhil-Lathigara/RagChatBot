import "dotenv/config";
import { OpenAIEmbeddings } from "@langchain/openai";

const embeddings = new OpenAIEmbeddings({
  model: "nvidia/llama-3.2-nemoretriever-300m-embed-v1",
  apiKey: process.env.OPENROUTER_API_KEY,
  configuration: {
    baseURL: "https://integrate.api.nvidia.com/v1",
  },
});

export async function getEmbeddings(text) {
  return embeddings.embedQuery(text);
}

export async function getEmbeddingsForDocuments(texts) {
  return embeddings.embedDocuments(texts);
}

export { embeddings };
