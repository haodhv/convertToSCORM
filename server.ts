import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { GoogleGenAI } from "@google/genai";
import { AlignmentType, BorderStyle, Document, HeadingLevel, Packer, Paragraph, TextRun } from "docx";
import express from "express";
import JSZip from "jszip";
import mammoth from "mammoth";
import { MsEdgeTTS, OUTPUT_FORMAT } from "msedge-tts";
import multer from "multer";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
app.use(express.json({ limit: "250mb" }));

const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 200 * 1024 * 1024 },
});

// ---------------- Reference Retrieval (Vietnamese bigrams) ----------------

const VI_STOPWORDS = new Set([
  "và", "của", "là", "các", "những", "trong", "cho", "với", "được", "một",
  "này", "khi", "để", "từ", "trên", "về", "có", "không", "như", "theo",
  "tại", "bằng", "hoặc", "nếu", "thì", "mà", "đã", "đang", "sẽ", "cũng",
  "rất", "nhiều", "hơn", "nhất", "giữa", "sau", "trước", "vào", "ra", "lại",
  "qua", "bài", "chương", "phần", "mục", "slide", "trang", "hình", "bảng",
]);

interface RefChunk {
  text: string;
  words: Set<string>;
  bigrams: Set<string>;
}

function tokenizeAndBigrams(text: string): { tokens: string[]; bigrams: Set<string> } {
  const matches = text.toLowerCase().match(/[\p{L}\p{N}_]{2,}/gu) || [];
  const tokens = matches.filter((w) => !VI_STOPWORDS.has(w));
  const bigrams = new Set<string>();
  for (let i = 0; i < tokens.length - 1; i++) {
    bigrams.add(`${tokens[i]} ${tokens[i + 1]}`);
  }
  return { tokens, bigrams };
}

function buildRefChunks(refText: string, chunkSize = 650): RefChunk[] {
  const rawLines = refText
    .split(/\r?\n/)
    .map((ln) => ln.trim())
    .filter(Boolean);
  const chunks: RefChunk[] = [];
  let buf: string[] = [];
  let bufLen = 0;

  for (const ln of rawLines) {
    buf.push(ln);
    bufLen += ln.length + 1;
    if (bufLen >= chunkSize) {
      const txt = buf.join("\n");
      const { tokens, bigrams } = tokenizeAndBigrams(txt);
      chunks.push({ text: txt, words: new Set(tokens), bigrams });
      buf = [];
      bufLen = 0;
    }
  }
  if (buf.length > 0) {
    const txt = buf.join("\n");
    const { tokens, bigrams } = tokenizeAndBigrams(txt);
    chunks.push({ text: txt, words: new Set(tokens), bigrams });
  }
  return chunks;
}

function intersectionSize(a: Set<string>, b: Set<string>): number {
  let count = 0;
  const [small, large] = a.size <= b.size ? [a, b] : [b, a];
  for (const item of small) {
    if (large.has(item)) count++;
  }
  return count;
}

function searchRefForSlide(slideText: string, refChunks: RefChunk[], maxChars = 3800): string {
  if (!refChunks.length || !slideText.trim()) return "";
  const { tokens, bigrams: sBigrams } = tokenizeAndBigrams(slideText);
  if (!tokens.length) return "";
  const sWords = new Set(tokens);

  const rawScores = refChunks.map(
    (ch) => intersectionSize(sWords, ch.words) + 3.0 * intersectionSize(sBigrams, ch.bigrams)
  );

  const ranked: Array<[number, number]> = [];
  for (let idx = 0; idx < rawScores.length; idx++) {
    const prev = idx > 0 ? rawScores[idx - 1] : 0;
    const next = idx + 1 < rawScores.length ? rawScores[idx + 1] : 0;
    const totalSc = rawScores[idx] + prev * 0.35 + next * 0.35;
    if (totalSc > 0) {
      ranked.push([totalSc, idx]);
    }
  }
  if (!ranked.length) return "";

  ranked.sort((a, b) => (b[0] !== a[0] ? b[0] - a[0] : a[1] - b[1]));
  const selected: Array<[number, string]> = [];
  let totalLen = 0;
  for (const [, idx] of ranked) {
    const txt = refChunks[idx].text;
    if (totalLen + txt.length + 2 > maxChars) continue;
    selected.push([idx, txt]);
    totalLen += txt.length + 2;
    if (selected.length >= 5) break;
  }

  selected.sort((a, b) => a[0] - b[0]);
  return selected.map(([, txt]) => txt).join("\n\n");
}

function selectRelevantRefForBatch(
  refText: string,
  slidesPayload: Array<{ slide_content: string }>,
  refChunks?: RefChunk[],
  maxChars = 55000
): string {
  if (!refText.trim()) return "";
  if (refText.length <= maxChars) return refText;

  const chunks = refChunks ?? buildRefChunks(refText);
  const batchTokens: string[] = [];
  for (const item of slidesPayload) {
    const { tokens } = tokenizeAndBigrams(item.slide_content);
    batchTokens.push(...tokens);
  }
  const batchWords = new Set(batchTokens);
  const batchBigrams = new Set<string>();
  for (let i = 0; i < batchTokens.length - 1; i++) {
    batchBigrams.add(`${batchTokens[i]} ${batchTokens[i + 1]}`);
  }

  const scores = chunks.map(
    (ch) => intersectionSize(batchWords, ch.words) + 3.0 * intersectionSize(batchBigrams, ch.bigrams)
  );

  const ranked = chunks.map((ch, idx) => {
    const prev = idx > 0 ? scores[idx - 1] : 0;
    const next = idx + 1 < scores.length ? scores[idx + 1] : 0;
    return { score: scores[idx] + prev * 0.4 + next * 0.4, idx, text: ch.text };
  });

  ranked.sort((a, b) => (b.score !== a.score ? b.score - a.score : a.idx - b.idx));
  const selected: Array<[number, string]> = [];
  let totalLen = 0;
  for (const entry of ranked) {
    if (totalLen + entry.text.length + 2 > maxChars) continue;
    selected.push([entry.idx, entry.text]);
    totalLen += entry.text.length + 2;
  }

  selected.sort((a, b) => a[0] - b[0]);
  return selected.map(([, txt]) => txt).join("\n\n");
}

// ---------------- Gemini API (Server-side Interactions API) ----------------

const GEMINI_MODELS = [
  "gemini-helium",
  "gemini-4-hydrogen",
  "gemini-3.5-flash-lite",
];

const sharedAiCache = new Map<string, unknown>();
const aiClients = new Map<string, GoogleGenAI>();
const unavailableModels = new Set<string>();
let preferredModel = "";
let poolKeyOffset = 0;

function cacheSet(key: string, value: unknown, maxEntries = 100): void {
  if (sharedAiCache.size >= maxEntries && !sharedAiCache.has(key)) {
    const firstKey = sharedAiCache.keys().next().value;
    if (firstKey !== undefined) {
      sharedAiCache.delete(firstKey);
    }
  }
  sharedAiCache.set(key, value);
}

function sanitizeErrorMsg(err: unknown): string {
  return String(err).replace(/AIza[0-9A-Za-z\-_]{16,}/g, "AIza***");
}

