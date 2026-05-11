import { getToken, getUsername } from './auth';

export type ExerciseRef = { id: number; updated_at: string };

type Kind = 'ta_office_hours' | 'pair_coding';

function userKey(base: string): string {
  const u = getUsername();
  return u ? `${base}:${u}` : base;
}

const STORAGE_KEYS: Record<Kind, string> = {
  ta_office_hours: 'mira:sessions:ta_office_hours',
  pair_coding: 'mira:sessions:pair_coding',
};

const SUPERVISOR_KEY = 'mira:mentor:conv_id';
const PERSONA_SESSIONS_KEY = 'mira:sessions:persona';
const PAIR_SESSIONS_KEY = 'mira:sessions:pair_mode';

function exerciseKey(exercise: ExerciseRef): string {
  return `${exercise.id}_${exercise.updated_at}`;
}

function loadMap(kind: Kind): Record<string, string> {
  try {
    const raw = localStorage.getItem(userKey(STORAGE_KEYS[kind]));
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function saveMap(kind: Kind, map: Record<string, string>): void {
  try {
    localStorage.setItem(userKey(STORAGE_KEYS[kind]), JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

// ---------------------------------------------------------------------------
// Server-side conv_id generation
// ---------------------------------------------------------------------------

type ConvKind = 'ta_office_hours' | 'pair_coding' | 'mentor_standalone' | 'mentor';

async function createConversation(kind: ConvKind, parentConvId?: string): Promise<string> {
  const token = getToken();
  const resp = await fetch('/conversations', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ kind, parent_conv_id: parentConvId ?? null }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to create conversation: ${resp.status}`);
  }
  const data = await resp.json() as { conv_id: string };
  return data.conv_id;
}

// ---------------------------------------------------------------------------
// getOrCreateConvId / freshConvId (exercise-level conversation keys)
// ---------------------------------------------------------------------------

export async function getOrCreateConvId(kind: Kind, exercise: ExerciseRef): Promise<string> {
  const map = loadMap(kind);
  const key = exerciseKey(exercise);
  if (map[key]) return map[key];
  const id = await createConversation(kind);
  map[key] = id;
  saveMap(kind, map);
  return id;
}

export async function freshConvId(kind: Kind, exercise: ExerciseRef): Promise<string> {
  const map = loadMap(kind);
  const key = exerciseKey(exercise);
  const id = await createConversation(kind);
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

// ---------------------------------------------------------------------------
// getMentorStandaloneConvId
// ---------------------------------------------------------------------------

const SUPERVISOR_STANDALONE_KEY_PREFIX = 'mira:mentor_standalone';

export async function getMentorStandaloneConvId(index: number): Promise<string> {
  const storageKey = userKey(`${SUPERVISOR_STANDALONE_KEY_PREFIX}:${index}:conv_id`);
  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) return existing;
  } catch {
    return createConversation('mentor_standalone');
  }
  const next = await createConversation('mentor_standalone');
  try {
    localStorage.setItem(storageKey, next);
  } catch { /* storage unavailable */ }
  return next;
}

export async function freshMentorStandaloneConvId(index: number): Promise<string> {
  const storageKey = userKey(`${SUPERVISOR_STANDALONE_KEY_PREFIX}:${index}:conv_id`);
  const next = await createConversation('mentor_standalone');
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
    const raw = localStorage.getItem(userKey(PERSONA_SESSIONS_KEY));
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function savePersonaMap(map: Record<string, string>): void {
  try {
    localStorage.setItem(userKey(PERSONA_SESSIONS_KEY), JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export async function getOrCreateConvIdForPersona(exerciseId: number, topicIndex: number, updatedAt: string): Promise<string> {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicIndex, updatedAt);
  if (map[key]) return map[key];
  const id = await createConversation('ta_office_hours');
  map[key] = id;
  savePersonaMap(map);
  return id;
}

export async function freshConvIdForPersona(exerciseId: number, topicIndex: number, updatedAt: string): Promise<string> {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicIndex, updatedAt);
  const id = await createConversation('ta_office_hours');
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
    const raw = localStorage.getItem(userKey(PAIR_SESSIONS_KEY));
    if (raw) return JSON.parse(raw) as Record<string, string>;
  } catch { /* ignore */ }
  return {};
}

function savePairMap(map: Record<string, string>): void {
  try {
    localStorage.setItem(userKey(PAIR_SESSIONS_KEY), JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export async function getOrCreateConvIdForPair(exerciseId: number, mode: string, updatedAt: string): Promise<string> {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode, updatedAt);
  if (map[key]) return map[key];
  const id = await createConversation('pair_coding');
  map[key] = id;
  savePairMap(map);
  return id;
}

export async function freshConvIdForPair(exerciseId: number, mode: string, updatedAt: string): Promise<string> {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode, updatedAt);
  const id = await createConversation('pair_coding');
  map[key] = id;
  savePairMap(map);
  return id;
}

// ---------------------------------------------------------------------------
// getMentorConvId (popup mentor in TA office hours)
// ---------------------------------------------------------------------------

export async function getMentorConvId(): Promise<string> {
  const key = userKey(SUPERVISOR_KEY);
  try {
    const existing = localStorage.getItem(key);
    if (existing) return existing;
  } catch {
    return createConversation('mentor');
  }
  const next = await createConversation('mentor');
  try {
    localStorage.setItem(key, next);
  } catch { /* storage unavailable */ }
  return next;
}
