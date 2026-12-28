export type TtsEngine = "gtts" | "edge_auto" | "edge_only";

export type VoiceProfile =
  | "female_std"
  | "female_bright"
  | "male_std"
  | "male_deep";

export type SpeechRate = "-20%" | "-10%" | "+0%" | "+10%" | "+20%";

export type QuizPlacementMode = "end" | "custom" | "every_n";

export interface QuizConfig {
  mode: QuizPlacementMode;
  maxCount: number;
  everyN: number;
}

export interface SlideAudio {
  base64: string;
  ext: string;
  source: string;
  isCustom?: boolean;
  isUpload?: boolean;
}

export interface QuizItem {
  id: string;
  question: string;
  options: [string, string, string, string];
  answer: number;
  explanation?: string;
  enabled: boolean;
  insertAfterSlide?: number | null;
}

export interface RefFileStat {
  name: string;
  chars: number;
  error?: string;
}

export interface SlideData {
  index: number;
  imageDataUrl: string;
  text: string;
  note: string;
  audio?: SlideAudio;
}

export interface AppConfig {
  hasServerApiKey: boolean;
}

export interface ImportedProjectPayload {
  title: string;
  settings: {
    narrationStyle?: string;
    addIntroOutro?: boolean;
    ttsEngine?: TtsEngine;
    voiceProfile?: VoiceProfile;
    speechRate?: SpeechRate;
    imgDpi?: number;
    passPercent?: number;
    requireAudioFinish?: boolean;
  };
  refText?: string;
  refStats?: RefFileStat[];
  slides: SlideData[];
  quizzes: QuizItem[];
  quizConfig: QuizConfig;
}
