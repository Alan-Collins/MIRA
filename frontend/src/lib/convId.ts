import { getToken, getUsername } from './auth';

export type ExerciseRef = { id: number };

type Kind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' | 'ai_assisted_dev';

function userKey(base: string): string {
  const u = getUsername();
  return u ? `${base}:${u}` : base;
}

const STORAGE_KEYS: Record<Kind, string> = {
  ta_office_hours: 'mira:sessions:ta_office_hours',
  pair_coding: 'mira:sessions:pair_coding',
  broken_code: 'mira:sessions:broken_code',
  predict_run: 'mira:sessions:predict_run',
  ai_assisted_dev: 'mira:sessions:ai_assisted_dev',
};

const PERSONA_SESSIONS_KEY = 'mira:sessions:persona';
const PAIR_SESSIONS_KEY = 'mira:sessions:pair_mode';
const MENTOR_POPUP_MAP_KEY = 'mira:sessions:mentor_popup';
const MENTOR_POPUP_LRU_LIMIT = 50;

type MentorPopupMap = {
  entries: Array<{ parentConvId: string; popupConvId: string }>;
};

// Keyed on the exercise alone. It used to include `updated_at`, which meant any
// save — a typo fix included — minted a fresh conversation and left the
// student's own work unreachable. Editing a live exercise now keeps its
// sessions (see `edit_impact.py`), and a session the manager *does* end is
// archived server-side, so the key no longer needs to encode a version.
function exerciseKey(exercise: ExerciseRef): string {
  return String(exercise.id);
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

type ConvKind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' | 'ai_assisted_dev' | 'mentor_standalone' | 'mentor' | 'playground';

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

/** Create a fresh test-out (assessor) conversation bound to one objective. */
export async function createTestoutConvId(objectiveId: number): Promise<string> {
  const token = getToken();
  const resp = await fetch('/conversations', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ kind: 'testout', testout_objective_id: objectiveId }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to create test-out conversation: ${resp.status}`);
  }
  const data = await resp.json() as { conv_id: string };
  return data.conv_id;
}

// ---------------------------------------------------------------------------
// Code playground (manager-only scratch runner): one conv_id per user, reused
// across visits so a reload returns to the same session. `fresh` starts over.
// ---------------------------------------------------------------------------

const PLAYGROUND_CONV_ID_KEY = 'mira:playground:conv_id';

export async function getOrCreatePlaygroundConvId(): Promise<string> {
  const storageKey = userKey(PLAYGROUND_CONV_ID_KEY);
  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) return existing;
  } catch {
    return createConversation('playground');
  }
  const next = await createConversation('playground');
  try {
    localStorage.setItem(storageKey, next);
  } catch { /* storage unavailable */ }
  return next;
}

export async function freshPlaygroundConvId(): Promise<string> {
  const storageKey = userKey(PLAYGROUND_CONV_ID_KEY);
  const next = await createConversation('playground');
  try {
    localStorage.setItem(storageKey, next);
  } catch { /* storage unavailable */ }
  return next;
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

/** Read-only lookup of the stored conv_id for an exercise; never creates one. */
export function peekConvId(kind: Kind, exercise: ExerciseRef): string | null {
  return loadMap(kind)[exerciseKey(exercise)] ?? null;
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
// Per-persona (TA office hours): one conv_id per exercise × topic
//
// Keyed on the topic's **uid**, never its position: reordering the topic list
// in the authoring form used to hand every session to a different topic.
// ---------------------------------------------------------------------------

function personaKey(exerciseId: number, topicUid: string): string {
  return `${exerciseId}_${topicUid}`;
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

export async function getOrCreateConvIdForPersona(exerciseId: number, topicUid: string): Promise<string> {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicUid);
  if (map[key]) return map[key];
  const id = await createConversation('ta_office_hours');
  map[key] = id;
  savePersonaMap(map);
  return id;
}

export function peekConvIdForPersona(exerciseId: number, topicUid: string): string | null {
  const map = loadPersonaMap();
  return map[personaKey(exerciseId, topicUid)] ?? null;
}

export async function freshConvIdForPersona(exerciseId: number, topicUid: string): Promise<string> {
  const map = loadPersonaMap();
  const key = personaKey(exerciseId, topicUid);
  const id = await createConversation('ta_office_hours');
  map[key] = id;
  savePersonaMap(map);
  return id;
}

// ---------------------------------------------------------------------------
// Per-mode (pair coding): one conv_id per exercise × mode
// ---------------------------------------------------------------------------

function pairKey(exerciseId: number, mode: string): string {
  return `${exerciseId}_${mode}`;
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

export async function getOrCreateConvIdForPair(exerciseId: number, mode: string): Promise<string> {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode);
  if (map[key]) return map[key];
  const id = await createConversation('pair_coding');
  map[key] = id;
  savePairMap(map);
  return id;
}

export function peekConvIdForPair(exerciseId: number, mode: string): string | null {
  const map = loadPairMap();
  return map[pairKey(exerciseId, mode)] ?? null;
}

export async function freshConvIdForPair(exerciseId: number, mode: string): Promise<string> {
  const map = loadPairMap();
  const key = pairKey(exerciseId, mode);
  const id = await createConversation('pair_coding');
  map[key] = id;
  savePairMap(map);
  return id;
}

// ---------------------------------------------------------------------------
// Popup mentor: one conv_id per parent session, capped by LRU.
// ---------------------------------------------------------------------------

function loadMentorPopupMap(): MentorPopupMap {
  try {
    const raw = localStorage.getItem(userKey(MENTOR_POPUP_MAP_KEY));
    if (raw) {
      const parsed = JSON.parse(raw) as MentorPopupMap;
      if (Array.isArray(parsed.entries)) return parsed;
    }
  } catch { /* ignore */ }
  return { entries: [] };
}

function saveMentorPopupMap(map: MentorPopupMap): void {
  while (map.entries.length > MENTOR_POPUP_LRU_LIMIT) {
    map.entries.shift();
  }
  try {
    localStorage.setItem(userKey(MENTOR_POPUP_MAP_KEY), JSON.stringify(map));
  } catch { /* storage unavailable */ }
}

export async function getOrCreateMentorConvIdForParent(parentConvId: string): Promise<string> {
  const map = loadMentorPopupMap();
  const existing = map.entries.find((entry) => entry.parentConvId === parentConvId);
  if (existing) {
    map.entries = map.entries.filter((entry) => entry.parentConvId !== parentConvId);
    map.entries.push(existing);
    saveMentorPopupMap(map);
    return existing.popupConvId;
  }

  const popupConvId = await createConversation('mentor', parentConvId);
  map.entries.push({ parentConvId, popupConvId });
  saveMentorPopupMap(map);
  return popupConvId;
}
