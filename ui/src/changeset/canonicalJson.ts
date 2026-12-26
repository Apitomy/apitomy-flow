/**
 * Serializes a JSON-compatible value using RFC 8785 (JSON Canonicalization Scheme).
 *
 * Object keys are sorted by UTF-16 code units (the default `Array.prototype.sort` order), properties whose
 * value is `undefined` are omitted, and numbers/strings use ECMAScript `JSON.stringify` formatting, which is
 * what RFC 8785 mandates.
 *
 * @param value the JSON value to serialize
 * @param allowNonFinite writes NaN and infinite numbers as `NaN`, `Infinity` and `-Infinity` instead of throwing;
 *     the result is then not JSON, so it never equals the text of a valid value
 * @returns the canonical JSON text
 * @throws TypeError for non-finite numbers, unless allowed, or non-JSON values
 */
export function canonicalJson(value: unknown, allowNonFinite = false): string {
    if (value === null) return 'null';
    switch (typeof value) {
        case 'boolean':
            return value ? 'true' : 'false';
        case 'number':
            if (Number.isFinite(value)) return JSON.stringify(value);
            if (allowNonFinite) return String(value);
            throw new TypeError(`Non-finite number ${value} cannot be canonicalized`);
        case 'string':
            return JSON.stringify(value);
        case 'object': {
            if (Array.isArray(value)) {
                return `[${value.map(item => (item === undefined ? 'null' : canonicalJson(item, allowNonFinite))).join(',')}]`;
            }
            const record = value as Record<string, unknown>;
            const keys = Object.keys(record).filter(key => record[key] !== undefined).sort();
            return `{${keys.map(key => `${JSON.stringify(key)}:${canonicalJson(record[key], allowNonFinite)}`).join(',')}}`;
        }
        default:
            throw new TypeError(`Unsupported JSON value of type ${typeof value}`);
    }
}
