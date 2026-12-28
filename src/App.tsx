import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronLeft, ChevronUp, Menu, UploadCloud, X } from "lucide-react";
import type {
  ImportedProjectPayload,
  QuizConfig,
  QuizItem,
  QuizPlacementMode,
  RefFileStat,
  SlideAudio,
  SlideData,
  SpeechRate,
  TtsEngine,
  VoiceProfile,
} from "./types.ts";
import { extractTextFromPdfFile, renderPdfToSlides } from "./utils/pdf.ts";

const NARRATION_STYLES = [
  "Sư phạm chuẩn mực, giải thích rõ ràng, khai thác sâu định nghĩa và ví dụ từ tài liệu tham khảo (khoảng 4-6 câu/slide)",
  "Ngắn gọn, súc tích, chắt lọc ý chính từ slide và tài liệu (khoảng 2-3 câu/slide)",
  "Giảng giải chuyên sâu, phân tích kỹ thuật ngữ và dẫn chứng từ tài liệu tham khảo (khoảng 6-8 câu/slide)",
];

const SPEECH_RATES: SpeechRate[] = ["-20%", "-10%", "+0%", "+10%", "+20%"];
const DPI_OPTIONS = [120, 150, 200];

function base64ToBlob(base64: string, mimeType: string): Blob {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mimeType });
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface DropzoneProps {
  label: string;
  accept: string;
  multiple?: boolean;
  onFilesSelected: (files: FileList) => void;
  disabled?: boolean;
  compact?: boolean;
}

function FileDropzone({
  label,
  accept,
  multiple = false,
  onFilesSelected,
  disabled = false,
  compact = false,
}: DropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    if (disabled) return;
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      onFilesSelected(e.dataTransfer.files);
    }
  };

  return (
    <div>
      <label className="mb-1.5 block text-sm font-medium text-slate-800">{label}</label>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`flex items-center justify-between gap-3 rounded-lg border border-dashed px-4 transition-colors ${
          compact ? "py-2.5" : "py-3.5"
        } ${
          dragging
            ? "border-blue-500 bg-blue-50"
            : "border-slate-300 bg-slate-50 hover:border-slate-400"
        } ${disabled ? "opacity-60" : ""}`}
      >
        <div className="flex min-w-0 items-center gap-3">
          <UploadCloud className="h-6 w-6 shrink-0 text-slate-400" />
          <div className="min-w-0">
            <div className="truncate text-[0.9rem] font-medium text-slate-700">
              Kéo và thả tệp vào đây
            </div>
            <div className="text-[0.78rem] text-slate-500">Giới hạn tối đa 200MB mỗi tệp</div>
          </div>
        </div>
        <button
          type="button"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
          className="shrink-0 rounded-lg border border-slate-300 bg-white px-4 py-1.5 text-sm font-medium text-slate-700 shadow-xs transition hover:border-slate-400 hover:bg-slate-50 disabled:cursor-not-allowed"
        >
          Chọn tệp
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          multiple={multiple}
          className="hidden"
          onChange={(e) => {
            if (e.target.files && e.target.files.length > 0) {
              onFilesSelected(e.target.files);
            }
            e.target.value = "";
          }}
        />
      </div>
    </div>
  );
}

