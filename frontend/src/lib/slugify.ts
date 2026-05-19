/**
 * Convert a human title to a URL-safe slug.
 *
 * Lowercase, dashes for runs of non-alphanumerics, diacritics stripped, collapsed,
 * trimmed. Empty input or input with no alphanumeric characters returns "".
 */
export function slugify(input: string): string {
  return input
    .normalize('NFKD')
    .replace(/\p{M}+/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}
