export type SupportedLocale = 'en' | 'mr' | 'hi';

export type VoiceLanguageCode = 'mr-IN' | 'hi-IN' | 'en-IN';

export type ClassroomState =
  | 'idle'
  | 'connecting'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'interrupted'
  | 'reconnecting'
  | 'permission-denied'
  | 'error';

export type StemSubjectId = 'mathematics' | 'physics' | 'computer-science' | 'chemistry';

export interface StemTopicPreset {
  id: string;
  subject: StemSubjectId;
  title: string;
  sampleQuestionMr: string;
  sampleQuestionHi: string;
  keyterms: string[];
  starterPrompt: string;
}

export interface TranscriptEntry {
  id: string;
  turnId: number;
  speaker: 'student' | 'tutor';
  text: string;
  isFinal: boolean;
  cancelled?: boolean;
  spokenDelivered?: boolean;
  timestampMs: number;
  language?: string;
}

export type SmartboardEventKind = 'formula' | 'code' | 'definition' | 'diagram';

export interface DiagramPrimitive {
  kind: 'axes' | 'vector' | 'circle' | 'node' | 'edge' | 'curve' | 'resistor' | 'label';
  x1?: number;
  y1?: number;
  x2?: number;
  y2?: number;
  r?: number;
  color?: string;
  label?: string;
  points?: string;
}

export interface SmartboardItem {
  id: string;
  turnId: number;
  segmentIndex: number;
  kind: SmartboardEventKind;
  title: string;
  latex?: string;
  code?: string;
  language?: string;
  definition?: string;
  formulaNote?: string;
  diagramTitle?: string;
  diagramPrimitives?: DiagramPrimitive[];
  spokenVisible: boolean;
  cancelled?: boolean;
  createdAtMs: number;
}

export interface StageTimingMetrics {
  turnId: number;
  vadSpeechEndServerMs?: number;
  sttFinalMs?: number;
  llmFirstTokenMs?: number;
  ttsFirstFrameMs?: number;
  serverTtfaMs?: number;
  browserAudibleTtfaMs?: number;
  bargeInCutoffMs?: number;
  staleAudioDropped?: number;
  falseInterruption?: boolean;
  language?: string;
}

export interface TelemetrySnapshot {
  connectionHealth: 'disconnected' | 'connected' | 'degraded' | 'reconnecting';
  vadState: 'silence' | 'speech' | 'barge-in';
  vadProvider?: string;
  noiseCancellation?: string;
  noiseCancellationEnabled?: boolean;
  denoiserAvgFrameMs?: number | null;
  activeLanguage: VoiceLanguageCode;
  partialTranscript: string;
  activeTurnId: number;
  keytermsCount: number;
  keytermsProviderMode: 'saaras-v4-native' | 'session-fallback';
  sampleCount: number;
  serverTtfaP50Ms: number | null;
  serverTtfaP95Ms: number | null;
  browserTtfaP50Ms: number | null;
  browserTtfaP95Ms: number | null;
  bargeInCutoffP50Ms: number | null;
  staleAudioEvents: number;
  falseInterruptions: number;
  lastError: string | null;
  recentTurns: StageTimingMetrics[];
}

export interface EvalUtteranceResult {
  id: string;
  language: VoiceLanguageCode;
  transcriptReference: string;
  embeddedTerms: string[];
  baselineRecognized: string;
  keytermsRecognized: string;
  baselineTermRecall: number;
  keytermsTermRecall: number;
  ttfaMs: number | null;
  bargeInCutoffMs: number | null;
  staleAudioChunks: number;
  snrDb: number;
  passed: boolean;
  failureReason: string | null;
}

export interface EvalRunSummary {
  runId: string;
  noiseCancellation?: string;
  seed: number;
  datasetSource: string;
  datasetLicense: string;
  snrDb: number;
  utteranceCount: number;
  embeddedTermCount: number;
  baselineTermRecallPct: number;
  keytermsTermRecallPct: number;
  termRecallDeltaPct: number;
  ttfaP50Ms: number | null;
  ttfaP95Ms: number | null;
  noiseAttenP50Db?: number | null;
  denoiserP50Ms?: number | null;
  vadDetectionRatePct?: number;
  bargeInP50Ms: number | null;
  staleAudioTotal: number;
  reconnectRecovered: boolean;
  noisyRoomPassed: boolean;
  completedAtIso: string;
  results: EvalUtteranceResult[];
  reportMarkdown: string;
}

export interface AuthUserProfile {
  uid: string;
  displayName: string;
  email: string | null;
  photoURL: string | null;
  isGuest: boolean;
  idToken: string | null;
}