function cleanJsonText(rawText: string): string {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)\s*```/);
  if (fenceMatch) return fenceMatch[1].trim();
  return cleaned;
}

function parseKeyItems(rawVal?: string): string[] {
  if (!rawVal) return [];
  return rawVal
    .trim()
    .split(/[\s,;]+/)
    .map((k) => k.trim())
    .filter(Boolean);
}

function getSystemApiKeys(): string[] {
  const all = [
    ...parseKeyItems(process.env.GEMINI_API_KEYS),
    ...parseKeyItems(process.env.GEMINI_API_KEY),
  ];
  const deduped: string[] = [];
  for (const k of all) {
    if (!deduped.includes(k)) deduped.push(k);
  }
  if (!deduped.length) return [];
  const offset = poolKeyOffset % deduped.length;
  poolKeyOffset = (offset + 1) % deduped.length;
  return [...deduped.slice(offset), ...deduped.slice(0, offset)];
}

function getGenAiClient(apiKey: string): GoogleGenAI {
  const existing = aiClients.get(apiKey);
  if (existing) return existing;
  const client = new GoogleGenAI({
    apiKey,
    httpOptions: { headers: { "User-Agent": "aistudio-build" } },
  });
  aiClients.set(apiKey, client);
  return client;
}

function makeContentHash(...parts: unknown[]): string {
  return crypto
    .createHash("sha256")
    .update(JSON.stringify(parts), "utf8")
    .digest("hex");
}

async function callGeminiWithFallback(
  prompt: string,
  schema: Record<string, unknown>
): Promise<{ text: string; model: string }> {
  const apiKeys = getSystemApiKeys();
  if (!apiKeys.length) {
    throw new Error(
      "Chưa có GEMINI_API_KEY được cấu hình trên máy chủ. Vui lòng thiết lập khóa trong Settings > Secrets."
    );
  }

  let modelsChain: string[] = [];
  if (preferredModel && !unavailableModels.has(preferredModel)) {
    modelsChain.push(preferredModel);
  }
  for (const candidate of GEMINI_MODELS) {
    if (!modelsChain.includes(candidate) && !unavailableModels.has(candidate)) {
      modelsChain.push(candidate);
    }
  }
  if (!modelsChain.length) {
    unavailableModels.clear();
    modelsChain = [...GEMINI_MODELS];
  }

  const invalidKeys = new Set<string>();
  let lastError: unknown = null;

  for (const modelName of modelsChain) {
    let modelNotFound = false;
    for (const apiKey of apiKeys) {
      if (invalidKeys.has(apiKey)) continue;
      const client = getGenAiClient(apiKey);
      try {
        const interaction = await client.interactions.create({
          model: modelName,
          input: prompt,
          store: false,
          response_format: {
            type: "text",
            mime_type: "application/json",
            schema,
          },
        });
        const outText = interaction.output_text;
        if (outText && outText.trim()) {
          preferredModel = modelName;
          return { text: cleanJsonText(outText), model: modelName };
        }
      } catch (e) {
        lastError = e;
        const errStr = String(e).toLowerCase();
        if (
          errStr.includes("api_key_invalid") ||
          errStr.includes("invalid api key") ||
          errStr.includes("permission_denied") ||
          errStr.includes("401") ||
          errStr.includes("403")
        ) {
          invalidKeys.add(apiKey);
          continue;
        }
        if (
          errStr.includes("404") ||
          errStr.includes("not_found") ||
          errStr.includes("not found") ||
          errStr.includes("is not supported")
        ) {
          unavailableModels.add(modelName);
          modelNotFound = true;
          break;
        }
      }
    }
    if (modelNotFound) continue;
  }

  throw new Error(`Không thể nhận phản hồi từ Gemini AI: ${sanitizeErrorMsg(lastError)}`);
}

// ---------------- TTS (Google TTS + Microsoft Edge TTS) ----------------

function normalizeTtsText(text: string): string {
  const lines = text
    .split(/\r?\n/)
    .map((ln) => ln.trim())
    .filter(Boolean);
  const normalizedLines: string[] = [];
  for (let ln of lines) {
    ln = ln.replace(/^[\-*•#]+\s*/, "");
    ln = ln.replace(/\*\*/g, "").replace(/__/g, "").replace(/`/g, "");
    ln = ln.replace(/\s+/g, " ").trim();
    if (!ln) continue;
    if (!".!?:;…".includes(ln[ln.length - 1])) {
      ln += ".";
    }
    normalizedLines.push(ln);
  }
  return normalizedLines.join(" ").trim();
}