export default function App() {
  // Sidebar UI & configuration
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [guideOpen, setGuideOpen] = useState(false);
  const [scriptExpanderOpen, setScriptExpanderOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<"slides" | "quizzes">("slides");

  const [lessonTitle, setLessonTitle] = useState("Bài giảng điện tử SCORM 2004");
  const [narrationStyle, setNarrationStyle] = useState(NARRATION_STYLES[0]);
  const [addIntroOutro, setAddIntroOutro] = useState(true);
  const [ttsEngine, setTtsEngine] = useState<TtsEngine>("gtts");
  const [voiceProfile, setVoiceProfile] = useState<VoiceProfile>("female_std");
  const [speechRate, setSpeechRate] = useState<SpeechRate>("+0%");
  const [imgDpi, setImgDpi] = useState<number>(150);
  const [passPercent, setPassPercent] = useState<number>(80);
  const [requireAudioFinish, setRequireAudioFinish] = useState<boolean>(false);

  // Input mode: create from PDF or import existing SCORM .zip
  const [inputMode, setInputMode] = useState<"pdf" | "import">("pdf");
  const [importedProjectName, setImportedProjectName] = useState<string>("");
  const [importLoading, setImportLoading] = useState(false);
  const [importError, setImportError] = useState("");
  const [importSuccess, setImportSuccess] = useState("");

  // Uploaded files
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfProgress, setPdfProgress] = useState<{ current: number; total: number } | null>(null);
  const [pdfError, setPdfError] = useState<string>("");

  const [refFiles, setRefFiles] = useState<File[]>([]);
  const [refLoading, setRefLoading] = useState(false);
  const [refCombined, setRefCombined] = useState<string>("");
  const [refStats, setRefStats] = useState<RefFileStat[]>([]);

  // Core workspace state
  const [slides, setSlides] = useState<SlideData[]>([]);
  const [quizzes, setQuizzes] = useState<QuizItem[]>([]);
  const [quizConfig, setQuizConfig] = useState<QuizConfig>({
    mode: "end",
    maxCount: 0,
    everyN: 3,
  });
  const [numAiQuestions, setNumAiQuestions] = useState<number>(5);
  const [quizExportLoading, setQuizExportLoading] = useState(false);

  // AI narration state
  const [aiNarrLoading, setAiNarrLoading] = useState(false);
  const [aiNarrProgress, setAiNarrProgress] = useState(0);
  const [aiNarrStatus, setAiNarrStatus] = useState("");
  const [aiNarrError, setAiNarrError] = useState("");
  const [aiNarrDoneMsg, setAiNarrDoneMsg] = useState("");

  // Script import state
  const [scriptFile, setScriptFile] = useState<File | null>(null);
  const [scriptMsg, setScriptMsg] = useState("");
  const [scriptError, setScriptError] = useState("");

  // Audio generation state
  const [slideAudioLoading, setSlideAudioLoading] = useState<Record<number, boolean>>({});
  const [slideAudioErrors, setSlideAudioErrors] = useState<Record<number, string>>({});
  const [batchAudioLoading, setBatchAudioLoading] = useState(false);
  const [batchAudioProgress, setBatchAudioProgress] = useState(0);
  const [batchAudioStatus, setBatchAudioStatus] = useState("");
  const [batchAudioErrors, setBatchAudioErrors] = useState<string[]>([]);
  const [batchAudioKind, setBatchAudioKind] = useState<"info" | "success" | "warning">("info");

  // AI quiz state
  const [quizLoading, setQuizLoading] = useState(false);
  const [quizSuccess, setQuizSuccess] = useState("");
  const [quizError, setQuizError] = useState("");

  // SCORM export state
  const [exportLoading, setExportLoading] = useState(false);
  const [exportProgress, setExportProgress] = useState(0);
  const [exportStatus, setExportStatus] = useState("");
  const [exportKind, setExportKind] = useState<"info" | "success" | "warning" | "error">("info");
  const [exportDetailErrors, setExportDetailErrors] = useState<string[]>([]);
  const [exportWarnings, setExportWarnings] = useState<string[]>([]);
  const [scormZipBlob, setScormZipBlob] = useState<Blob | null>(null);

  // Clear non-custom generated audios when TTS settings change (matches app.py)
  const prevTtsRef = useRef(`${ttsEngine}|${voiceProfile}|${speechRate}`);
  useEffect(() => {
    const key = `${ttsEngine}|${voiceProfile}|${speechRate}`;
    if (prevTtsRef.current !== key) {
      prevTtsRef.current = key;
      setSlides((prev) =>
        prev.map((s) =>
          s.audio && !s.audio.isCustom && !s.audio.isUpload ? { ...s, audio: undefined } : s
        )
      );
      setScormZipBlob(null);
    }
  }, [ttsEngine, voiceProfile, speechRate]);

  // Render PDF whenever pdfFile or imgDpi changes
  const prevPdfKeyRef = useRef<string>("");
  const renderPdf = useCallback(async (file: File, dpi: number, isNewFile: boolean) => {
    setPdfLoading(true);
    setPdfError("");
    setPdfProgress({ current: 0, total: 1 });
    try {
      const { images, texts } = await renderPdfToSlides(file, dpi, (current, total) => {
        setPdfProgress({ current, total });
      });
      setSlides((prev) =>
        images.map((img, idx) => ({
          index: idx,
          imageDataUrl: img,
          text: texts[idx] || "",
          note: isNewFile ? "" : prev[idx]?.note || "",
          audio: isNewFile ? undefined : prev[idx]?.audio,
        }))
      );
      if (isNewFile) {
        setQuizzes([]);
        setQuizConfig({ mode: "end", maxCount: 0, everyN: 3 });
        setImportedProjectName("");
        setImportSuccess("");
        setAiNarrDoneMsg("");
        setAiNarrError("");
        setScriptFile(null);
        setScriptMsg("");
        setBatchAudioStatus("");
        setBatchAudioErrors([]);
        setScormZipBlob(null);
        setExportStatus("");
      }
    } catch (e) {
      setPdfError(`Không thể đọc tệp PDF: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setPdfLoading(false);
      setPdfProgress(null);
    }
  }, []);

  useEffect(() => {
    if (!pdfFile) {
      prevPdfKeyRef.current = "";
      if (!importedProjectName) {
        setSlides([]);
        setQuizzes([]);
        setQuizConfig({ mode: "end", maxCount: 0, everyN: 3 });
      }
      return;
    }
    const fileId = `${pdfFile.name}|${pdfFile.size}|${pdfFile.lastModified}`;
    const isNewFile = prevPdfKeyRef.current !== fileId;
    prevPdfKeyRef.current = fileId;
    void renderPdf(pdfFile, imgDpi, isNewFile);
  }, [pdfFile, imgDpi, importedProjectName, renderPdf]);

  // Import previously exported SCORM 2004 (.zip) containing project_data.json
  const handleImportScorm = async (file: File) => {
    setImportLoading(true);
    setImportError("");
    setImportSuccess("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      const resp = await fetch("/api/import-scorm", { method: "POST", body: fd });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Không thể nhập gói SCORM.");
      }

      const payload = data as ImportedProjectPayload;
      const s = payload.settings || {};

      // Guard TTS effect so restored audio files are preserved
      const nextEngine = (s.ttsEngine || ttsEngine) as TtsEngine;
      const nextVoice = (s.voiceProfile || voiceProfile) as VoiceProfile;
      const nextRate = (s.speechRate || speechRate) as SpeechRate;
      prevTtsRef.current = `${nextEngine}|${nextVoice}|${nextRate}`;

      setLessonTitle(payload.title || "Bài giảng điện tử SCORM 2004");
      if (s.narrationStyle && NARRATION_STYLES.includes(s.narrationStyle)) {
        setNarrationStyle(s.narrationStyle);
      }
      if (typeof s.addIntroOutro === "boolean") setAddIntroOutro(s.addIntroOutro);
      setTtsEngine(nextEngine);
      setVoiceProfile(nextVoice);
      setSpeechRate(nextRate);
      if (typeof s.imgDpi === "number" && DPI_OPTIONS.includes(s.imgDpi)) setImgDpi(s.imgDpi);
      if (typeof s.passPercent === "number") setPassPercent(s.passPercent);
      if (typeof s.requireAudioFinish === "boolean") setRequireAudioFinish(s.requireAudioFinish);

      setPdfFile(null);
      setRefFiles([]);
      setRefCombined(payload.refText || "");
      setRefStats(Array.isArray(payload.refStats) ? payload.refStats : []);
      setSlides(payload.slides || []);
      setQuizzes(payload.quizzes || []);
      setQuizConfig(
        payload.quizConfig || {
          mode: "end",
          maxCount: (payload.quizzes || []).filter((q) => q.enabled !== false).length,
          everyN: 3,
        }
      );

      setImportedProjectName(file.name);
      setAiNarrDoneMsg("");
      setAiNarrError("");
      setBatchAudioStatus("");
      setBatchAudioErrors([]);
      setQuizError("");
      setQuizSuccess("");
      setScormZipBlob(null);
      setExportStatus("");

      const audioCount = (payload.slides || []).filter((sl) => Boolean(sl.audio?.base64)).length;
      setImportSuccess(
        `✅ Đã khôi phục dự án từ "${file.name}": ${(payload.slides || []).length} slide, ${audioCount} tệp âm thanh, ${(payload.quizzes || []).length} câu hỏi trắc nghiệm.`
      );
    } catch (e) {
      setImportError(
        `❌ ${e instanceof Error ? e.message : String(e)}`
      );
    } finally {
      setImportLoading(false);
    }
  };

  const handleCloseImportedProject = () => {
    setImportedProjectName("");
    setImportSuccess("");
    setImportError("");
    setSlides([]);
    setQuizzes([]);
    setQuizConfig({ mode: "end", maxCount: 0, everyN: 3 });
    setRefCombined("");
    setRefStats([]);
    setScormZipBlob(null);
    setExportStatus("");
  };

  // Handle reference files upload
  const handleRefFilesChange = async (files: FileList) => {
    const incoming = Array.from(files);
    const nextList = [...refFiles];
    for (const f of incoming) {
      if (!nextList.some((x) => x.name === f.name && x.size === f.size)) {
        nextList.push(f);
      }
    }
    setRefFiles(nextList);
    await processRefFiles(nextList);
  };

  const removeRefFile = async (index: number) => {
    const nextList = refFiles.filter((_, idx) => idx !== index);
    setRefFiles(nextList);
    if (nextList.length === 0) {
      setRefCombined("");
      setRefStats([]);
    } else {
      await processRefFiles(nextList);
    }
  };

  const processRefFiles = async (files: File[]) => {
    setRefLoading(true);
    const chunks: string[] = [];
    const stats: RefFileStat[] = [];

    for (const f of files) {
      const lower = f.name.toLowerCase();
      let text = "";
      let errMsg = "";
      try {
        if (lower.endsWith(".txt")) {
          text = await f.text();
        } else if (lower.endsWith(".pdf")) {
          text = await extractTextFromPdfFile(f);
        } else if (lower.endsWith(".docx")) {
          const fd = new FormData();
          fd.append("file", f);
          const resp = await fetch("/api/extract-docx", { method: "POST", body: fd });
          const data = await resp.json();
          if (!resp.ok) throw new Error(data.error || "Lỗi đọc DOCX");
          text = String(data.text || "");
        }
      } catch (e) {
        errMsg = e instanceof Error ? e.message : String(e);
      }
      const cleanT = text.trim();
      stats.push({ name: f.name, chars: cleanT.length, error: errMsg });
      if (cleanT) {
        chunks.push(`=== TÀI LIỆU THAM KHẢO: ${f.name} ===\n${cleanT}`);
      }
    }

    setRefCombined(chunks.join("\n\n").slice(0, 200000));
    setRefStats(stats);
    setRefLoading(false);
  };

  // Generate AI Narrations (NDJSON streaming)
  const handleGenerateNarrations = async () => {
    if (!slides.length) return;
    setAiNarrLoading(true);
    setAiNarrProgress(0);
    setAiNarrStatus("Đang kết nối AI...");
    setAiNarrError("");
    setAiNarrDoneMsg("");

    try {
      const resp = await fetch("/api/narrations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slideTexts: slides.map((s) => s.text),
          refText: refCombined,
          styleInstruction: narrationStyle,
          addIntroOutro,
        }),
      });

      if (!resp.ok || !resp.body) {
        throw new Error(`Lỗi máy chủ (HTTP ${resp.status})`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) continue;
          const evt = JSON.parse(line);
          if (evt.type === "progress") {
            setAiNarrProgress(Number(evt.progress) || 0);
            setAiNarrStatus(String(evt.message || ""));
          } else if (evt.type === "error") {
            throw new Error(String(evt.error || "Lỗi không xác định"));
          } else if (evt.type === "done") {
            const results: string[] = Array.isArray(evt.results) ? evt.results : [];
            let filledCount = 0;
            setSlides((prev) =>
              prev.map((s, idx) => {
                const cleanNote = String(results[idx] || "").trim();
                if (cleanNote) filledCount++;
                return { ...s, note: cleanNote };
              })
            );
            const refNote = refCombined
              ? ` (đã kết hợp ${refCombined.length.toLocaleString("vi-VN")} ký tự tài liệu tham khảo)`
              : "";
            setAiNarrDoneMsg(
              `✅ Đã soạn và điền lời thuyết minh cho ${filledCount}/${slides.length} trang${refNote}!`
            );
            setAiNarrProgress(1);
            setAiNarrStatus("");
          }
        }
      }
    } catch (e) {
      setAiNarrError(`❌ Lỗi khi gọi Gemini AI: ${e instanceof Error ? e.message : String(e)}`);
      setAiNarrStatus("");
    } finally {
      setAiNarrLoading(false);
    }
  };

  // Parse uploaded script (.docx / .txt)
  const handleParseScript = async (file: File) => {
    setScriptFile(file);
    setScriptError("");
    setScriptMsg("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("numPages", String(slides.length));
      const resp = await fetch("/api/parse-script", { method: "POST", body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Không đọc được tệp kịch bản");
      const notes: string[] = Array.isArray(data.notes) ? data.notes : [];
      setSlides((prev) => prev.map((s, idx) => ({ ...s, note: notes[idx] ?? "" })));
      setScriptMsg(`Đã nạp ${data.matchedCount || 0}/${slides.length} trang.`);
    } catch (e) {
      setScriptError(`Lỗi nạp kịch bản: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  // Export narration script to .docx
  const handleExportDocx = async () => {
    try {
      const resp = await fetch("/api/export-docx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: lessonTitle,
          notes: slides.map((s) => s.note),
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error || "Lỗi xuất DOCX");
      }
      const blob = await resp.blob();
      triggerDownload(blob, "Kich_ban_thuyet_minh.docx");
    } catch (e) {
      setAiNarrError(`Lỗi tải kịch bản: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  // Synthesize TTS for a single slide
  const requestTts = async (text: string): Promise<SlideAudio> => {
    const resp = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        voiceProfile,
        rate: speechRate,
        engine: ttsEngine,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || "Lỗi tạo âm thanh");
    }
    return {
      base64: data.audioBase64,
      ext: data.ext || "mp3",
      source: `AI (${data.engineLabel || "TTS"})`,
    };
  };

  const handleGenerateSingleAudio = async (idx: number) => {
    const txt = slides[idx]?.note.trim() || "";
    if (!txt) {
      setSlideAudioErrors((prev) => ({ ...prev, [idx]: "Vui lòng nhập lời thoại trước." }));
      return;
    }
    setSlideAudioLoading((prev) => ({ ...prev, [idx]: true }));
    setSlideAudioErrors((prev) => {
      const copy = { ...prev };
      delete copy[idx];
      return copy;
    });
    try {
      const audio = await requestTts(txt);
      setSlides((prev) => prev.map((s, i) => (i === idx ? { ...s, audio } : s)));
      setScormZipBlob(null);
    } catch (e) {
      setSlideAudioErrors((prev) => ({
        ...prev,
        [idx]: `❌ Lỗi tạo âm thanh trang ${idx + 1}: ${e instanceof Error ? e.message : String(e)}`,
      }));
    } finally {
      setSlideAudioLoading((prev) => ({ ...prev, [idx]: false }));
    }
  };

  // Generate audio in parallel batches (concurrency 4)
  const runAudioBatch = async (
    items: Array<{ idx: number; text: string }>,
    onProgress: (done: number, total: number, idx: number) => void
  ): Promise<{ map: Map<number, SlideAudio>; errors: string[] }> => {
    const map = new Map<number, SlideAudio>();
    const errors: string[] = [];
    let cursor = 0;
    let done = 0;
    const total = items.length;
    const concurrency = Math.min(4, total);

    const worker = async () => {
      while (cursor < total) {
        const current = items[cursor++];
        try {
          const audio = await requestTts(current.text);
          if (audio.base64) {
            map.set(current.idx, audio);
          }
        } catch (e) {
          errors.push(`Trang ${current.idx + 1}: ${e instanceof Error ? e.message : String(e)}`);
        }
        done++;
        onProgress(done, total, current.idx);
      }
    };

    await Promise.all(Array.from({ length: concurrency }, () => worker()));
    return { map, errors };
  };

  const handleBatchGenerateAudio = async () => {
    const items = slides
      .map((s, idx) => ({ idx, text: s.note.trim() }))
      .filter((item) => item.text.length > 0);
    if (!items.length) {
      setBatchAudioKind("warning");
      setBatchAudioStatus("Chưa có trang nào có lời thoại.");
      setBatchAudioErrors([]);
      return;
    }

    setBatchAudioLoading(true);
    setBatchAudioProgress(0);
    setBatchAudioKind("info");
    setBatchAudioStatus(`Đang tạo song song âm thanh cho ${items.length} trang...`);
    setBatchAudioErrors([]);

    const { map, errors } = await runAudioBatch(items, (done, total, idx) => {
      setBatchAudioProgress(done / total);
      setBatchAudioStatus(`Đã tạo ${done}/${total} tệp âm thanh (trang ${idx + 1})...`);
    });

    setSlides((prev) =>
      prev.map((s, i) => (map.has(i) ? { ...s, audio: map.get(i) } : s))
    );
    setScormZipBlob(null);

    if (errors.length > 0) {
      setBatchAudioKind("warning");
      setBatchAudioStatus(
        `⚠️ Đã tạo ${map.size} tệp âm thanh, nhưng có ${errors.length} trang bị lỗi.`
      );
      setBatchAudioErrors(errors);
    } else {
      setBatchAudioKind("success");
      setBatchAudioStatus(`✅ Đã tạo xong ${map.size} tệp âm thanh!`);
    }
    setBatchAudioLoading(false);
  };

  // Generate AI Quizzes
  const handleGenerateQuizzes = async () => {
    setQuizLoading(true);
    setQuizError("");
    setQuizSuccess("");
    try {
      const resp = await fetch("/api/quizzes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slideTexts: slides.map((s) => s.text),
          refText: refCombined,
          numQuestions: numAiQuestions,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Lỗi tạo câu hỏi");
      const rawQs: Array<{
        question: string;
        options: [string, string, string, string];
        answer: number;
        explanation?: string;
      }> = Array.isArray(data.quizzes) ? data.quizzes : [];
      const newQs: QuizItem[] = rawQs.map((q, i) => ({
        id: `q_${Date.now()}_${i}`,
        question: q.question,
        options: q.options,
        answer: q.answer,
        explanation: q.explanation || "",
        enabled: true,
        insertAfterSlide: null,
      }));
      setQuizzes((prev) => {
        const next = [...prev, ...newQs];
        const nextEnabled = next.filter((q) => q.enabled).length;
        setQuizConfig((cfg) => ({
          ...cfg,
          maxCount:
            cfg.maxCount === 0 || cfg.maxCount === prev.filter((q) => q.enabled).length
              ? nextEnabled
              : Math.min(cfg.maxCount, nextEnabled),
        }));
        return next;
      });
      setQuizSuccess(`✅ Đã thêm ${newQs.length} câu hỏi trắc nghiệm!`);
    } catch (e) {
      setQuizError(`❌ Lỗi tạo câu hỏi: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setQuizLoading(false);
    }
  };

  // Export quiz list to Word (.docx)
  const handleExportQuizzesDocx = async () => {
    if (!quizzes.length) return;
    setQuizExportLoading(true);
    setQuizError("");
    try {
      const resp = await fetch("/api/export-quizzes-docx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: lessonTitle,
          passPercent,
          quizzes,
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error || "Lỗi xuất tệp Word câu hỏi trắc nghiệm");
      }
      const blob = await resp.blob();
      triggerDownload(blob, "Cau_hoi_trac_nghiem.docx");
    } catch (e) {
      setQuizError(`❌ Lỗi xuất Word: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setQuizExportLoading(false);
    }
  };

  // Export SCORM 2004 (.zip)
  const handleExportScorm = async () => {
    if (!slides.length) return;
    setExportLoading(true);
    setExportProgress(0);
    setExportKind("info");
    setExportDetailErrors([]);
    setExportWarnings([]);
    setScormZipBlob(null);

    try {
      const missingItems = slides
        .map((s, idx) => ({ idx, text: s.note.trim(), hasAudio: Boolean(s.audio?.base64) }))
        .filter((item) => !item.hasAudio && item.text.length > 0)
        .map(({ idx, text }) => ({ idx, text }));

      const generatedMap = new Map<number, SlideAudio>();
      const localAudioErrors: string[] = [];
      const localWarnings: string[] = [];

      if (missingItems.length > 0) {
        setExportStatus(`Đang tạo song song âm thanh cho ${missingItems.length} trang...`);
        const { map, errors } = await runAudioBatch(missingItems, (done, total) => {
          setExportProgress(0.6 * (done / total));
        });
        map.forEach((v, k) => {
          generatedMap.set(k, v);
          if (voiceProfile.startsWith("male_") && v.source.includes("Google")) {
            localWarnings.push(
              `Trang ${k + 1}: Không tạo được giọng Nam nên đã chuyển sang ${v.source}.`
            );
          }
        });
        localAudioErrors.push(...errors);
        setSlides((prev) =>
          prev.map((s, i) => (map.has(i) ? { ...s, audio: map.get(i) } : s))
        );
      }

      setExportProgress(0.75);
      setExportStatus("Đang tạo gói SCORM 2004...");

      const payloadSlides = slides.map((s, idx) => {
        const audio = s.audio || generatedMap.get(idx);
        return {
          imageDataUrl: s.imageDataUrl,
          text: s.text,
          note: s.note.trim(),
          audioBase64: audio?.base64,
          audioExt: audio?.ext,
          audioSource: audio?.source,
        };
      });

      const resp = await fetch("/api/export-scorm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: lessonTitle,
          slides: payloadSlides,
          quizzes,
          quizConfig,
          settings: {
            narrationStyle,
            addIntroOutro,
            ttsEngine,
            voiceProfile,
            speechRate,
            imgDpi,
            passPercent,
            requireAudioFinish,
          },
          refText: refCombined,
          refStats,
          passPercent,
          requireAudioFinish,
          voiceProfile,
          rate: speechRate,
          engine: ttsEngine,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Lỗi đóng gói SCORM 2004");

      const allErrors = [...localAudioErrors, ...(data.audioErrors || [])];
      const allWarnings = [...localWarnings, ...(data.fallbackWarnings || [])];
      const blob = base64ToBlob(data.zipBase64, "application/zip");

      setScormZipBlob(blob);
      setExportProgress(1);
      setExportDetailErrors(allErrors);
      setExportWarnings(allWarnings);

      if (allErrors.length > 0) {
        setExportKind("warning");
        setExportStatus("⚠️ Đã đóng gói SCORM 2004 nhưng một số trang không tạo được âm thanh.");
      } else if (allWarnings.length > 0) {
        setExportKind("warning");
        setExportStatus(
          "⚠️ Đã đóng gói SCORM 2004, nhưng một số trang đã tự chuyển sang giọng Google (nữ)."
        );
      } else {
        setExportKind("success");
        setExportStatus("✅ Hoàn tất! Bạn có thể tải gói SCORM 2004 bên dưới.");
      }
    } catch (e) {
      setExportKind("error");
      setExportStatus(`❌ Lỗi đóng gói SCORM 2004: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setExportLoading(false);
    }
  };

  const readableRefFiles = refStats.filter((s) => s.chars > 0);
  const emptyRefFiles = refStats.filter((s) => s.chars === 0);
  const hasAnyNote = slides.some((s) => s.note.trim().length > 0);

  const enabledQuizzes = quizzes.filter(
    (q) => q.enabled !== false && q.question.trim().length > 0
  );
  const includedQuizCount = Math.min(enabledQuizzes.length, Math.max(0, quizConfig.maxCount));
  const selectedQuizzesForPreview = enabledQuizzes.slice(0, includedQuizCount);

  const placementPreviewText = (() => {
    if (!selectedQuizzesForPreview.length || !slides.length) {
      return "Chưa có câu hỏi nào được chọn đưa vào gói SCORM.";
    }
    if (quizConfig.mode === "end") {
      return `Chèn toàn bộ ${selectedQuizzesForPreview.length} câu hỏi vào cuối bài giảng (sau Slide ${slides.length}).`;
    }
    if (quizConfig.mode === "custom") {
      const buckets = new Map<string, number>();
      for (const q of selectedQuizzesForPreview) {
        const key =
          typeof q.insertAfterSlide === "number" &&
          q.insertAfterSlide >= 1 &&
          q.insertAfterSlide < slides.length
            ? `Sau Slide ${q.insertAfterSlide}`
            : `Cuối bài (sau Slide ${slides.length})`;
        buckets.set(key, (buckets.get(key) || 0) + 1);
      }
      return (
        "Dự kiến: " +
        Array.from(buckets.entries())
          .map(([k, v]) => `${k} (${v} câu)`)
          .join(" → ")
      );
    }
    const stepN = Math.max(1, quizConfig.everyN || 3);
    const cps: number[] = [];
    for (let s = stepN; s <= slides.length; s += stepN) cps.push(s);
    if (!cps.length) {
      return `Mỗi ${stepN} slide lớn hơn tổng ${slides.length} slide → chèn toàn bộ ${selectedQuizzesForPreview.length} câu vào cuối bài.`;
    }
    const base = Math.floor(selectedQuizzesForPreview.length / cps.length);
    const rem = selectedQuizzesForPreview.length % cps.length;
    const parts: string[] = [];
    cps.forEach((cp, idx) => {
      const cnt = base + (idx < rem ? 1 : 0);
      if (cnt > 0) {
        parts.push(
          cp < slides.length
            ? `Sau Slide ${cp} (${cnt} câu)`
            : `Cuối bài / Slide ${cp} (${cnt} câu)`
        );
      }
    });
    return "Dự kiến: " + parts.join(" → ");
  })();

  return (
    <div className="flex min-h-screen w-full bg-white text-slate-800">
      {/* Sidebar */}
      <aside
        className={`shrink-0 border-r border-slate-200 bg-[#f0f2f6] transition-all duration-200 ${
          sidebarOpen ? "w-[300px]" : "w-0 overflow-hidden border-r-0"
        }`}
      >
        <div className="flex h-full w-[300px] flex-col overflow-y-auto px-4 pb-6 pt-3">
          {/* Sidebar Header matching original Streamlit CSS */}
          <div className="relative flex min-h-[2.2rem] items-center justify-center px-8 pb-0.5 pt-1">
            <span className="sidebar-author-name whitespace-nowrap text-center text-[1.22rem] font-extrabold leading-tight tracking-[0.015em]">
              Trần Xuân Hào
            </span>
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              title="Thu gọn thanh cấu hình"
              className="absolute right-0 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-500 hover:bg-slate-200/70 hover:text-slate-700"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          </div>
          <div className="dept-badge mx-auto mb-4 mt-1 w-fit rounded-full px-3 py-1 text-center text-[0.82rem] font-bold leading-snug">
            Khoa Tin học - Trường Sư phạm
          </div>

          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">Tên bài giảng</label>
              <input
                type="text"
                value={lessonTitle}
                onChange={(e) => setLessonTitle(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
              />
            </div>

            <hr className="border-slate-300/70" />

            <p className="border-b border-slate-300/70 pb-1 text-[0.82rem] font-bold uppercase tracking-wide text-slate-700">
              🤖 Trí tuệ nhân tạo
            </p>

            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">
                Phong cách lời thuyết minh
              </label>
              <select
                value={narrationStyle}
                onChange={(e) => setNarrationStyle(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-blue-500"
              >
                {NARRATION_STYLES.map((style) => (
                  <option key={style} value={style}>
                    {style}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex cursor-pointer items-start gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={addIntroOutro}
                onChange={(e) => setAddIntroOutro(e.target.checked)}
                className="mt-1 h-4 w-4 accent-red-500"
              />
              <span>Tự thêm lời chào đầu bài &amp; cảm ơn cuối bài</span>
            </label>

            <hr className="border-slate-300/70" />

            <p className="border-b border-slate-300/70 pb-1 text-[0.82rem] font-bold uppercase tracking-wide text-slate-700">
              🔊 Giọng đọc &amp; Đóng gói
            </p>

            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">
                Bộ tạo giọng đọc AI (Miễn phí)
              </label>
              <select
                value={ttsEngine}
                onChange={(e) => setTtsEngine(e.target.value as TtsEngine)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-blue-500"
              >
                <option value="gtts">Google tiếng Việt (Miễn phí, liền mạch)</option>
                <option value="edge_auto">Tự động (Ưu tiên Microsoft, lỗi chuyển Google)</option>
                <option value="edge_only">Microsoft Edge (Miễn phí, nhiều sắc thái giọng)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">
                Giọng đọc (Nam / Nữ &amp; Sắc thái)
              </label>
              <select
                value={voiceProfile}
                onChange={(e) => setVoiceProfile(e.target.value as VoiceProfile)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-blue-500"
              >
                <option value="female_std">Nữ - Tự nhiên (Google / Hoài My)</option>
                <option value="female_bright">Nữ - Sáng, trẻ trung (Hoài My)</option>
                <option value="male_std">Nam - Chuẩn mực (Nam Minh)</option>
                <option value="male_deep">Nam - Trầm ấm (Nam Minh)</option>
              </select>
              {ttsEngine === "gtts" && voiceProfile !== "female_std" && (
                <p className="mt-1 text-xs leading-snug text-slate-500">
                  Để xuất đúng giọng Nam hoặc sắc thái tùy chỉnh, hệ thống tự động dùng giọng
                  Microsoft Edge miễn phí.
                </p>
              )}
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between text-sm font-medium text-slate-700">
                <span>Tốc độ đọc</span>
                <span className="font-semibold text-red-500">{speechRate}</span>
              </div>
              <input
                type="range"
                min={0}
                max={SPEECH_RATES.length - 1}
                step={1}
                value={SPEECH_RATES.indexOf(speechRate)}
                onChange={(e) => setSpeechRate(SPEECH_RATES[Number(e.target.value)])}
                className="streamlit-slider w-full cursor-pointer"
              />
              <div className="flex justify-between text-[11px] text-slate-500">
                <span>-20%</span>
                <span>+20%</span>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">
                Độ nét ảnh slide (DPI)
              </label>
              <select
                value={imgDpi}
                onChange={(e) => setImgDpi(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-blue-500"
              >
                {DPI_OPTIONS.map((dpi) => (
                  <option key={dpi} value={dpi}>
                    {dpi}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between text-sm font-medium text-slate-700">
                <span>Điểm đạt trắc nghiệm (%)</span>
                <span className="font-semibold text-red-500">{passPercent}</span>
              </div>
              <input
                type="range"
                min={50}
                max={100}
                step={5}
                value={passPercent}
                onChange={(e) => setPassPercent(Number(e.target.value))}
                className="streamlit-slider w-full cursor-pointer"
              />
              <div className="flex justify-between text-[11px] text-slate-500">
                <span>50</span>
                <span>100</span>
              </div>
            </div>

            <label className="flex cursor-pointer items-start gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={requireAudioFinish}
                onChange={(e) => setRequireAudioFinish(e.target.checked)}
                className="mt-1 h-4 w-4 accent-red-500"
              />
              <span>Khóa nút Trang sau cho đến khi nghe hết âm thanh</span>
            </label>

            <hr className="border-slate-300/70" />
            <p className="text-xs leading-relaxed text-slate-500">
              © 2026 Công cụ Tạo bài giảng SCORM 2004 AI Bro. Phát triển hỗ trợ giảng dạy số.
            </p>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="min-w-0 flex-1 overflow-y-auto px-5 pb-8 pt-3 md:px-8">
        <div className="mx-auto max-w-[1280px] space-y-3.5">
          {!sidebarOpen && (
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <Menu className="h-4 w-4" />
              Mở cấu hình
            </button>
          )}

          {/* Hero */}
          <div className="app-hero rounded-xl px-5 py-3">
            <h1 className="m-0 text-[1.18rem] font-bold leading-snug tracking-[-0.01em] text-slate-900">
              🎓 Tạo gói SCORM 2004 AI Bro
            </h1>
            <p className="mt-1 text-[0.92rem] leading-snug text-slate-700/90">
              Chuyển đổi bài giảng PDF thành khóa học SCORM 2004 chuẩn LMS với lời thuyết minh AI,
              giọng đọc tự nhiên và bài kiểm tra trắc nghiệm.
            </p>
          </div>

          {/* Quick Guide Expander */}
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
            <button
              type="button"
              onClick={() => setGuideOpen((v) => !v)}
              className="flex w-full items-center justify-between px-4 py-2.5 text-left text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              <span className="whitespace-nowrap">📖 Hướng dẫn nhanh (4 bước)</span>
              {guideOpen ? (
                <ChevronUp className="h-4 w-4 text-slate-500" />
              ) : (
                <ChevronDown className="h-4 w-4 text-slate-500" />
              )}
            </button>
            {guideOpen && (
              <div className="border-t border-slate-200 px-5 py-3 text-sm leading-relaxed text-slate-700">
                <ul className="list-disc space-y-1.5 pl-5">
                  <li>
                    <strong>Bước 1 – Cấu hình bên trái:</strong> Nhập tên bài giảng, chọn phong
                    cách giảng và giọng đọc.
                  </li>
                  <li>
                    <strong>Bước 2 – Tải tài liệu:</strong> Tải tệp bài giảng <code>.pdf</code>{" "}
                    vào ô <strong>1</strong> và tài liệu tham khảo (<code>.pdf</code>,{" "}
                    <code>.docx</code>, <code>.txt</code>) vào ô <strong>2</strong>.
                  </li>
                  <li>
                    <strong>Bước 3 – Biên tập lời thoại &amp; Âm thanh:</strong> Bấm{" "}
                    <strong>🤖 AI tự động viết lời thuyết minh</strong>, chỉnh sửa trực tiếp hoặc
                    tạo âm thanh cho từng trang.
                  </li>
                  <li>
                    <strong>Bước 4 – Trắc nghiệm &amp; Xuất SCORM:</strong> Tạo câu hỏi ở thẻ trắc
                    nghiệm (tùy chọn) và bấm{" "}
                    <strong>🚀 Đóng gói &amp; Xuất tệp SCORM 2004 (.zip)</strong>.
                  </li>
                </ul>
              </div>
            )}
          </div>

          {/* Input Mode Switcher: Create from PDF or Import SCORM .zip */}
          <div className="space-y-3">
            <div className="flex gap-2 border-b border-slate-200">
              <button
                type="button"
                onClick={() => setInputMode("pdf")}
                className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition ${
                  inputMode === "pdf"
                    ? "border-blue-600 text-blue-700"
                    : "border-transparent text-slate-600 hover:text-slate-900"
                }`}
              >
                📄 Tạo mới từ tệp PDF
              </button>
              <button
                type="button"
                onClick={() => setInputMode("import")}
                className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition ${
                  inputMode === "import"
                    ? "border-blue-600 text-blue-700"
                    : "border-transparent text-slate-600 hover:text-slate-900"
                }`}
              >
                📦 Mở / Nhập gói SCORM (.zip) để chỉnh sửa
              </button>
            </div>

            {inputMode === "pdf" ? (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div>
                  <FileDropzone
                    label="1. Chọn tệp PDF bài giảng (Bắt buộc)"
                    accept=".pdf,application/pdf"
                    onFilesSelected={(files) => {
                      const first = files[0];
                      if (first) setPdfFile(first);
                    }}
                  />
                  {pdfFile && (
                    <div className="mt-2 flex items-center justify-between rounded-md bg-slate-50 px-3 py-1.5 text-sm text-slate-700">
                      <span className="truncate font-medium">{pdfFile.name}</span>
                      <button
                        type="button"
                        onClick={() => setPdfFile(null)}
                        className="ml-2 text-slate-400 hover:text-slate-700"
                        title="Xóa tệp PDF"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  )}
                </div>

                <div>
                  <FileDropzone
                    label="2. Tải lên tài liệu liên quan (Hỗ trợ nhiều tệp PDF, Word, TXT)"
                    accept=".pdf,.docx,.txt"
                    multiple
                    onFilesSelected={(files) => void handleRefFilesChange(files)}
                  />
                  {refFiles.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {refFiles.map((f, idx) => (
                        <span
                          key={`${f.name}-${f.size}`}
                          className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700"
                        >
                          <span className="max-w-[180px] truncate">{f.name}</span>
                          <button
                            type="button"
                            onClick={() => void removeRefFile(idx)}
                            className="text-slate-400 hover:text-slate-700"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-2.5">
                <FileDropzone
                  label="Tải lên gói SCORM 2004 (.zip) đã xuất từ ứng dụng này để tiếp tục chỉnh sửa"
                  accept=".zip,application/zip"
                  disabled={importLoading}
                  onFilesSelected={(files) => {
                    const first = files[0];
                    if (first) void handleImportScorm(first);
                  }}
                />
                {importLoading && (
                  <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm text-blue-800">
                    Đang giải nén và khôi phục dữ liệu dự án SCORM...
                  </div>
                )}
                {importError && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
                    {importError}
                  </div>
                )}
                {importSuccess && (
                  <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-2.5 text-sm text-green-800">
                    {importSuccess}
                  </div>
                )}
              </div>
            )}

            {importedProjectName && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-900">
                <span>
                  📂 Đang chỉnh sửa dự án nhập từ: <strong>{importedProjectName}</strong> (khi xuất
                  lại sẽ tạo gói SCORM .zip mới kèm dữ liệu cập nhật).
                </span>
                <button
                  type="button"
                  onClick={handleCloseImportedProject}
                  className="rounded-md border border-emerald-300 bg-white px-2.5 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
                >
                  Đóng dự án
                </button>
              </div>
            )}
          </div>

          {/* Reference reading status */}
          {refLoading && (
            <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm text-blue-800">
              Đang đọc nội dung tài liệu tham khảo...
            </div>
          )}
          {!refLoading && readableRefFiles.length > 0 && (
            <div className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-2.5 text-sm text-sky-900">
              📚 <strong>Đã đọc thành công tài liệu tham khảo:</strong>{" "}
              {readableRefFiles
                .map((s) => `${s.name} (${s.chars.toLocaleString("vi-VN")} ký tự)`)
                .join(", ")}
            </div>
          )}
          {!refLoading && emptyRefFiles.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
              ⚠️ Không trích xuất được chữ từ tệp:{" "}
              <strong>{emptyRefFiles.map((s) => s.name).join(", ")}</strong> (có thể là tệp PDF
              dạng ảnh quét chưa nhận dạng chữ nên AI không đọc được nội dung bên trong).
            </div>
          )}

          {/* PDF Loading / Error */}
          {pdfLoading && pdfProgress && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
              <div className="mb-1.5 font-medium">
                Đang chuyển đổi PDF sang ảnh slide ({pdfProgress.current}/{pdfProgress.total})...
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                <div
                  className="h-full bg-blue-600 transition-all"
                  style={{
                    width: `${Math.round((pdfProgress.current / Math.max(1, pdfProgress.total)) * 100)}%`,
                  }}
                />
              </div>
            </div>
          )}
          {pdfError && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
              {pdfError}
            </div>
          )}

          {/* Main Workspace when PDF is loaded */}
          {slides.length > 0 && (
            <>
              {/* Narration Management Box */}
              <div className="rounded-[10px] border border-slate-200 bg-white p-4 shadow-2xs">
                <div className="mb-3 text-sm font-bold text-slate-900">
                  ✨ Tạo &amp; Quản lý lời thuyết minh cho các trang chiếu
                </div>
                <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-[1.85fr_1.5fr_0.65fr]">
                  <div>
                    <button
                      type="button"
                      disabled={aiNarrLoading}
                      onClick={() => void handleGenerateNarrations()}
                      className="inline-flex w-full items-center justify-center rounded-lg bg-red-500 px-4 py-2 text-center text-sm font-semibold text-white transition hover:bg-red-600 disabled:cursor-not-allowed disabled:opacity-65"
                    >
                      🤖 AI tự động viết lời thuyết minh (Đối chiếu Trang chiếu + Tài liệu liên quan)
                    </button>
                    {aiNarrLoading && (
                      <div className="mt-2.5 space-y-1">
                        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className="h-full bg-blue-600 transition-all duration-300"
                            style={{ width: `${Math.round(aiNarrProgress * 100)}%` }}
                          />
                        </div>
                        <div className="text-xs text-slate-600">{aiNarrStatus}</div>
                      </div>
                    )}
                    {aiNarrDoneMsg && (
                      <div className="mt-2 rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-800">
                        {aiNarrDoneMsg}
                      </div>
                    )}
                    {aiNarrError && (
                      <div className="mt-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
                        {aiNarrError}
                      </div>
                    )}
                  </div>

                  {/* Script Upload Expander */}
                  <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
                    <button
                      type="button"
                      onClick={() => setScriptExpanderOpen((v) => !v)}
                      className="flex w-full items-center justify-between px-3.5 py-2 text-left text-sm font-medium text-slate-800 hover:bg-slate-50"
                    >
                      <span className="whitespace-nowrap">📂 Nạp từ tệp Word / Văn bản</span>
                      {scriptExpanderOpen ? (
                        <ChevronUp className="h-4 w-4 text-slate-500" />
                      ) : (
                        <ChevronDown className="h-4 w-4 text-slate-500" />
                      )}
                    </button>
                    {scriptExpanderOpen && (
                      <div className="space-y-2 border-t border-slate-200 p-3">
                        <FileDropzone
                          label="Chọn tệp kịch bản ('Trang 1: ...' hoặc 'Slide 1: ...')"
                          accept=".docx,.txt"
                          compact
                          onFilesSelected={(files) => {
                            if (files[0]) void handleParseScript(files[0]);
                          }}
                        />
                        {scriptFile && (
                          <div className="flex items-center justify-between text-xs text-slate-600">
                            <span className="truncate">{scriptFile.name}</span>
                            <button
                              type="button"
                              onClick={() => void handleParseScript(scriptFile)}
                              className="ml-2 shrink-0 rounded border border-slate-300 bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-50"
                            >
                              🔄 Nạp lại
                            </button>
                          </div>
                        )}
                        {scriptMsg && (
                          <div className="rounded bg-green-50 px-2.5 py-1.5 text-xs text-green-800">
                            {scriptMsg}
                          </div>
                        )}
                        {scriptError && (
                          <div className="rounded bg-red-50 px-2.5 py-1.5 text-xs text-red-800">
                            {scriptError}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Export DOCX */}
                  <div className="flex lg:justify-end">
                    {hasAnyNote && (
                      <button
                        type="button"
                        onClick={() => void handleExportDocx()}
                        className="inline-flex w-full items-center justify-center rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 lg:w-auto"
                      >
                        💾 Tải kịch bản (.docx)
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* Tabs */}
              <div>
                <div className="flex gap-6 border-b border-slate-200">
                  <button
                    type="button"
                    onClick={() => setActiveTab("slides")}
                    className={`-mb-px border-b-2 px-1 py-2.5 text-sm font-medium transition ${
                      activeTab === "slides"
                        ? "border-red-500 text-red-600"
                        : "border-transparent text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    🖼️ Trang chiếu, Lời thoại &amp; Âm thanh ({slides.length} trang)
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab("quizzes")}
                    className={`-mb-px border-b-2 px-1 py-2.5 text-sm font-medium transition ${
                      activeTab === "quizzes"
                        ? "border-red-500 text-red-600"
                        : "border-transparent text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    📝 Câu hỏi trắc nghiệm{" "}
                    {quizzes.length > 0 ? `(${includedQuizCount}/${quizzes.length})` : ""}
                  </button>
                </div>

                {/* Tab 1: Slides, Notes & Audio */}
                {activeTab === "slides" && (
                  <div className="mt-4 space-y-4">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                      <button
                        type="button"
                        disabled={batchAudioLoading}
                        onClick={() => void handleBatchGenerateAudio()}
                        className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        🔊 Tạo sẵn âm thanh AI cho tất cả các trang có lời thoại
                      </button>
                    </div>

                    {batchAudioLoading && (
                      <div className="space-y-1">
                        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className="h-full bg-blue-600 transition-all"
                            style={{ width: `${Math.round(batchAudioProgress * 100)}%` }}
                          />
                        </div>
                        <div className="text-xs text-slate-600">{batchAudioStatus}</div>
                      </div>
                    )}
                    {!batchAudioLoading && batchAudioStatus && (
                      <div
                        className={`rounded-lg border px-4 py-2.5 text-sm ${
                          batchAudioKind === "success"
                            ? "border-green-200 bg-green-50 text-green-800"
                            : batchAudioKind === "warning"
                            ? "border-amber-200 bg-amber-50 text-amber-900"
                            : "border-blue-200 bg-blue-50 text-blue-800"
                        }`}
                      >
                        {batchAudioStatus}
                      </div>
                    )}
                    {batchAudioErrors.length > 0 && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
                        <div className="font-semibold">Chi tiết lỗi tạo âm thanh:</div>
                        <ul className="mt-1 list-disc pl-5">
                          {batchAudioErrors.map((err, i) => (
                            <li key={i}>{err}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {/* Slide Cards */}
                    <div className="space-y-4">
                      {slides.map((slide) => (
                        <div
                          key={slide.index}
                          className="rounded-[10px] border border-slate-200 bg-white p-4"
                        >
                          <div className="grid grid-cols-1 gap-4 md:grid-cols-[1fr_2fr]">
                            <div>
                              <img
                                src={slide.imageDataUrl}
                                alt={`Trang ${slide.index + 1}`}
                                className="w-full rounded-md border border-slate-200 bg-white object-contain"
                              />
                              <p className="mt-1.5 text-center text-xs text-slate-500">
                                Trang {slide.index + 1}
                              </p>
                            </div>

                            <div className="flex flex-col gap-2.5">
                              <div>
                                <label className="mb-1 block text-sm font-medium text-slate-800">
                                  Lời thuyết minh trang {slide.index + 1}
                                </label>
                                <textarea
                                  rows={5}
                                  value={slide.note}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setSlides((prev) =>
                                      prev.map((s) =>
                                        s.index === slide.index ? { ...s, note: val } : s
                                      )
                                    );
                                  }}
                                  className="w-full resize-y rounded-lg border border-slate-300 bg-slate-50/50 px-3 py-2 text-sm leading-relaxed text-slate-800 outline-none focus:border-blue-500 focus:bg-white focus:ring-1 focus:ring-blue-500"
                                />
                              </div>

                              <div className="flex flex-wrap items-center gap-2">
                                <button
                                  type="button"
                                  disabled={Boolean(slideAudioLoading[slide.index])}
                                  onClick={() => void handleGenerateSingleAudio(slide.index)}
                                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                                >
                                  {slideAudioLoading[slide.index]
                                    ? "Đang tạo file âm thanh..."
                                    : `🎙️ Tạo / Cập nhật âm thanh trang ${slide.index + 1}`}
                                </button>

                                {slide.audio && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        if (!slide.audio) return;
                                        const blob = base64ToBlob(
                                          slide.audio.base64,
                                          `audio/${slide.audio.ext}`
                                        );
                                        triggerDownload(
                                          blob,
                                          `slide_${slide.index + 1}_audio.${slide.audio.ext}`
                                        );
                                      }}
                                      className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
                                    >
                                      ⬇️ Tải âm thanh trang {slide.index + 1}
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setSlides((prev) =>
                                          prev.map((s) =>
                                            s.index === slide.index
                                              ? { ...s, audio: undefined }
                                              : s
                                          )
                                        );
                                        setScormZipBlob(null);
                                      }}
                                      className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-sm font-semibold text-slate-800 transition hover:bg-red-50 hover:text-red-700"
                                    >
                                      🗑️ Xóa âm thanh
                                    </button>
                                  </>
                                )}
                              </div>

                              {slideAudioErrors[slide.index] && (
                                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                                  {slideAudioErrors[slide.index]}
                                </div>
                              )}

                              {slide.audio && (
                                <div className="space-y-1.5 pt-1">
                                  <p className="text-xs text-slate-500">
                                    🎵 Tệp thoại hiện tại:{" "}
                                    <strong className="text-slate-700">{slide.audio.source}</strong>{" "}
                                    <em>(sẽ dùng trực tiếp khi xuất gói SCORM)</em>
                                  </p>
                                  <audio
                                    controls
                                    className="h-9 w-full max-w-md"
                                    src={`data:audio/${slide.audio.ext};base64,${slide.audio.base64}`}
                                  />
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Tab 2: Quizzes */}
                {activeTab === "quizzes" && (
                  <div className="mt-4 space-y-4">
                    <div className="grid grid-cols-1 items-end gap-3 md:grid-cols-[0.8fr_1.9fr_1fr_1.1fr]">
                      <div>
                        <label className="mb-1 block text-sm font-medium text-slate-800">
                          Số câu AI tạo
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={20}
                          value={numAiQuestions}
                          onChange={(e) =>
                            setNumAiQuestions(
                              Math.min(20, Math.max(1, Number(e.target.value) || 1))
                            )
                          }
                          className="w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
                        />
                      </div>

                      <button
                        type="button"
                        disabled={quizLoading}
                        onClick={() => void handleGenerateQuizzes()}
                        className="inline-flex h-[38px] items-center justify-center rounded-lg border border-slate-300 bg-white px-4 text-sm font-semibold text-slate-800 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {quizLoading
                          ? "Gemini AI đang biên soạn câu hỏi..."
                          : "🤖 AI tự động tạo câu hỏi trắc nghiệm"}
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setQuizzes((prev) => {
                            const next = [
                              ...prev,
                              {
                                id: `q_${Date.now()}`,
                                question: "",
                                options: ["Đáp án A", "Đáp án B", "Đáp án C", "Đáp án D"] as [
                                  string,
                                  string,
                                  string,
                                  string,
                                ],
                                answer: 0,
                                explanation: "",
                                enabled: true,
                                insertAfterSlide: null,
                              },
                            ];
                            const nextEnabled = next.filter((q) => q.enabled).length;
                            setQuizConfig((cfg) => ({
                              ...cfg,
                              maxCount: Math.max(cfg.maxCount, nextEnabled),
                            }));
                            return next;
                          });
                        }}
                        className="inline-flex h-[38px] items-center justify-center rounded-lg border border-slate-300 bg-white px-4 text-sm font-semibold text-slate-800 transition hover:bg-slate-50"
                      >
                        ➕ Thêm câu thủ công
                      </button>

                      <button
                        type="button"
                        disabled={!quizzes.length || quizExportLoading}
                        onClick={() => void handleExportQuizzesDocx()}
                        className="inline-flex h-[38px] items-center justify-center rounded-lg border border-blue-300 bg-blue-50 px-3.5 text-sm font-semibold text-blue-800 transition hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {quizExportLoading
                          ? "Đang xuất Word..."
                          : "📄 Xuất Word câu hỏi trắc nghiệm"}
                      </button>
                    </div>

                    {/* Quiz Quantity & Placement Settings */}
                    {quizzes.length > 0 && (
                      <div className="space-y-3 rounded-[10px] border border-slate-200 bg-slate-50/70 p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-bold text-slate-900">
                            ⚙️ Tùy chỉnh số lượng &amp; vị trí chèn câu hỏi vào SCORM
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setQuizzes((prev) => prev.map((q) => ({ ...q, enabled: true })));
                                setQuizConfig((cfg) => ({ ...cfg, maxCount: quizzes.length }));
                              }}
                              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            >
                              Chọn tất cả
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setQuizzes((prev) => prev.map((q) => ({ ...q, enabled: false })));
                                setQuizConfig((cfg) => ({ ...cfg, maxCount: 0 }));
                              }}
                              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            >
                              Bỏ chọn tất cả
                            </button>
                          </div>
                        </div>

                        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                          <div>
                            <label className="mb-1 block text-xs font-medium text-slate-700">
                              Số lượng câu hỏi đưa vào SCORM (tối đa {enabledQuizzes.length} câu đang chọn)
                            </label>
                            <input
                              type="number"
                              min={0}
                              max={Math.max(0, quizzes.length)}
                              value={quizConfig.maxCount}
                              onChange={(e) => {
                                const val = Math.max(
                                  0,
                                  Math.min(quizzes.length, Number(e.target.value) || 0)
                                );
                                setQuizConfig((cfg) => ({ ...cfg, maxCount: val }));
                              }}
                              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-800 outline-none focus:border-blue-500"
                            />
                          </div>

                          <div>
                            <label className="mb-1 block text-xs font-medium text-slate-700">
                              Vị trí chèn trong luồng trình chiếu
                            </label>
                            <select
                              value={quizConfig.mode}
                              onChange={(e) =>
                                setQuizConfig((cfg) => ({
                                  ...cfg,
                                  mode: e.target.value as QuizPlacementMode,
                                }))
                              }
                              className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-800 outline-none focus:border-blue-500"
                            >
                              <option value="end">
                                Chèn toàn bộ vào cuối bài giảng (sau slide cuối)
                              </option>
                              <option value="custom">
                                Chèn xen kẽ sau từng slide cụ thể
                              </option>
                              <option value="every_n">
                                Tự động chia đều sau mỗi N slide
                              </option>
                            </select>
                          </div>

                          {quizConfig.mode === "every_n" && (
                            <div>
                              <label className="mb-1 block text-xs font-medium text-slate-700">
                                Chèn câu hỏi sau mỗi N slide
                              </label>
                              <input
                                type="number"
                                min={1}
                                max={Math.max(1, slides.length)}
                                value={quizConfig.everyN}
                                onChange={(e) => {
                                  const val = Math.max(
                                    1,
                                    Math.min(
                                      Math.max(1, slides.length),
                                      Number(e.target.value) || 1
                                    )
                                  );
                                  setQuizConfig((cfg) => ({ ...cfg, everyN: val }));
                                }}
                                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-800 outline-none focus:border-blue-500"
                              />
                            </div>
                          )}
                        </div>

                        <div className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
                          📍 {placementPreviewText}
                        </div>
                      </div>
                    )}

                    {quizSuccess && (
                      <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-2.5 text-sm text-green-800">
                        {quizSuccess}
                      </div>
                    )}
                    {quizError && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
                        {quizError}
                      </div>
                    )}

                    <div className="space-y-3">
                      {quizzes.map((qItem, qIdx) => (
                        <div
                          key={qItem.id || qIdx}
                          className={`space-y-3 rounded-[10px] border p-4 transition ${
                            qItem.enabled
                              ? "border-slate-200 bg-white"
                              : "border-slate-200/70 bg-slate-50/70 opacity-75"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
                            <label className="flex cursor-pointer items-center gap-2 text-sm font-semibold text-slate-800">
                              <input
                                type="checkbox"
                                checked={qItem.enabled !== false}
                                onChange={(e) => {
                                  const checked = e.target.checked;
                                  setQuizzes((prev) => {
                                    const next = prev.map((q, i) =>
                                      i === qIdx ? { ...q, enabled: checked } : q
                                    );
                                    const nextEnabled = next.filter((q) => q.enabled).length;
                                    setQuizConfig((cfg) => ({
                                      ...cfg,
                                      maxCount: checked
                                        ? Math.max(cfg.maxCount, nextEnabled)
                                        : Math.min(cfg.maxCount, nextEnabled),
                                    }));
                                    return next;
                                  });
                                }}
                                className="h-4 w-4 accent-red-500"
                              />
                              <span>Câu hỏi {qIdx + 1} (Đưa vào SCORM)</span>
                            </label>

                            <div className="flex items-center gap-2">
                              {quizConfig.mode === "custom" && (
                                <select
                                  value={qItem.insertAfterSlide ?? "end"}
                                  onChange={(e) => {
                                    const raw = e.target.value;
                                    const parsed = raw === "end" ? null : Number(raw);
                                    setQuizzes((prev) =>
                                      prev.map((q, i) =>
                                        i === qIdx ? { ...q, insertAfterSlide: parsed } : q
                                      )
                                    );
                                  }}
                                  className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700 outline-none focus:border-blue-500"
                                >
                                  <option value="end">Cuối bài giảng</option>
                                  {slides.map((sl) => (
                                    <option key={sl.index} value={sl.index + 1}>
                                      Sau Slide {sl.index + 1}
                                    </option>
                                  ))}
                                </select>
                              )}

                              <button
                                type="button"
                                onClick={() =>
                                  setQuizzes((prev) => prev.filter((_, i) => i !== qIdx))
                                }
                                className="inline-flex h-[32px] shrink-0 items-center justify-center rounded-lg border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-800 transition hover:bg-red-50 hover:text-red-700"
                              >
                                🗑️ Xóa
                              </button>
                            </div>
                          </div>

                          <div>
                            <label className="mb-1 block text-xs font-medium text-slate-700">
                              Nội dung câu hỏi
                            </label>
                            <input
                              type="text"
                              value={qItem.question}
                              onChange={(e) => {
                                const val = e.target.value;
                                setQuizzes((prev) =>
                                  prev.map((q, i) =>
                                    i === qIdx ? { ...q, question: val } : q
                                  )
                                );
                              }}
                              className="w-full rounded-lg border border-slate-300 bg-slate-50/50 px-3 py-2 text-sm text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
                            />
                          </div>

                          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                            {qItem.options.map((opt, oIdx) => (
                              <div key={oIdx}>
                                <label className="mb-1 block text-xs font-medium text-slate-700">
                                  Lựa chọn {String.fromCharCode(65 + oIdx)}
                                </label>
                                <input
                                  type="text"
                                  value={opt}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setQuizzes((prev) =>
                                      prev.map((q, i) => {
                                        if (i !== qIdx) return q;
                                        const nextOpts: [string, string, string, string] = [
                                          q.options[0],
                                          q.options[1],
                                          q.options[2],
                                          q.options[3],
                                        ];
                                        nextOpts[oIdx] = val;
                                        return { ...q, options: nextOpts };
                                      })
                                    );
                                  }}
                                  className="w-full rounded-lg border border-slate-300 bg-slate-50/50 px-2.5 py-1.5 text-sm text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
                                />
                              </div>
                            ))}
                          </div>

                          <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1.4fr]">
                            <div>
                              <div className="mb-1.5 text-xs font-medium text-slate-700">
                                Đáp án đúng cho câu {qIdx + 1}:
                              </div>
                              <div className="flex flex-wrap gap-3">
                                {[0, 1, 2, 3].map((oIdx) => (
                                  <label
                                    key={oIdx}
                                    className="flex cursor-pointer items-center gap-1.5 text-sm text-slate-700"
                                  >
                                    <input
                                      type="radio"
                                      name={`q_ans_${qIdx}`}
                                      checked={qItem.answer === oIdx}
                                      onChange={() =>
                                        setQuizzes((prev) =>
                                          prev.map((q, i) =>
                                            i === qIdx ? { ...q, answer: oIdx } : q
                                          )
                                        )
                                      }
                                      className="h-4 w-4 accent-red-500"
                                    />
                                    <span>{String.fromCharCode(65 + oIdx)}</span>
                                  </label>
                                ))}
                              </div>
                            </div>

                            <div>
                              <label className="mb-1 block text-xs font-medium text-slate-700">
                                Giải thích ngắn gọn (tùy chọn — hiển thị trong file Word &amp; phản hồi SCORM)
                              </label>
                              <input
                                type="text"
                                value={qItem.explanation || ""}
                                placeholder="Nhập giải thích đáp án đúng..."
                                onChange={(e) => {
                                  const val = e.target.value;
                                  setQuizzes((prev) =>
                                    prev.map((q, i) =>
                                      i === qIdx ? { ...q, explanation: val } : q
                                    )
                                  );
                                }}
                                className="w-full rounded-lg border border-slate-300 bg-slate-50/50 px-3 py-1.5 text-sm text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
                              />
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <hr className="border-slate-200" />

              {/* Export SCORM 2004 */}
              <div className="space-y-3">
                <button
                  type="button"
                  disabled={exportLoading}
                  onClick={() => void handleExportScorm()}
                  className="inline-flex items-center justify-center rounded-lg bg-red-500 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-red-600 disabled:cursor-not-allowed disabled:opacity-65"
                >
                  🚀 Đóng gói &amp; Xuất tệp SCORM 2004 (.zip)
                </button>

                {exportLoading && (
                  <div className="space-y-1">
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className="h-full bg-blue-600 transition-all"
                        style={{ width: `${Math.round(exportProgress * 100)}%` }}
                      />
                    </div>
                    <div className="text-sm text-slate-600">{exportStatus}</div>
                  </div>
                )}

                {!exportLoading && exportStatus && (
                  <div
                    className={`rounded-lg border px-4 py-2.5 text-sm ${
                      exportKind === "success"
                        ? "border-green-200 bg-green-50 text-green-800"
                        : exportKind === "warning"
                        ? "border-amber-200 bg-amber-50 text-amber-900"
                        : exportKind === "error"
                        ? "border-red-200 bg-red-50 text-red-800"
                        : "border-blue-200 bg-blue-50 text-blue-800"
                    }`}
                  >
                    {exportStatus}
                  </div>
                )}

                {exportDetailErrors.length > 0 && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
                    <div className="font-semibold">Các trang bị lỗi âm thanh khi đóng gói:</div>
                    <ul className="mt-1 list-disc pl-5">
                      {exportDetailErrors.map((err, i) => (
                        <li key={i}>{err}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {exportWarnings.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
                    <ul className="list-disc pl-5">
                      {exportWarnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {scormZipBlob && (
                  <div>
                    <button
                      type="button"
                      onClick={() => triggerDownload(scormZipBlob, "SCORM_2004_Lesson.zip")}
                      className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-800 shadow-2xs transition hover:bg-slate-50"
                    >
                      ⬇️ Tải xuống gói SCORM 2004 (.zip)
                    </button>
                  </div>
                )}
              </div>
            </>
          )}

          {/* Footer */}
          <footer className="mt-6 border-t border-slate-200 px-4 py-3 text-center text-[0.82rem] leading-snug text-slate-500">
            © 2026 <strong>Tạo gói SCORM 2004 AI Bro</strong> • Hỗ trợ chuyển đổi bài giảng PDF,
            tạo thuyết minh AI &amp; đóng gói chuẩn SCORM 2004 (Phiên bản 3).
            <br />
            Lưu ý: Người dùng tự chịu trách nhiệm về bản quyền nội dung tài liệu tải lên và bảo mật
            hệ thống.
          </footer>
        </div>
      </main>
    </div>
  );
}
