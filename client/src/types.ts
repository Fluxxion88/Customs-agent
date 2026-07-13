export interface VersionInfo {
  version: number;
  filename: string;
  timestamp: string;
  change: string;
  size?: number;
  isLatest?: boolean;
}

export interface TaskData {
  task_id: string;
  filename: string;
  status: 'uploaded' | 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled';
  total_rows: number;
  processed_rows: number;
  verified: number;
  flagged: number;
  elapsed_seconds: number;
  code_base: string;
  phase: string;
  error: string;
  logs: string[];
  currentPhase?: string;
  progress_current?: number;
  progress_total?: number;
  _timerStart?: number;
  has_codes?: boolean;
  versions?: VersionInfo[];
  run_id?: number | null;
}

export interface AuditEvent {
  id: string;
  timestamp: string;
  type: 'upload' | 'start' | 'complete' | 'error' | 'cancel' | 'followup' | 'download' | 'phase';
  message: string;
  taskId?: string;
  detail?: string;
}

export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  plan?: Plan;
  isPrerun?: boolean;
}

export interface PlanStep {
  action: string;
  description: string;
  row?: number;
  code?: string;
}

export interface Plan {
  plan_id: string;
  title: string;
  steps: PlanStep[];
  approved?: boolean;
}

export interface ResultRow {
  idx: number;
  product: string;
  code: string;
  status: 'VERIFIED' | 'CONFLICT' | 'unknown';
  comment: string;
  raw: string;
}

export const COUNTRIES = [
  { code: 'LT', flag: '🇱🇹', name: 'Lithuania', base: 'eu', supported: true },
  { code: 'RU', flag: '🇷🇺', name: 'Russia', base: 'ru', supported: true },
  { code: 'US', flag: '🇺🇸', name: 'USA', base: 'us', supported: true },
  { code: 'CN', flag: '🇨🇳', name: 'China', base: 'eu', supported: false },
  { code: 'ES', flag: '🇪🇸', name: 'Spain', base: 'eu', supported: false },
  { code: 'IT', flag: '🇮🇹', name: 'Italy', base: 'eu', supported: false },
  { code: 'DE', flag: '🇩🇪', name: 'Germany', base: 'eu', supported: false },
  { code: 'FR', flag: '🇫🇷', name: 'France', base: 'eu', supported: false },
  { code: 'GB', flag: '🇬🇧', name: 'United Kingdom', base: 'eu', supported: false },
  { code: 'TR', flag: '🇹🇷', name: 'Turkey', base: 'eu', supported: false },
  { code: 'KR', flag: '🇰🇷', name: 'South Korea', base: 'eu', supported: false },
  { code: 'AE', flag: '🇦🇪', name: 'UAE', base: 'eu', supported: false },
  { code: 'PL', flag: '🇵🇱', name: 'Poland', base: 'eu', supported: false },
  { code: 'PT', flag: '🇵🇹', name: 'Portugal', base: 'eu', supported: false },
  { code: 'FI', flag: '🇫🇮', name: 'Finland', base: 'eu', supported: false },
  { code: 'IL', flag: '🇮🇱', name: 'Israel', base: 'eu', supported: false },
  { code: 'VN', flag: '🇻🇳', name: 'Vietnam', base: 'eu', supported: false },
  { code: 'KZ', flag: '🇰🇿', name: 'Kazakhstan', base: 'eu', supported: false },
  { code: 'UZ', flag: '🇺🇿', name: 'Uzbekistan', base: 'eu', supported: false },
  { code: 'BY', flag: '🇧🇾', name: 'Belarus', base: 'eu', supported: false },
  { code: 'AM', flag: '🇦🇲', name: 'Armenia', base: 'eu', supported: false },
  { code: 'AZ', flag: '🇦🇿', name: 'Azerbaijan', base: 'eu', supported: false },
  { code: 'GE', flag: '🇬🇪', name: 'Georgia', base: 'eu', supported: false },
  { code: 'KG', flag: '🇰🇬', name: 'Kyrgyzstan', base: 'eu', supported: false },
  { code: 'LV', flag: '🇱🇻', name: 'Latvia', base: 'eu', supported: false },
] as const;

export const PHASE_RANGES: Record<string, [number, number]> = {
  '1': [0, 30],
  '1.5': [30, 40],
  '2': [40, 50],
  '3': [50, 70],
  '4': [70, 85],
  '4.5': [85, 95],
  '5': [95, 100],
};

export const KB_FILES_EU = [
  { name: 'tnved_active_eu.json', desc: 'EU Combined Nomenclature', size: '9,791 codes' },
  { name: 'classify_eu.txt', desc: 'Classification prompt (EU)', size: '' },
  { name: 'classification_examples.json', desc: 'Examples', size: '' },
];

export const KB_FILES_RU = [
  { name: 'tnved_active.json', desc: 'ТН ВЭД ЕАЭС', size: '13,279 codes' },
  { name: 'classify.txt', desc: 'Classification prompt (RU)', size: '' },
  { name: 'classification_examples.json', desc: 'Examples', size: '' },
];

export const KB_FILES_US = [
  { name: 'hts_us.json', desc: 'US Harmonized Tariff Schedule', size: '22 codes' },
  { name: 'classify_us.txt', desc: 'Classification prompt (US)', size: '' },
  { name: 'classification_examples.json', desc: 'Examples', size: '' },
];

export function getKBFiles(codeBase: string) {
  if (codeBase === 'ru') return KB_FILES_RU;
  if (codeBase === 'us') return KB_FILES_US;
  return KB_FILES_EU;
}