function escapeXml(str: string): string {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function splitTextForGoogleTts(text: string, maxLen = 175): string[] {
  const chunks: string[] = [];
  let remaining = text.trim();
  while (remaining.length > maxLen) {
    let splitIdx = -1;
    for (const punct of [". ", "! ", "? ", "; ", ", ", " "]) {
      const idx = remaining.lastIndexOf(punct, maxLen);
      if (idx > splitIdx) {
        splitIdx = idx + (punct === " " ? 0 : 1);
      }
    }
    if (splitIdx <= 0) splitIdx = maxLen;
    const part = remaining.slice(0, splitIdx).trim();
    if (part) chunks.push(part);
    remaining = remaining.slice(splitIdx).trim();
  }
  if (remaining) chunks.push(remaining);
  return chunks;
}

async function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function synthesizeGoogleTts(text: string, slow: boolean, retries = 2): Promise<Buffer> {
  const chunks = splitTextForGoogleTts(text, 175);
  let lastErr: unknown = null;

  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const audioParts: Buffer[] = [];
      for (const chunk of chunks) {
        const params = new URLSearchParams({
          ie: "UTF-8",
          q: chunk,
          tl: "vi",
          client: "tw-ob",
          ttsspeed: slow ? "0.24" : "1",
        });
        const url = `https://translate.google.com/translate_tts?${params.toString()}`;
        const resp = await fetch(url, {
          headers: {
            "User-Agent":
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
          },
        });
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`);
        }
        const ab = await resp.arrayBuffer();
        const buf = Buffer.from(ab);
        if (buf.length === 0) {
          throw new Error("File âm thanh Google TTS tạo ra bị rỗng.");
        }
        audioParts.push(buf);
      }
      const combined = Buffer.concat(audioParts);
      if (combined.length > 0) return combined;
      lastErr = new Error("File âm thanh Google TTS tạo ra bị rỗng.");
    } catch (e) {
      lastErr = e;
    }
    if (attempt < retries) {
      await sleep(1500 * (attempt + 1));
    }
  }
  throw new Error(`Google TTS thất bại: ${String(lastErr)}`);
}

async function synthesizeEdgeTts(
  text: string,
  voice: string,
  rate: string,
  pitch: string
): Promise<Buffer> {
  const tts = new MsEdgeTTS({ connectionTimeoutMs: 12000, synthesisTimeoutMs: 45000 });
  try {
    await tts.setMetadata(voice, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);
    const { audioStream } = tts.toStream(escapeXml(text), { rate, pitch });
    const chunks: Buffer[] = [];
    await new Promise<void>((resolve, reject) => {
      audioStream.on("data", (chunk: Buffer) => {
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
      });
      audioStream.on("end", () => resolve());
      audioStream.on("error", (err: Error) => reject(err));
    });
    const out = Buffer.concat(chunks);
    if (out.length === 0) {
      throw new Error("Edge TTS trả về dữ liệu rỗng.");
    }
    return out;
  } finally {
    try {
      tts.close();
    } catch {
      // ignore close errors
    }
  }
}

const VOICE_PROFILES: Record<
  string,
  { isMale: boolean; edgeVoice: string; pitch: string; label: string }
> = {
  female_std: {
    isMale: false,
    edgeVoice: "vi-VN-HoaiMyNeural",
    pitch: "+0Hz",
    label: "Giọng Microsoft (Hoài My - Nữ)",
  },
  female_bright: {
    isMale: false,
    edgeVoice: "vi-VN-HoaiMyNeural",
    pitch: "+10Hz",
    label: "Giọng Microsoft (Hoài My - Nữ sáng)",
  },
  male_std: {
    isMale: true,
    edgeVoice: "vi-VN-NamMinhNeural",
    pitch: "+0Hz",
    label: "Giọng Microsoft (Nam Minh - Nam)",
  },
  male_deep: {
    isMale: true,
    edgeVoice: "vi-VN-NamMinhNeural",
    pitch: "-10Hz",
    label: "Giọng Microsoft (Nam Minh - Nam trầm)",
  },
};

async function generateAudioBuffer(
  text: string,
  voiceProfile = "female_std",
  rate = "+0%",
  engine = "gtts"
): Promise<{ buffer: Buffer; ext: string; label: string }> {
  const cleanText = normalizeTtsText(text);
  if (!cleanText) {
    return { buffer: Buffer.alloc(0), ext: "mp3", label: "" };
  }

  const profile = VOICE_PROFILES[voiceProfile] ?? VOICE_PROFILES.female_std;
  const slowFlag = rate === "-20%";

  if (engine === "gtts" && voiceProfile === "female_std") {
    const buf = await synthesizeGoogleTts(cleanText, slowFlag);
    return { buffer: buf, ext: "mp3", label: "Giọng Google (Nữ)" };
  }

  let lastErr: unknown = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const buf = await synthesizeEdgeTts(cleanText, profile.edgeVoice, rate, profile.pitch);
      if (buf.length > 0) {
        return { buffer: buf, ext: "mp3", label: profile.label };
      }
    } catch (e) {
      lastErr = e;
      if (attempt < 2) {
        await sleep(1000 * (attempt + 1));
      }
    }
  }

  if (engine === "edge_auto" && !profile.isMale) {
    try {
      const buf = await synthesizeGoogleTts(cleanText, slowFlag);
      return { buffer: buf, ext: "mp3", label: "Giọng Google (Nữ - dự phòng)" };
    } catch (gttsErr) {
      throw new Error(
        `Không thể tạo âm thanh (Giọng Microsoft: ${String(lastErr)}; ${String(gttsErr)})`
      );
    }
  }

  if (profile.isMale) {
    throw new Error(`Không thể tạo giọng Nam (${profile.label}): ${String(lastErr)}`);
  }
  throw new Error(`Không thể tạo âm thanh (${profile.label}): ${String(lastErr)}`);
}

// ---------------- SCORM 2004 Builders ----------------

function escapeHtml(str: string): string {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildImsManifest(title: string, assetFiles: string[]): string {
  const safeTitle = escapeHtml(title);
  const filesXml = assetFiles.map((f) => `      <file href="${f}"/>`).join("\n");

  return `<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="com.scorm2004.lesson" version="1.0"
          xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
          xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"
          xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
          xmlns:adlnav="http://www.adlnav.org/xsd/adlnav_v1p3"
          xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd
                              http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd
                              http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd
                              http://www.adlnav.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd
                              http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>2004 3rd Edition</schemaversion>
  </metadata>
  <organizations default="ORG-1">
    <organization identifier="ORG-1">
      <title>${safeTitle}</title>
      <item identifier="ITEM-1" identifierref="RES-1">
        <title>${safeTitle}</title>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES-1" type="webcontent" adlcp:scormType="sco" href="index.html">
      <file href="index.html"/>
${filesXml}
    </resource>
  </resources>
</manifest>
`;
}

interface ScormQuizInput {
  question: string;
  options: string[];
  answer: number;
  explanation?: string;
  enabled?: boolean;
  insertAfterSlide?: number | null;
}

interface QuizPlacementConfig {
  mode: "end" | "custom" | "every_n";
  maxCount?: number;
  everyN?: number;
}

interface ScormStep {
  type: "slide" | "quiz";
  // slide fields
  slideIndex?: number;
  image?: string;
  audio?: string | null;
  note?: string;
  // quiz fields
  quizIndex?: number;
  question?: string;
  options?: string[];
  answer?: number;
  explanation?: string;
  afterSlide?: number | null;
  groupPos?: number;
  groupTotal?: number;
}

function buildLessonSteps(
  slidesMeta: Array<{ image: string; audio: string | null; note: string }>,
  quizzes: ScormQuizInput[],
  quizConfig?: QuizPlacementConfig
): { steps: ScormStep[]; totalQuizzes: number } {
  const mode = quizConfig?.mode ?? "end";
  const everyN = Math.max(1, Math.trunc(Number(quizConfig?.everyN) || 3));
  const slideCount = slidesMeta.length;

  const afterSlideMap = new Map<number, ScormQuizInput[]>();
  const endQuizzes: ScormQuizInput[] = [];

  if (mode === "custom") {
    for (const q of quizzes) {
      const target =
        typeof q.insertAfterSlide === "number" &&
        Number.isFinite(q.insertAfterSlide) &&
        q.insertAfterSlide >= 1 &&
        q.insertAfterSlide <= slideCount
          ? Math.trunc(q.insertAfterSlide)
          : null;
      if (target !== null && target < slideCount) {
        const list = afterSlideMap.get(target) ?? [];
        list.push(q);
        afterSlideMap.set(target, list);
      } else {
        endQuizzes.push(q);
      }
    }
  } else if (mode === "every_n" && quizzes.length > 0 && slideCount > 0) {
    const checkpoints: number[] = [];
    for (let s = everyN; s <= slideCount; s += everyN) {
      checkpoints.push(s);
    }
    if (checkpoints.length === 0) {
      endQuizzes.push(...quizzes);
    } else {
      let qCursor = 0;
      const totalC = checkpoints.length;
      const base = Math.floor(quizzes.length / totalC);
      const rem = quizzes.length % totalC;
      for (let c = 0; c < totalC; c++) {
        const count = base + (c < rem ? 1 : 0);
        if (count <= 0) continue;
        const cp = checkpoints[c];
        const bucket = quizzes.slice(qCursor, qCursor + count);
        qCursor += count;
        if (cp < slideCount) {
          const list = afterSlideMap.get(cp) ?? [];
          list.push(...bucket);
          afterSlideMap.set(cp, list);
        } else {
          endQuizzes.push(...bucket);
        }
      }
    }
  } else {
    endQuizzes.push(...quizzes);
  }

  const steps: ScormStep[] = [];
  let quizCounter = 0;

  for (let i = 0; i < slideCount; i++) {
    const slideNum = i + 1;
    steps.push({
      type: "slide",
      slideIndex: i,
      image: slidesMeta[i].image,
      audio: slidesMeta[i].audio,
      note: slidesMeta[i].note,
    });
    const inserted = afterSlideMap.get(slideNum);
    if (inserted && inserted.length > 0) {
      inserted.forEach((q, gIdx) => {
        steps.push({
          type: "quiz",
          quizIndex: quizCounter++,
          question: q.question,
          options: q.options,
          answer: q.answer,
          explanation: q.explanation || "",
          afterSlide: slideNum,
          groupPos: gIdx + 1,
          groupTotal: inserted.length,
        });
      });
    }
  }

  if (endQuizzes.length > 0) {
    endQuizzes.forEach((q, gIdx) => {
      steps.push({
        type: "quiz",
        quizIndex: quizCounter++,
        question: q.question,
        options: q.options,
        answer: q.answer,
        explanation: q.explanation || "",
        afterSlide: null,
        groupPos: gIdx + 1,
        groupTotal: endQuizzes.length,
      });
    });
  }

  return { steps, totalQuizzes: quizCounter };
}

function buildPlayerHtml(
  title: string,
  steps: ScormStep[],
  totalQuizzes: number,
  passPercent: number,
  requireAudioFinish: boolean
): string {
  const stepsJson = JSON.stringify(steps).replace(/<\//g, "<\\/");
  const safeTitle = escapeHtml(title);
  const lockFlag = requireAudioFinish ? "true" : "false";

  return `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${safeTitle}</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
    body { background: #0f172a; color: #f8fafc; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }
    header { background: #1e293b; padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; }
    header h1 { font-size: 16px; font-weight: 600; }
    .progress-text { font-size: 14px; color: #94a3b8; }
    main { flex: 1; display: flex; align-items: center; justify-content: center; padding: 16px; overflow-y: auto; position: relative; }
    main img { max-width: 100%; max-height: 100%; object-fit: contain; border-radius: 8px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); background: #fff; }
    .caption-box { position: absolute; bottom: 20px; left: 50%; transform: translateX(-50%); background: rgba(15, 23, 42, 0.9); padding: 10px 18px; border-radius: 8px; max-width: 80%; font-size: 14px; line-height: 1.5; text-align: center; border: 1px solid #334155; display: none; }
    .quiz-container { background: #1e293b; padding: 26px; border-radius: 12px; max-width: 720px; width: 100%; border: 1px solid #334155; display: none; }
    .quiz-container h2 { margin-bottom: 6px; font-size: 19px; color: #38bdf8; }
    .quiz-sub { margin-bottom: 14px; font-size: 13px; color: #94a3b8; }
    .question-text { font-size: 17px; font-weight: 600; line-height: 1.5; margin-bottom: 16px; color: #f8fafc; }
    .quiz-options { display: flex; flex-direction: column; gap: 10px; }
    .quiz-opt-btn { width: 100%; text-align: left; padding: 12px 16px; background: #0f172a; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; cursor: pointer; font-size: 15px; line-height: 1.4; transition: border-color 0.15s, background 0.15s; }
    .quiz-opt-btn:hover:not(:disabled) { border-color: #38bdf8; background: #172554; }
    .quiz-opt-btn:disabled { cursor: default; opacity: 1; }
    .quiz-opt-btn.correct { background: #14532d; border-color: #22c55e; color: #dcfce7; }
    .quiz-opt-btn.wrong { background: #7f1d1d; border-color: #ef4444; color: #fee2e2; }
    .quiz-feedback { margin-top: 14px; padding: 12px 14px; border-radius: 8px; font-weight: 600; font-size: 14px; line-height: 1.5; display: none; }
    .quiz-feedback.ok { background: rgba(22, 163, 74, 0.2); border: 1px solid #22c55e; color: #86efac; }
    .quiz-feedback.err { background: rgba(220, 38, 38, 0.2); border: 1px solid #ef4444; color: #fca5a5; }
    .quiz-explanation { margin-top: 10px; padding: 10px 14px; border-radius: 8px; background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35); color: #e0f2fe; font-size: 14px; line-height: 1.5; display: none; }
    .quiz-result { margin-top: 16px; padding: 16px; border-radius: 8px; font-weight: 600; font-size: 15px; line-height: 1.5; display: none; }
    footer { background: #1e293b; padding: 10px 20px; display: flex; justify-content: space-between; align-items: center; gap: 12px; border-top: 1px solid #334155; flex-wrap: wrap; }
    .controls { display: flex; gap: 10px; align-items: center; }
    .footer-right { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
    .brand-note { font-size: 12px; color: #94a3b8; }
    button { background: #2563eb; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 500; }
    button:hover:not(:disabled) { background: #1d4ed8; }
    button:disabled { background: #475569; cursor: not-allowed; opacity: 0.7; }
    button.secondary { background: #334155; }
    audio { height: 36px; max-width: 260px; }
  </style>
</head>
<body>
  <header>
    <h1>${safeTitle}</h1>
    <div class="progress-text" id="pageIndicator">Trang 1 / 1</div>
  </header>

  <main>
    <img id="slideImg" src="" alt="Trang trình chiếu" />
    <div class="caption-box" id="captionBox"></div>

    <div class="quiz-container" id="quizContainer">
      <h2 id="quizHeader">📝 Câu hỏi trắc nghiệm</h2>
      <div class="quiz-sub" id="quizSub"></div>
      <div class="question-text" id="quizQuestionText"></div>
      <div class="quiz-options" id="quizOptions"></div>
      <div class="quiz-feedback" id="quizFeedback"></div>
      <div class="quiz-explanation" id="quizExplanation"></div>
      <div class="quiz-result" id="quizResult"></div>
    </div>
  </main>

  <footer>
    <div class="controls">
      <button id="prevBtn" onclick="changeStep(-1)">← Trang trước</button>
      <button id="nextBtn" onclick="changeStep(1)">Trang sau →</button>
      <button class="secondary" id="captionBtn" onclick="toggleCaption()">Phụ đề</button>
    </div>
    <div class="footer-right">
      <audio id="audioPlayer" controls></audio>
      <span class="brand-note">Bài giảng điện tử SCORM 2004</span>
    </div>
  </footer>

  <script>
    const steps = ${stepsJson};
    const totalQuizzes = ${totalQuizzes};
    const passPercent = ${passPercent};
    const requireAudioFinish = ${lockFlag};
    const hasQuiz = totalQuizzes > 0;
    const totalSteps = steps.length;

    let currentIndex = 0;
    let maxVisited = 0;
    let showCaption = false;
    let scormTerminated = false;
    let lessonCompleted = false;
    let autoAdvanceTimer = null;
    const quizAnswers = new Array(totalQuizzes).fill(null);
    const completedAudioSteps = new Set();

    let scormAPI = null;
    function findAPI(win) {
      let attempts = 0;
      while ((win.API_1484_11 == null) && (win.parent != null) && (win.parent != win)) {
        attempts++;
        if (attempts > 10) return null;
        win = win.parent;
      }
      return win.API_1484_11 || null;
    }

    function initSCORM() {
      scormAPI = findAPI(window) || (window.opener ? findAPI(window.opener) : null);
      if (scormAPI) {
        scormAPI.Initialize("");
        scormAPI.SetValue("cmi.completion_status", "incomplete");
        scormAPI.Commit("");
      }
    }

    function allQuizzesAnswered() {
      if (!hasQuiz) return true;
      for (let i = 0; i < totalQuizzes; i++) {
        if (quizAnswers[i] === null) return false;
      }
      return true;
    }

    function computeScore() {
      if (!hasQuiz) return { correct: 0, score10: 10, pass10: 0, percent: 100, scaled: "1", passed: true };
      let correct = 0;
      for (let i = 0; i < steps.length; i++) {
        const st = steps[i];
        if (st.type === "quiz" && quizAnswers[st.quizIndex] === st.answer) {
          correct++;
        }
      }
      const score10 = Number(((correct * 10) / totalQuizzes).toFixed(2));
      const pass10 = Number(((passPercent / 100) * 10).toFixed(2));
      const percent = Math.round((correct / totalQuizzes) * 100);
      const scaled = (correct / totalQuizzes).toFixed(4);
      const passed = percent >= passPercent;
      return { correct, score10, pass10, percent, scaled, passed };
    }

    function updateProgress() {
      if (!scormAPI) return;
      const progress = ((maxVisited + 1) / Math.max(1, totalSteps)).toFixed(2);
      scormAPI.SetValue("cmi.progress_measure", progress);
      scormAPI.SetValue("cmi.location", String(currentIndex));

      const lastStep = steps[totalSteps - 1];
      const lastReady =
        totalSteps > 0 &&
        maxVisited >= totalSteps - 1 &&
        allQuizzesAnswered() &&
        (lastStep.type !== "slide" || !requireAudioFinish || !lastStep.audio || completedAudioSteps.has(totalSteps - 1));

      if (lastReady && !lessonCompleted) {
        lessonCompleted = true;
        const score = computeScore();
        scormAPI.SetValue("cmi.score.min", "0");
        scormAPI.SetValue("cmi.score.max", "10");
        scormAPI.SetValue("cmi.score.raw", String(score.score10));
        scormAPI.SetValue("cmi.score.scaled", String(score.scaled));
        scormAPI.SetValue("cmi.completion_status", "completed");
        scormAPI.SetValue("cmi.success_status", score.passed ? "passed" : "failed");
        scormAPI.SetValue("cmi.exit", "normal");
      }
      scormAPI.Commit("");
    }

    function terminateSCORM() {
      if (scormAPI && !scormTerminated) {
        scormTerminated = true;
        scormAPI.Terminate("");
      }
    }

    function closeScormLesson() {
      terminateSCORM();
      try { window.open("", "_self"); } catch (e) {}
      try { window.close(); } catch (e) {}
      try { if (window.top && window.top !== window) window.top.close(); } catch (e) {}
      const resultDiv = document.getElementById("quizResult");
      if (resultDiv) {
        const note = document.createElement("div");
        note.style.marginTop = "8px";
        note.style.fontSize = "13px";
        note.style.fontWeight = "400";
        note.textContent = "✅ Đã lưu kết quả và kết thúc phiên SCORM. Nếu trình duyệt chặn tự đóng, bạn có thể đóng cửa sổ này.";
        resultDiv.appendChild(note);
      }
    }

    const slideImg = document.getElementById("slideImg");
    const audioPlayer = document.getElementById("audioPlayer");
    const pageIndicator = document.getElementById("pageIndicator");
    const prevBtn = document.getElementById("prevBtn");
    const nextBtn = document.getElementById("nextBtn");
    const captionBox = document.getElementById("captionBox");
    const captionBtn = document.getElementById("captionBtn");
    const quizContainer = document.getElementById("quizContainer");

    audioPlayer.addEventListener("ended", () => {
      completedAudioSteps.add(currentIndex);
      if (currentIndex < totalSteps - 1) {
        nextBtn.disabled = false;
        nextBtn.textContent = "Trang sau →";
      }
      updateProgress();
    });

    function escapeHtml(str) {
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    }

    function renderQuizStep(step) {
      const header = document.getElementById("quizHeader");
      const sub = document.getElementById("quizSub");
      const qText = document.getElementById("quizQuestionText");
      const optBox = document.getElementById("quizOptions");
      const fbBox = document.getElementById("quizFeedback");
      const expBox = document.getElementById("quizExplanation");
      const resultDiv = document.getElementById("quizResult");

      header.textContent = "📝 Câu hỏi " + (step.quizIndex + 1) + " / " + totalQuizzes;
      if (step.afterSlide) {
        sub.textContent = "Câu hỏi tương tác sau Slide " + step.afterSlide + (step.groupTotal > 1 ? " (" + step.groupPos + "/" + step.groupTotal + ")" : "") + " — Vui lòng trả lời để tiếp tục bài học.";
      } else {
        sub.textContent = "Kiểm tra cuối bài giảng — Vui lòng chọn 1 đáp án đúng.";
      }

      qText.textContent = step.question;
      fbBox.style.display = "none";
      fbBox.className = "quiz-feedback";
      expBox.style.display = "none";
      if (!lessonCompleted) resultDiv.style.display = "none";

      const chosen = quizAnswers[step.quizIndex];
      const answered = chosen !== null;

      optBox.innerHTML = step.options.map((opt, oIdx) => {
        let cls = "quiz-opt-btn";
        if (answered) {
          if (oIdx === step.answer) cls += " correct";
          else if (oIdx === chosen) cls += " wrong";
        }
        const disabledAttr = answered ? "disabled" : "";
        return '<button class="' + cls + '" ' + disabledAttr + ' onclick="selectQuizOption(' + step.quizIndex + ', ' + oIdx + ')"><strong>' + String.fromCharCode(65 + oIdx) + '.</strong> ' + escapeHtml(opt) + '</button>';
      }).join("");

      if (answered) {
        const isCorrect = chosen === step.answer;
        fbBox.style.display = "block";
        fbBox.className = "quiz-feedback " + (isCorrect ? "ok" : "err");
        fbBox.textContent = isCorrect
          ? "✅ Chính xác!"
          : "❌ Chưa chính xác! Đáp án đúng là: " + String.fromCharCode(65 + step.answer) + ". " + step.options[step.answer];
        if (step.explanation && step.explanation.trim()) {
          expBox.style.display = "block";
          expBox.textContent = "💡 Giải thích: " + step.explanation.trim();
        }
      }
    }

    function selectQuizOption(qIdx, oIdx) {
      if (quizAnswers[qIdx] !== null) return;
      quizAnswers[qIdx] = oIdx;
      const step = steps[currentIndex];
      renderQuizStep(step);

      const fbBox = document.getElementById("quizFeedback");
      const hasMoreSteps = currentIndex < totalSteps - 1;

      if (hasMoreSteps) {
        nextBtn.disabled = false;
        nextBtn.textContent = steps[currentIndex + 1].type === "quiz" ? "Câu tiếp theo →" : "Tiếp tục bài học →";
        if (!step.explanation || !step.explanation.trim()) {
          fbBox.textContent += " Bạn có thể bấm nút Tiếp tục hoặc đợi tự chuyển...";
          autoAdvanceTimer = setTimeout(() => {
            renderStep(currentIndex + 1);
          }, 1600);
        } else {
          fbBox.textContent += " Đọc giải thích rồi bấm nút tiếp tục.";
        }
        updateProgress();
      } else {
        fbBox.textContent += " Đang chấm điểm...";
        autoAdvanceTimer = setTimeout(() => {
          finishAndCloseLesson();
        }, step.explanation && step.explanation.trim() ? 2200 : 1200);
      }
    }

    function finishAndCloseLesson() {
      if (lessonCompleted) return;
      const score = computeScore();
      lessonCompleted = true;

      const resultDiv = document.getElementById("quizResult");
      resultDiv.style.display = "block";
      resultDiv.style.background = score.passed ? "#14532d" : "#7f1d1d";
      resultDiv.textContent = "Kết quả: Đúng " + score.correct + "/" + totalQuizzes + " câu — Điểm: " + score.score10 + "/10 (" + score.percent + "%) - " + (score.passed ? "ĐẠT" : "CHƯA ĐẠT (Yêu cầu " + score.pass10 + "/10)") + ". Bài SCORM sẽ tự động đóng sau 3 giây...";

      if (scormAPI) {
        scormAPI.SetValue("cmi.score.min", "0");
        scormAPI.SetValue("cmi.score.max", "10");
        scormAPI.SetValue("cmi.score.raw", String(score.score10));
        scormAPI.SetValue("cmi.score.scaled", String(score.scaled));
        scormAPI.SetValue("cmi.completion_status", "completed");
        scormAPI.SetValue("cmi.success_status", score.passed ? "passed" : "failed");
        scormAPI.SetValue("cmi.exit", "normal");
        scormAPI.Commit("");
      }

      prevBtn.disabled = true;
      nextBtn.disabled = true;
      setTimeout(closeScormLesson, 3000);
    }

    function renderStep(index) {
      if (autoAdvanceTimer) {
        clearTimeout(autoAdvanceTimer);
        autoAdvanceTimer = null;
      }
      currentIndex = index;
      if (currentIndex > maxVisited) maxVisited = currentIndex;

      const step = steps[currentIndex];
      if (!step) return;

      prevBtn.disabled = currentIndex === 0 || (lessonCompleted && currentIndex === totalSteps - 1 && step.type === "quiz");
      nextBtn.textContent = "Trang sau →";

      if (step.type === "quiz") {
        slideImg.style.display = "none";
        captionBox.style.display = "none";
        captionBtn.style.display = "none";
        audioPlayer.pause();
        audioPlayer.style.display = "none";
        quizContainer.style.display = "block";
        renderQuizStep(step);
        const answered = quizAnswers[step.quizIndex] !== null;
        if (!answered) {
          nextBtn.disabled = true;
          nextBtn.textContent = "⏳ Trả lời để tiếp tục";
        } else if (currentIndex < totalSteps - 1) {
          nextBtn.disabled = false;
          nextBtn.textContent = steps[currentIndex + 1].type === "quiz" ? "Câu tiếp theo →" : "Tiếp tục bài học →";
        } else {
          nextBtn.disabled = true;
        }
        pageIndicator.textContent = "Câu hỏi " + (step.quizIndex + 1) + " / " + totalQuizzes + " (Bước " + (currentIndex + 1) + " / " + totalSteps + ")";
      } else {
        quizContainer.style.display = "none";
        slideImg.style.display = "block";
        captionBtn.style.display = "inline-block";

        slideImg.src = step.image;
        pageIndicator.textContent = "Slide " + (step.slideIndex + 1) + " (Bước " + (currentIndex + 1) + " / " + totalSteps + ")";
        captionBox.textContent = step.note || "";
        captionBox.style.display = (showCaption && step.note) ? "block" : "none";

        if (step.audio) {
          audioPlayer.style.display = "block";
          audioPlayer.src = step.audio;
          audioPlayer.play().catch(() => {});
          if (requireAudioFinish && !completedAudioSteps.has(currentIndex)) {
            nextBtn.disabled = true;
            nextBtn.textContent = "⏳ Nghe hết để tiếp tục";
          } else {
            nextBtn.disabled = currentIndex === totalSteps - 1;
          }
        } else {
          audioPlayer.pause();
          audioPlayer.removeAttribute("src");
          audioPlayer.style.display = "none";
          nextBtn.disabled = currentIndex === totalSteps - 1;
        }
      }
      updateProgress();
    }

    function changeStep(delta) {
      const next = currentIndex + delta;
      if (next >= 0 && next < totalSteps) {
        if (delta > 0 && steps[currentIndex].type === "quiz" && quizAnswers[steps[currentIndex].quizIndex] === null) {
          return;
        }
        renderStep(next);
      }
    }

    function toggleCaption() {
      showCaption = !showCaption;
      const step = steps[currentIndex];
      captionBox.style.display = (showCaption && step && step.type === "slide" && step.note) ? "block" : "none";
    }

    window.addEventListener("load", () => {
      initSCORM();
      if (totalSteps > 0) renderStep(0);
    });
    window.addEventListener("beforeunload", terminateSCORM);
  </script>
</body>
</html>
`;
}

// ---------------- DOCX Text Extraction Helper ----------------

async function extractDocxText(buffer: Buffer): Promise<string> {
  const result = await mammoth.extractRawText({ buffer });
  return (result.value || "").trim();
}

// ---------------- API Routes ----------------

app.get("/api/config", (_req, res) => {
  res.json({
    hasServerApiKey: getSystemApiKeys().length > 0,
  });
});

app.post("/api/extract-docx", upload.single("file"), async (req, res) => {
  try {
    if (!req.file) {
      res.status(400).json({ error: "Không tìm thấy tệp DOCX tải lên." });
      return;
    }
    const text = await extractDocxText(req.file.buffer);
    res.json({ text, chars: text.length });
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
});

app.post("/api/parse-script", upload.single("file"), async (req, res) => {
  try {
    if (!req.file) {
      res.status(400).json({ error: "Không tìm thấy tệp kịch bản tải lên." });
      return;
    }
    const numPages = Math.max(0, Number(req.body.numPages) || 0);
    const notes: string[] = new Array(numPages).fill("");
    const nameLower = (req.file.originalname || "").toLowerCase();

    let rawText = "";
    if (nameLower.endsWith(".txt")) {
      rawText = req.file.buffer.toString("utf8");
    } else if (nameLower.endsWith(".docx")) {
      rawText = await extractDocxText(req.file.buffer);
    } else {
      res.json({ notes, matchedCount: 0 });
      return;
    }

    const pattern = /(?:^|\n)\s*(?:Slide|Trang)\s*(\d+)\s*[:\-.]\s*/gi;
    const matches = Array.from(rawText.matchAll(pattern));
    let matchedCount = 0;

    for (let i = 0; i < matches.length; i++) {
      const m = matches[i];
      const slideNum = parseInt(m[1], 10) - 1;
      const startPos = (m.index ?? 0) + m[0].length;
      const endPos = i + 1 < matches.length ? (matches[i + 1].index ?? rawText.length) : rawText.length;
      const content = rawText.slice(startPos, endPos).trim();
      if (slideNum >= 0 && slideNum < numPages) {
        notes[slideNum] = content;
        if (content) matchedCount++;
      }
    }

    res.json({ notes, matchedCount });
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
});

app.post("/api/export-docx", async (req, res) => {
  try {
    const title = String(req.body?.title || "Bài giảng điện tử SCORM 2004");
    const notes: string[] = Array.isArray(req.body?.notes) ? req.body.notes : [];

    const children: Paragraph[] = [
      new Paragraph({
        text: `KỊCH BẢN THUYẾT MINH: ${title}`,
        heading: HeadingLevel.HEADING_1,
      }),
      ...notes.map(
        (note, idx) =>
          new Paragraph({
            children: [
              new TextRun({ text: `Slide ${idx + 1}: `, bold: true }),
              new TextRun({
                text: String(note || "").trim() || "(Không có lời thoại)",
              }),
            ],
          })
      ),
    ];

    const doc = new Document({
      sections: [{ children }],
    });
    const buf = await Packer.toBuffer(doc);
    res.setHeader(
      "Content-Type",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    );
    res.setHeader(
      "Content-Disposition",
      'attachment; filename="Kich_ban_thuyet_minh.docx"'
    );
    res.send(buf);
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
});

app.post("/api/export-quizzes-docx", async (req, res) => {
  try {
    const title = String(req.body?.title || "Bài giảng điện tử SCORM 2004");
    const passPercent = Number(req.body?.passPercent) || 80;
    const quizzes: ScormQuizInput[] = Array.isArray(req.body?.quizzes)
      ? req.body.quizzes
      : [];

    if (quizzes.length === 0) {
      res.status(400).json({ error: "Chưa có câu hỏi trắc nghiệm nào để xuất." });
      return;
    }

    const letters = ["A", "B", "C", "D"];
    const children: Paragraph[] = [
      new Paragraph({
        text: "BỘ CÂU HỎI TRẮC NGHIỆM",
        heading: HeadingLevel.TITLE,
        alignment: AlignmentType.CENTER,
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { after: 120 },
        children: [
          new TextRun({
            text: `Bài giảng: ${title}`,
            bold: true,
            size: 26,
            color: "1D4ED8",
          }),
        ],
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { after: 280 },
        children: [
          new TextRun({
            text: `Tổng số câu hỏi: ${quizzes.length}  •  Điểm đạt: ${passPercent}%`,
            italics: true,
            color: "475569",
          }),
        ],
      }),
    ];

    quizzes.forEach((q, idx) => {
      const ansIdx = Math.min(3, Math.max(0, Math.trunc(Number(q.answer) || 0)));
      const opts = Array.isArray(q.options) ? q.options.slice(0, 4) : ["", "", "", ""];

      children.push(
        new Paragraph({
          spacing: { before: 180, after: 80 },
          children: [
            new TextRun({
              text: `Câu ${idx + 1}: `,
              bold: true,
              color: "0F172A",
              size: 23,
            }),
            new TextRun({
              text: String(q.question || "").trim() || "(Chưa nhập nội dung câu hỏi)",
              bold: true,
              size: 23,
            }),
          ],
        })
      );

      opts.forEach((opt, oIdx) => {
        const isCorrect = oIdx === ansIdx;
        children.push(
          new Paragraph({
            indent: { left: 360 },
            spacing: { after: 45 },
            children: [
              new TextRun({
                text: `${letters[oIdx]}. `,
                bold: true,
                color: isCorrect ? "15803D" : "334155",
              }),
              new TextRun({
                text: String(opt ?? ""),
                bold: isCorrect,
                color: isCorrect ? "15803D" : "1E293B",
              }),
              ...(isCorrect
                ? [
                    new TextRun({
                      text: "  ✓ (Đáp án đúng)",
                      bold: true,
                      color: "15803D",
                    }),
                  ]
                : []),
            ],
          })
        );
      });

      const explanation = String(q.explanation || "").trim();
      if (explanation) {
        children.push(
          new Paragraph({
            indent: { left: 360 },
            spacing: { before: 40, after: 80 },
            children: [
              new TextRun({
                text: "Giải thích: ",
                bold: true,
                italics: true,
                color: "0369A1",
              }),
              new TextRun({
                text: explanation,
                italics: true,
                color: "334155",
              }),
            ],
          })
        );
      }
    });

    // Summary answer key section
    children.push(
      new Paragraph({
        spacing: { before: 320, after: 120 },
        border: {
          top: { style: BorderStyle.SINGLE, size: 6, color: "CBD5E1", space: 8 },
        },
        children: [
          new TextRun({
            text: "BẢNG ĐÁP ÁN NHANH",
            bold: true,
            size: 24,
            color: "1D4ED8",
          }),
        ],
      })
    );

    const summaryChunks: string[] = [];
    quizzes.forEach((q, idx) => {
      const ansIdx = Math.min(3, Math.max(0, Math.trunc(Number(q.answer) || 0)));
      summaryChunks.push(`Câu ${idx + 1}: ${letters[ansIdx]}`);
    });
    for (let i = 0; i < summaryChunks.length; i += 5) {
      children.push(
        new Paragraph({
          spacing: { after: 60 },
          children: [
            new TextRun({
              text: summaryChunks.slice(i, i + 5).join("   |   "),
              bold: true,
              color: "0F172A",
            }),
          ],
        })
      );
    }

    const doc = new Document({
      sections: [{ children }],
    });
    const buf = await Packer.toBuffer(doc);
    res.setHeader(
      "Content-Type",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    );
    res.setHeader(
      "Content-Disposition",
      'attachment; filename="Cau_hoi_trac_nghiem.docx"'
    );
    res.send(buf);
  } catch (e) {
    res.status(500).json({ error: e instanceof Error ? e.message : String(e) });
  }
});

app.post("/api/narrations", async (req, res) => {
  const slideTexts: string[] = Array.isArray(req.body?.slideTexts)
    ? req.body.slideTexts.map((x: unknown) => String(x ?? ""))
    : [];
  const refText = String(req.body?.refText ?? "").slice(0, 200000);
  const styleInstruction = String(req.body?.styleInstruction ?? "");
  const addIntroOutro = req.body?.addIntroOutro !== false;

  res.setHeader("Content-Type", "application/x-ndjson; charset=utf-8");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");

  const emit = (payload: Record<string, unknown>) => {
    res.write(JSON.stringify(payload) + "\n");
  };

  try {
    if (!slideTexts.length) {
      emit({ type: "done", results: [], usedModels: [] });
      res.end();
      return;
    }

    const cacheKey =
      "narr_" + makeContentHash(slideTexts, refText, styleInstruction, addIntroOutro);
    const cached = sharedAiCache.get(cacheKey) as
      | { results: string[]; usedModels: string[] }
      | undefined;
    if (cached) {
      emit({
        type: "progress",
        progress: 1,
        message: "✅ Hoàn tất tạo lời thuyết minh AI!",
      });
      emit({
        type: "done",
        results: [...cached.results],
        usedModels: [...cached.usedModels],
      });
      res.end();
      return;
    }

    const totalSlides = slideTexts.length;
    const results: string[] = new Array(totalSlides).fill("");
    const usedModels = new Set<string>();
    const batchSize = 15;
    const refChunks = refText.trim() ? buildRefChunks(refText) : [];

    const narrationSchema = {
      type: "array",
      items: {
        type: "object",
        properties: {
          slide_number: { type: "integer" },
          narration: { type: "string" },
        },
        required: ["slide_number", "narration"],
      },
    };

    for (let startIdx = 0; startIdx < totalSlides; startIdx += batchSize) {
      const endIdx = Math.min(startIdx + batchSize, totalSlides);
      emit({
        type: "progress",
        progress: startIdx / totalSlides,
        message: `🤖 AI đang đối chiếu tài liệu & soạn lời giảng trang ${startIdx + 1} đến ${endIdx}/${totalSlides}...`,
      });

      const slidesPayload: Array<{
        slide_number: number;
        slide_content: string;
        matched_reference?: string;
      }> = [];

      for (let idx = startIdx; idx < endIdx; idx++) {
        const rawS = slideTexts[idx].trim();
        const matchedRef = refChunks.length ? searchRefForSlide(rawS, refChunks) : "";
        const entry: {
          slide_number: number;
          slide_content: string;
          matched_reference?: string;
        } = {
          slide_number: idx + 1,
          slide_content: rawS || "(Slide chỉ có hình ảnh/sơ đồ hoặc tiêu đề ngắn)",
        };
        if (matchedRef) entry.matched_reference = matchedRef;
        slidesPayload.push(entry);
      }

      const hasPerSlideRef = slidesPayload.some((item) => Boolean(item.matched_reference));
      const refBudget = hasPerSlideRef ? 12000 : 22000;
      const relevantRef = selectRelevantRefForBatch(refText, slidesPayload, refChunks, refBudget);

      const refBlock = relevantRef.trim()
        ? `NGUỒN TÀI LIỆU LIÊN QUAN CHÍNH THỨC (CƠ SỞ KHOA HỌC BẮT BUỘC):
${relevantRef}

NHIỆM VỤ ĐỐI CHIẾU TỪNG SLIDE VỚI TÀI LIỆU LIÊN QUAN:
- Mỗi phần tử trong danh sách slide có "slide_content" (ý chính trên bài giảng) và có thể kèm "matched_reference" (các đoạn trích khớp trực tiếp từ tài liệu liên quan cho riêng slide đó).
- Hãy dựa vào từng ý chính trên "slide_content", tra cứu kỹ trong "matched_reference" và NGUỒN TÀI LIỆU LIÊN QUAN để biên soạn bản thuyết minh đầy đủ kiến thức, chính xác về mặt khoa học.
- Bắt buộc làm rõ: khái niệm/định nghĩa chuẩn, bản chất khoa học, cơ chế/nguyên lý hoạt động, điều kiện áp dụng, quy trình các bước, số liệu và ví dụ thực tế có trong tài liệu (nếu có).
- Tuyệt đối KHÔNG chỉ đọc lại vài gạch đầu dòng trên slide và KHÔNG suy diễn sai lệch kiến thức so với tài liệu đã cung cấp.`
        : "Không có tài liệu liên quan đính kèm. Hãy xem nội dung từng slide là khung dàn ý chính, từ đó giảng giải đầy đủ, chuẩn xác về mặt khoa học và dễ hiểu.";

      let introOutroRule = "";
      if (addIntroOutro) {
        if (startIdx === 0) {
          introOutroRule +=
            "- Riêng Slide 1: mở đầu bằng lời chào thân thiện tới người học và giới thiệu tên bài học.\n";
        }
        if (endIdx === totalSlides) {
          introOutroRule += `- Riêng Slide ${totalSlides}: tóm tắt thông điệp cốt lõi toàn bài và gửi lời cảm ơn người học đã theo dõi.\n`;
        }
      }

      const prompt = `Bạn là giảng viên chuyên ngành đang biên soạn bản thuyết minh khoa học, đầy đủ kiến thức (kịch bản đọc audio) cho bài giảng điện tử E-Learning gồm ${totalSlides} slide.

${refBlock}

YÊU CẦU PHONG CÁCH GIẢNG:
${styleInstruction}

QUY TẮC BẮT BUỘC:
1. Viết bằng tiếng Việt chuẩn mực, văn nói sư phạm mạch lạc, giữ đúng thuật ngữ khoa học (nếu có công thức/ký hiệu thì diễn đạt thành lời tự nhiên để phần mềm đọc âm thanh dễ nghe).
2. Không dùng ký tự đặc biệt (*, #, -, •) hay định dạng markdown. Viết thành câu văn hoàn chỉnh có dấu chấm, dấu phẩy ngắt nghỉ rõ ràng.
${introOutroRule}3. Trả về KẾT QUẢ DUY NHẤT là một mảng JSON hợp lệ gồm các object có 2 trường: "slide_number" (số nguyên) và "narration" (chuỗi lời thuyết minh).

DANH SÁCH CÁC SLIDE CẦN BIÊN SOẠN:
${JSON.stringify(slidesPayload)}
`;

      const { text: rawJson, model } = await callGeminiWithFallback(prompt, narrationSchema);
      usedModels.add(model);

      let parsed: unknown = JSON.parse(rawJson);
      if (parsed && !Array.isArray(parsed) && typeof parsed === "object") {
        const obj = parsed as Record<string, unknown>;
        const listVal = Object.values(obj).find((v) => Array.isArray(v));
        parsed = listVal ?? Object.entries(obj).map(([k, v]) => ({ slide_number: k, narration: v }));
      }

      if (Array.isArray(parsed)) {
        parsed.forEach((item, seqIdx) => {
          if (!item || typeof item !== "object") return;
          const rec = item as Record<string, unknown>;
          const rawNum = String(rec.slide_number ?? rec.slide ?? startIdx + seqIdx + 1);
          const mNum = rawNum.match(/\d+/);
          const sNum = mNum ? parseInt(mNum[0], 10) - 1 : startIdx + seqIdx;
          const narr = String(rec.narration ?? rec.text ?? rec.content ?? "").trim();
          if (sNum >= 0 && sNum < totalSlides && narr) {
            results[sNum] = narr;
          }
        });
      }
    }

    if (results.some((r) => r.trim())) {
      cacheSet(cacheKey, {
        results: [...results],
        usedModels: Array.from(usedModels),
      });
    }

    emit({
      type: "progress",
      progress: 1,
      message: "✅ Hoàn tất tạo lời thuyết minh AI!",
    });
    emit({
      type: "done",
      results,
      usedModels: Array.from(usedModels),
    });
  } catch (e) {
    emit({
      type: "error",
      error: e instanceof Error ? e.message : String(e),
    });
  } finally {
    res.end();
  }
});

app.post("/api/quizzes", async (req, res) => {
  try {
    const slideTexts: string[] = Array.isArray(req.body?.slideTexts)
      ? req.body.slideTexts.map((x: unknown) => String(x ?? ""))
      : [];
    const refText = String(req.body?.refText ?? "").slice(0, 25000);
    const numQuestions = Math.min(20, Math.max(1, Number(req.body?.numQuestions) || 5));

    const cacheKey = "quiz_" + makeContentHash(slideTexts, refText, numQuestions);
    const cached = sharedAiCache.get(cacheKey) as
      | { quizzes: Array<{ question: string; options: string[]; answer: number }>; model: string }
      | undefined;
    if (cached) {
      res.json({
        quizzes: cached.quizzes.map((q) => ({ ...q, options: [...q.options] })),
        model: `${cached.model} (cache)`,
      });
      return;
    }

    const combinedSlides = slideTexts
      .map((t, i) => (t.trim() ? `Slide ${i + 1}: ${t.trim()}` : ""))
      .filter(Boolean)
      .join("\n")
      .slice(0, 20000);

    const prompt = `Dựa trên nội dung bài giảng và tài liệu tham khảo dưới đây, hãy tạo đúng ${numQuestions} câu hỏi trắc nghiệm khách quan (4 lựa chọn A, B, C, D, chỉ có 1 đáp án đúng) để kiểm tra mức độ hiểu bài của người học. Ưu tiên khai thác các kiến thức trọng tâm từ cả bài giảng và tài liệu tham khảo.

NỘI DUNG BÀI GIẢNG:
${combinedSlides}

TÀI LIỆU THAM KHẢO:
${refText}

YÊU CẦU ĐỊNH DẠNG JSON BẮT BUỘC:
Trả về một mảng JSON gồm ${numQuestions} phần tử, mỗi phần tử có cấu trúc chính xác:
{
  "question": "Nội dung câu hỏi?",
  "options": ["Phương án A", "Phương án B", "Phương án C", "Phương án D"],
  "answer": 0,
  "explanation": "Giải thích ngắn gọn lý do đáp án đúng (1-2 câu)."
}
(Trong đó "answer" là chỉ số của đáp án đúng: 0 là A, 1 là B, 2 là C, 3 là D).
`;

    const quizSchema = {
      type: "array",
      items: {
        type: "object",
        properties: {
          question: { type: "string" },
          options: {
            type: "array",
            items: { type: "string" },
          },
          answer: { type: "integer" },
          explanation: { type: "string" },
        },
        required: ["question", "options", "answer"],
      },
    };

    const { text: rawJson, model } = await callGeminiWithFallback(prompt, quizSchema);
    let data: unknown = JSON.parse(rawJson);
    if (data && !Array.isArray(data) && typeof data === "object") {
      const listVal = Object.values(data as Record<string, unknown>).find((v) =>
        Array.isArray(v)
      );
      data = listVal ?? [];
    }

    const letterMap: Record<string, number> = { A: 0, B: 1, C: 2, D: 3 };
    const cleanQuizzes: Array<{
      question: string;
      options: string[];
      answer: number;
      explanation: string;
    }> = [];
    if (Array.isArray(data)) {
      for (const q of data) {
        if (!q || typeof q !== "object") continue;
        const rec = q as Record<string, unknown>;
        const opts = Array.isArray(rec.options) ? rec.options : [];
        if (opts.length >= 4) {
          const rawAns = rec.answer ?? 0;
          let ansIdx = 0;
          if (typeof rawAns === "string") {
            const ch = rawAns.trim().toUpperCase().slice(0, 1);
            if (ch in letterMap) {
              ansIdx = letterMap[ch];
            } else {
              const parsed = parseInt(rawAns, 10);
              ansIdx = Number.isFinite(parsed) ? ((parsed % 4) + 4) % 4 : 0;
            }
          } else if (typeof rawAns === "number" && Number.isFinite(rawAns)) {
            ansIdx = ((Math.trunc(rawAns) % 4) + 4) % 4;
          }
          cleanQuizzes.push({
            question: String(rec.question ?? "").trim(),
            options: opts.slice(0, 4).map((o) => String(o).trim()),
            answer: ansIdx,
            explanation: String(rec.explanation ?? "").trim(),
          });
        }
      }
    }

    if (cleanQuizzes.length > 0) {
      cacheSet(cacheKey, {
        quizzes: cleanQuizzes.map((q) => ({ ...q, options: [...q.options] })),
        model,
      });
    }

    res.json({ quizzes: cleanQuizzes, model });
  } catch (e) {
    res.status(500).json({ error: e instanceof Error ? e.message : String(e) });
  }
});

app.post("/api/tts", async (req, res) => {
  try {
    const text = String(req.body?.text ?? "");
    const voiceProfile = String(req.body?.voiceProfile ?? "female_std");
    const rate = String(req.body?.rate ?? "+0%");
    const engine = String(req.body?.engine ?? "gtts");

    const { buffer, ext, label } = await generateAudioBuffer(text, voiceProfile, rate, engine);
    res.json({
      audioBase64: buffer.toString("base64"),
      ext,
      engineLabel: label,
    });
  } catch (e) {
    res.status(500).json({ error: e instanceof Error ? e.message : String(e) });
  }
});

app.post("/api/export-scorm", async (req, res) => {
  try {
    const title = String(req.body?.title || "Bài giảng điện tử SCORM 2004");
    const slides: Array<{
      imageDataUrl: string;
      text?: string;
      note: string;
      audioBase64?: string;
      audioExt?: string;
      audioSource?: string;
    }> = Array.isArray(req.body?.slides) ? req.body.slides : [];
    const quizzes: Array<ScormQuizInput & { id?: string }> = Array.isArray(req.body?.quizzes)
      ? req.body.quizzes
      : [];
    const quizConfig: QuizPlacementConfig = {
      mode:
        req.body?.quizConfig?.mode === "custom" || req.body?.quizConfig?.mode === "every_n"
          ? req.body.quizConfig.mode
          : "end",
      maxCount:
        typeof req.body?.quizConfig?.maxCount === "number"
          ? Math.max(0, Math.trunc(req.body.quizConfig.maxCount))
          : quizzes.length,
      everyN: Math.max(1, Math.trunc(Number(req.body?.quizConfig?.everyN) || 3)),
    };
    const settings = req.body?.settings && typeof req.body.settings === "object" ? req.body.settings : {};
    const refText = typeof req.body?.refText === "string" ? req.body.refText : "";
    const refStats = Array.isArray(req.body?.refStats) ? req.body.refStats : [];

    const passPercent = Math.min(100, Math.max(50, Number(req.body?.passPercent) || 80));
    const requireAudioFinish = Boolean(req.body?.requireAudioFinish);
    const voiceProfile = String(req.body?.voiceProfile ?? "female_std");
    const rate = String(req.body?.rate ?? "+0%");
    const engine = String(req.body?.engine ?? "gtts");

    const enabledQuizzes = quizzes.filter(
      (q) => q.enabled !== false && String(q.question || "").trim().length > 0
    );
    const selectedQuizzes =
      typeof quizConfig.maxCount === "number"
        ? enabledQuizzes.slice(0, quizConfig.maxCount)
        : enabledQuizzes;

    const zip = new JSZip();
    const assetFiles: string[] = [];
    const slidesMeta: Array<{ image: string; audio: string | null; note: string }> = [];
    const projectSlides: Array<{
      index: number;
      imagePath: string;
      audioPath: string | null;
      audioExt: string | null;
      audioSource: string | null;
      text: string;
      note: string;
    }> = [];
    const exportAudioErrors: string[] = [];
    const exportFallbackWarnings: string[] = [];

    for (let idx = 0; idx < slides.length; idx++) {
      const s = slides[idx];
      const imgRel = `assets/slide_${idx + 1}.png`;
      const base64Img = (s.imageDataUrl || "").replace(/^data:image\/[^;]+;base64,/, "");
      zip.file(imgRel, Buffer.from(base64Img, "base64"));
      assetFiles.push(imgRel);

      const noteTxt = String(s.note || "").trim();
      let audioRel: string | null = null;
      let audioExt: string | null = null;
      let audioSource: string | null = null;

      if (s.audioBase64) {
        audioExt = s.audioExt || "mp3";
        audioSource = s.audioSource || "AI (TTS)";
        audioRel = `assets/audio_${idx + 1}.${audioExt}`;
        zip.file(audioRel, Buffer.from(s.audioBase64, "base64"));
        assetFiles.push(audioRel);
      } else if (noteTxt) {
        try {
          const { buffer, ext, label } = await generateAudioBuffer(
            noteTxt,
            voiceProfile,
            rate,
            engine
          );
          if (buffer.length > 0) {
            audioExt = ext;
            audioSource = `AI (${label})`;
            audioRel = `assets/audio_${idx + 1}.${ext}`;
            zip.file(audioRel, buffer);
            assetFiles.push(audioRel);
            if (voiceProfile.startsWith("male_") && label.includes("Google")) {
              exportFallbackWarnings.push(
                `Trang ${idx + 1}: Không tạo được giọng Nam nên đã chuyển sang ${label}.`
              );
            }
          }
        } catch (err) {
          exportAudioErrors.push(`Trang ${idx + 1}: ${String(err)}`);
        }
      }

      slidesMeta.push({ image: imgRel, audio: audioRel, note: noteTxt });
      projectSlides.push({
        index: idx,
        imagePath: imgRel,
        audioPath: audioRel,
        audioExt,
        audioSource,
        text: String(s.text || ""),
        note: noteTxt,
      });
    }

    const { steps, totalQuizzes } = buildLessonSteps(slidesMeta, selectedQuizzes, quizConfig);
    const htmlCode = buildPlayerHtml(
      title,
      steps,
      totalQuizzes,
      passPercent,
      requireAudioFinish
    );

    // Save project_data.json for lossless re-import & editing
    const projectData = {
      schemaVersion: 1,
      app: "PDF sang SCORM 2004 AI Bro",
      exportedAt: new Date().toISOString(),
      title,
      settings: {
        ...settings,
        ttsEngine: engine,
        voiceProfile,
        speechRate: rate,
        passPercent,
        requireAudioFinish,
      },
      refText,
      refStats,
      slides: projectSlides,
      quizzes: quizzes.map((q, idx) => ({
        id: q.id || `q_${idx + 1}`,
        question: String(q.question || ""),
        options: Array.isArray(q.options) ? q.options.slice(0, 4).map((o) => String(o ?? "")) : ["", "", "", ""],
        answer: Math.min(3, Math.max(0, Math.trunc(Number(q.answer) || 0))),
        explanation: String(q.explanation || ""),
        enabled: q.enabled !== false,
        insertAfterSlide:
          typeof q.insertAfterSlide === "number" && Number.isFinite(q.insertAfterSlide)
            ? Math.trunc(q.insertAfterSlide)
            : null,
      })),
      quizConfig,
    };

    const projectFileName = "project_data.json";
    assetFiles.push(projectFileName);
    const manifestCode = buildImsManifest(title, assetFiles);

    zip.file("imsmanifest.xml", manifestCode);
    zip.file("index.html", htmlCode);
    zip.file(projectFileName, JSON.stringify(projectData, null, 2));

    const zipBuffer = await zip.generateAsync({
      type: "nodebuffer",
      compression: "DEFLATE",
    });

    res.json({
      zipBase64: zipBuffer.toString("base64"),
      fileName: "SCORM_2004_Lesson.zip",
      audioErrors: exportAudioErrors,
      fallbackWarnings: exportFallbackWarnings,
      includedQuizCount: totalQuizzes,
    });
  } catch (e) {
    res.status(500).json({ error: e instanceof Error ? e.message : String(e) });
  }
});

app.post("/api/import-scorm", upload.single("file"), async (req, res) => {
  try {
    if (!req.file) {
      res.status(400).json({ error: "Vui lòng chọn một tệp SCORM (.zip) để nhập." });
      return;
    }

    let zip: JSZip;
    try {
      zip = await JSZip.loadAsync(req.file.buffer);
    } catch {
      res.status(400).json({
        error: "Tệp tải lên không phải định dạng .zip hợp lệ hoặc đã bị hỏng.",
      });
      return;
    }

    const projectEntry = zip.file("project_data.json");
    if (!projectEntry) {
      res.status(400).json({
        error:
          "Gói SCORM .zip này không chứa dữ liệu dự án tương thích (thiếu tệp project_data.json). Chỉ hỗ trợ mở lại các gói SCORM được xuất từ ứng dụng này.",
      });
      return;
    }

    let rawData: Record<string, unknown>;
    try {
      const jsonStr = await projectEntry.async("string");
      rawData = JSON.parse(jsonStr);
    } catch {
      res.status(400).json({
        error: "Tệp project_data.json bên trong gói SCORM bị lỗi định dạng JSON.",
      });
      return;
    }

    const rawSlides = Array.isArray(rawData.slides) ? rawData.slides : null;
    if (!rawSlides || rawSlides.length === 0) {
      res.status(400).json({
        error: "Dữ liệu dự án không có danh sách slide hợp lệ.",
      });
      return;
    }

    const restoredSlides: Array<{
      index: number;
      imageDataUrl: string;
      text: string;
      note: string;
      audio?: { base64: string; ext: string; source: string };
    }> = [];

    for (let i = 0; i < rawSlides.length; i++) {
      const s = rawSlides[i] as Record<string, unknown>;
      const imagePath = String(s.imagePath || `assets/slide_${i + 1}.png`);
      const imgFile = zip.file(imagePath);
      if (!imgFile) {
        res.status(400).json({
          error: `Thiếu tệp hình ảnh slide "${imagePath}" trong gói SCORM.`,
        });
        return;
      }
      const imgBase64 = await imgFile.async("base64");
      const imgExt = path.extname(imagePath).replace(".", "").toLowerCase() || "png";
      const imgMime = imgExt === "jpg" || imgExt === "jpeg" ? "image/jpeg" : `image/${imgExt}`;

      let audioObj: { base64: string; ext: string; source: string } | undefined;
      if (s.audioPath && typeof s.audioPath === "string") {
        const audioFile = zip.file(s.audioPath);
        if (audioFile) {
          const audioBase64 = await audioFile.async("base64");
          const audioExt =
            String(s.audioExt || path.extname(s.audioPath).replace(".", "") || "mp3").toLowerCase();
          audioObj = {
            base64: audioBase64,
            ext: audioExt,
            source: String(s.audioSource || "AI (Khôi phục từ SCORM)"),
          };
        }
      }

      restoredSlides.push({
        index: i,
        imageDataUrl: `data:${imgMime};base64,${imgBase64}`,
        text: String(s.text || ""),
        note: String(s.note || ""),
        audio: audioObj,
      });
    }

    const rawQuizzes = Array.isArray(rawData.quizzes) ? rawData.quizzes : [];
    const restoredQuizzes = rawQuizzes.map((q, idx) => {
      const rec = (q && typeof q === "object" ? q : {}) as Record<string, unknown>;
      const optsRaw = Array.isArray(rec.options) ? rec.options : [];
      const opts = [0, 1, 2, 3].map((k) => String(optsRaw[k] ?? ""));
      return {
        id: String(rec.id || `q_imp_${idx + 1}`),
        question: String(rec.question || ""),
        options: opts as [string, string, string, string],
        answer: Math.min(3, Math.max(0, Math.trunc(Number(rec.answer) || 0))),
        explanation: String(rec.explanation || ""),
        enabled: rec.enabled !== false,
        insertAfterSlide:
          typeof rec.insertAfterSlide === "number" && Number.isFinite(rec.insertAfterSlide)
            ? Math.trunc(rec.insertAfterSlide)
            : null,
      };
    });

    const rawCfg = (rawData.quizConfig && typeof rawData.quizConfig === "object"
      ? rawData.quizConfig
      : {}) as Record<string, unknown>;
    const mode =
      rawCfg.mode === "custom" || rawCfg.mode === "every_n" ? rawCfg.mode : "end";
    const quizConfig = {
      mode,
      maxCount:
        typeof rawCfg.maxCount === "number" && Number.isFinite(rawCfg.maxCount)
          ? Math.max(0, Math.trunc(rawCfg.maxCount))
          : restoredQuizzes.filter((q) => q.enabled).length,
      everyN:
        typeof rawCfg.everyN === "number" && Number.isFinite(rawCfg.everyN)
          ? Math.max(1, Math.trunc(rawCfg.everyN))
          : 3,
    };

    res.json({
      title: String(rawData.title || "Bài giảng điện tử SCORM 2004"),
      settings:
        rawData.settings && typeof rawData.settings === "object" ? rawData.settings : {},
      refText: typeof rawData.refText === "string" ? rawData.refText : "",
      refStats: Array.isArray(rawData.refStats) ? rawData.refStats : [],
      slides: restoredSlides,
      quizzes: restoredQuizzes,
      quizConfig,
    });
  } catch (e) {
    res.status(500).json({ error: `Lỗi khi nhập gói SCORM: ${e instanceof Error ? e.message : String(e)}` });
  }
});

// ---------------- Vite / Static Serving ----------------

async function startServer() {
  const port = Number(process.env.PORT) || 3000;
  const distPath = path.join(__dirname, "dist");
  const isProd = process.env.NODE_ENV === "production" && fs.existsSync(distPath);

  if (!isProd) {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    app.use(express.static(distPath));
    app.get(/^(?!\/api\/).*/, (_req, res) => {
      res.sendFile(path.join(distPath, "index.html"));
    });
  }

  app.listen(port, "0.0.0.0", () => {
    console.log(`Server listening on http://0.0.0.0:${port}`);
  });
}

startServer().catch((err) => {
  console.error("Failed to start server:", err);
  process.exit(1);
});
