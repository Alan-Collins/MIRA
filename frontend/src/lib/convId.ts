const MAIN_KEY = 'aibil:main:conv_id';
const SUPERVISOR_KEY = 'aibil:supervisor:conv_id';
const PAIR_KEY = 'aibil:pair:conv_id';

function randomSuffix(): string {
  return Math.random().toString(36).slice(2, 9);
}

function getOrCreate(key: string, prefix: string): string {
  try {
    const existing = localStorage.getItem(key);
    if (existing) return existing;
  } catch {
    return `${prefix}-${randomSuffix()}`;
  }
  const next = `${prefix}-${randomSuffix()}`;
  try {
    localStorage.setItem(key, next);
  } catch { /* storage unavailable — still return the id */ }
  return next;
}

export function getMainConvId(): string {
  return getOrCreate(MAIN_KEY, 'main');
}

export function getSupervisorConvId(): string {
  return getOrCreate(SUPERVISOR_KEY, 'supervisor');
}

export function getPairConvId(): string {
  return getOrCreate(PAIR_KEY, 'pair');
}
