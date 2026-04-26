export type ExerciseRef = { id: number; updated_at: string };

type Kind = 'ta_office_hours' | 'pair_coding';

const STORAGE_KEYS: Record<Kind, string> = {
  ta_office_hours: 'aibil:sessions:ta_office_hours',
  pair_coding: 'aibil:sessions:pair_coding',
};

const PREFIXES: Record<Kind, string> = {
  ta_office_hours: 'office_hours',
  pair_coding: 'pair',
};

const SUPERVISOR_KEY = 'aibil:supervisor:conv_id';
const PERSONA_SESSIONS_KEY = 'aibil:sessions:persona';
const PAIR_SESSIONS_KEY = 'aibil:sessions:pair_mode';

function randomSuffix(): string {
  return Math.random().toString(36).slice(2, 9);
}

function exerciseKey(exercise: ExerciseRef): string {
  return `${exercise.id}_${exercise.updated_at}`;
}

function loadMap(kind: Kind): Record<string, string> {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS[kind]);
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function saveMap(kind: Kind, map: Record<string, string>): void {
  try {
    localStorage.setItem(STORAGE_KEYS[kind], JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export function getOrCreateConvId(kind: Kind, exercise: ExerciseRef): string {
  const map = loadMap(kind);
  const key = exerciseKey(exercise);
  if (map[key]) return map[key];
  const id = `${PREFIXES[kind]}-${randomSuffix()}`;
  map[key] = id;
  saveMap(kind, map);
  return id;
}

export function freshConvId(kind: Kind, exercise: ExerciseRef): string {
  const map = loadMap(kind);
  const key = exerciseKey(exercise);
  const id = `${PREFIXES[kind]}-${randomSuffix()}`;
  map[key] = id;
  saveMap(kind, map);
  return id;
}

export function exerciseWasUpdatedSinceLastSession(kind: Kind, exercise: ExerciseRef): boolean {
  const map = loadMap(kind);
  const currentKey = exerciseKey(exercise);
  // Check if any stored key matches this exercise.id but a different updated_at
  return Object.keys(map).some((k) => {
    const [storedId] = k.split('_');
    return storedId === String(exercise.id) && k !== currentKey;
  });
}

const SUPERVISOR_STANDALONE_KEY_PREFIX = 'aibil:supervisor_standalone';

export function getSupervisorStandaloneConvId(index: number): string {
  const storageKey = `${SUPERVISOR_STANDALONE_KEY_PREFIX}:${index}:conv_id`;
  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) return existing;
  } catch {
    return `supervisor-standalone-${randomSuffix()}`;
  }
  const next = `supervisor-standalone-${randomSuffix()}`;
  try {
    localStorage.setItem(storageKey, next);
  } catch { /* storage unavailable */ }
  return next;
}

export function freshSupervisorStandaloneConvId(index: number): string {
  const storageKey = `${SUPERVISOR_STANDALONE_KEY_PREFIX}:${index}:conv_id`;
  const next = `supervisor-standalone-${randomSuffix()}`;
  try {
    localStorage.setItem(storageKey, next);
  } catch { /* storage unavailable */ }
  return next;
}

// ---------------------------------------------------------------------------
// Per-persona (TA office hours): one conv_id per exercise × topic × version
// ---------------------------------------------------------------------------

function personaKey(exerciseId: number, topicIndex: number, updatedAt: string): string {
  return `${exerciseId}_${topicIndex}_${updatedAt}`;
}

function loadPersonaMap(): Record<string, string> {
  try {
    const raw = localStorage.getItem(PERSONA_SESSIONS_KEY);
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function savePersonaMap(map: Record<string, string>): void {
  try {
    localStorage.setItem(PERSONA_SESSIONS_KEY, JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export function getOrCreateConvIdForPersona(exerciseId: number, topicIndex: number, updatedAt: string): string {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicIndex, updatedAt);
  if (map[key]) return map[key];
  const id = `office_hours_${exerciseId}_${topicIndex}-${randomSuffix()}`;
  map[key] = id;
  savePersonaMap(map);
  return id;
}

export function freshConvIdForPersona(exerciseId: number, topicIndex: number, updatedAt: string): string {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicIndex, updatedAt);
  const id = `office_hours_${exerciseId}_${topicIndex}-${randomSuffix()}`;
  map[key] = id;
  savePersonaMap(map);
  return id;
}

// ---------------------------------------------------------------------------
// Per-mode (pair coding): one conv_id per exercise × mode × version
// ---------------------------------------------------------------------------

function pairKey(exerciseId: number, mode: string, updatedAt: string): string {
  return `${exerciseId}_${mode}_${updatedAt}`;
}

function loadPairMap(): Record<string, string> {
  try {
    const raw = localStorage.getItem(PAIR_SESSIONS_KEY);
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function savePairMap(map: Record<string, string>): void {
  try {
    localStorage.setItem(PAIR_SESSIONS_KEY, JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export function getOrCreateConvIdForPair(exerciseId: number, mode: string, updatedAt: string): string {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode, updatedAt);
  if (map[key]) return map[key];
  const id = `pair_${exerciseId}_${mode}-${randomSuffix()}`;
  map[key] = id;
  savePairMap(map);
  return id;
}

export function freshConvIdForPair(exerciseId: number, mode: string, updatedAt: string): string {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode, updatedAt);
  const id = `pair_${exerciseId}_${mode}-${randomSuffix()}`;
  map[key] = id;
  savePairMap(map);
  return id;
}

export function getSupervisorConvId(): string {
  try {
    const existing = localStorage.getItem(SUPERVISOR_KEY);
    if (existing) return existing;
  } catch {
    return `supervisor-${randomSuffix()}`;
  }
  const next = `supervisor-${randomSuffix()}`;
  try {
    localStorage.setItem(SUPERVISOR_KEY, next);
  } catch { /* storage unavailable */ }
  return next;
}
