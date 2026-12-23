import type { AssigneeSuggestion, AssigneeSuggestionProvider } from '../types/spi.ts';

/**
 * Helpers for editing human-task `assignees`. Every stored entry is an EL expression, so a plain name is
 * stored as a quoted string literal; authors edit the name without seeing the quotes.
 */

/** Reads `config.assignees` defensively: a malformed list or entry is ignored rather than crashing the editor. */
export function assigneeEntries(assignees: unknown): string[] {
  return Array.isArray(assignees) ? assignees.filter((entry): entry is string => typeof entry === 'string') : [];
}

/** Encodes a plain name as a stored entry; an empty name stays a blank entry, which the engine drops. */
export function nameToEntry(name: string): string {
  return name === '' ? '' : `'${name.replace(/[\\']/g, '\\$&')}'`;
}

/**
 * Decodes an entry that is exactly one string literal. Only `\\` and the literal's own quote count as escapes:
 * Jakarta EL rejects any other, so the Java engine would drop the entry although the browser can evaluate it.
 *
 * @param entry the stored entry
 * @return the plain name (empty for a blank entry), or `null` when the entry is any other expression
 */
export function entryToName(entry: string): string | null {
  const text = entry.trim();
  if (text === '') return '';
  const literal = /^'((?:[^'\\]|\\['\\])*)'$/.exec(text) ?? /^"((?:[^"\\]|\\["\\])*)"$/.exec(text);
  return literal ? literal[1].replace(/\\(.)/g, '$1') : null;
}

/** The entry as shown to a reader: a plain name without quotes, or the expression as authored. */
export function assigneeText(entry: string): string {
  return entryToName(entry) || entry;
}

/** Loads a provider's suggestions; a failing provider or malformed item yields none, since free text always works. */
export async function loadAssigneeSuggestions(provider: AssigneeSuggestionProvider | undefined): Promise<AssigneeSuggestion[]> {
  try {
    const suggestions = typeof provider === 'function' ? await provider() : provider;
    return Array.isArray(suggestions) ? suggestions.filter(item => typeof item?.value === 'string') : [];
  } catch {
    return [];
  }
}
