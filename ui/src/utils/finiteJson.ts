import type { JsonValue } from '../types/workflow.ts';

/**
 * Helpers for numbers JSON cannot represent. `JSON.parse` reads a number that is out of range, such as `1e999`,
 * as `Infinity`, which would then be written as `null` and has no canonical form.
 */

/**
 * Lists the paths of the NaN and infinite numbers in a value.
 *
 * @param value the value to search
 * @param path the path of the value itself, may be empty
 * @returns paths such as `config.limits[0].max`
 */
export function nonFinitePaths(value: unknown, path: string): string[] {
    if (typeof value === 'number') return Number.isFinite(value) ? [] : [path];
    if (typeof value !== 'object' || value === null) return [];
    if (Array.isArray(value)) return value.flatMap((item, i) => nonFinitePaths(item, `${path}[${i}]`));
    return Object.entries(value).flatMap(([key, item]) => nonFinitePaths(item, path ? `${path}.${key}` : key));
}

/**
 * Parses JSON text like `JSON.parse`, but refuses numbers that are out of range.
 *
 * @param text the JSON text
 * @returns the parsed value
 * @throws SyntaxError when the text is not JSON or contains such a number
 */
export function parseFiniteJson(text: string): JsonValue {
    const value = JSON.parse(text) as JsonValue;
    const [path] = nonFinitePaths(value, '');
    if (path !== undefined) throw new SyntaxError(`the number ${path ? `at ${path} ` : ''}is too large`);
    return value;
}

/** Parses JSON text typed into a field; text that is not usable JSON (yet) is returned as it is, as a draft. */
export function parseJsonDraft(text: string): JsonValue {
    try {
        return parseFiniteJson(text);
    } catch {
        return text;
    }
}
