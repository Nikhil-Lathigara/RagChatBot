import express from "express";
import dotenv from "dotenv";
import { searchDocuments } from "../services/vectorStore.js";
import { chatWithAgent } from "../services/ragAgent.js";

dotenv.config();
const router = express.Router();

const MAX_CONTEXT_CHARS = Number(process.env.MAX_CONTEXT_CHARS || 12000);

function formatContext(chunks, manualContext) {
  const sections = chunks
    .map((chunk, i) => `[Chunk ${i + 1}]\n${chunk}`);

  const extra = (manualContext || "").trim();
  if (extra) sections.push(`[Manual Context]\n${extra}`);

  return sections.join("\n\n").slice(0, MAX_CONTEXT_CHARS);
}

function escapePromptDelimiter(text) {
  return String(text)
    .replace(/<retrieved_context>/gi, "<\\retrieved_context>")
    .replace(/<\/retrieved_context>/gi, "<\\/retrieved_context>")
    .replace(/<user_request>/gi, "<\\user_request>")
    .replace(/<\/user_request>/gi, "<\\/user_request>");
}

router.post("/chat", async (req, res) => {
  try {
    const { query: q, question, message, urlContext, sessionId } = req.body;
    const query = q || question || message;

    if (!query) {
      return res.status(400).json({ error: "Query is required" });
    }

    let retrievedChunks = await searchDocuments(query, sessionId);

    if ((!retrievedChunks || retrievedChunks.length === 0) && sessionId) {
      retrievedChunks = await searchDocuments(query);
    }

    const hasContext = retrievedChunks && retrievedChunks.length > 0;

    if (!hasContext && !urlContext) {
      const fallback = "I could not find indexed context for this session yet. Please upload a PDF/URL first, then ask again.";
      return res.json({
        success: true,
        answer: fallback,
        reply: fallback,
        contextChunks: 0,
      });
    }

    const context = formatContext(retrievedChunks || [], urlContext);
    const agentQuery = `<retrieved_context>\n${escapePromptDelimiter(context)}\n</retrieved_context>\n\n<user_request>\n${escapePromptDelimiter(query)}\n</user_request>\n\nGive a concise, factual answer grounded only in the retrieved context.`;

    const result = await chatWithAgent(agentQuery, sessionId, urlContext);

    res.json({
      success: true,
      answer: result.answer,
      reply: result.reply,
      contextChunks: retrievedChunks ? retrievedChunks.length : 0,
    });
  } catch (error) {
    console.error("Error in chatbot query:", error);
    res.status(500).json({ error: "Something went wrong" });
  }
});

export default router;
