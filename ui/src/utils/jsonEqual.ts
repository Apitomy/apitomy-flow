/** Compare JSON values recursively, ignoring object key order and undefined object properties, preserving array order. NaN equals itself. */
export function jsonEqual(before: unknown, after: unknown): boolean {
    if (before === after || Object.is(before, after)) {
        return true;
    }
    if (before === null || after === null || typeof before !== 'object' || typeof after !== 'object') {
        return false;
    }
    if (Array.isArray(before) || Array.isArray(after)) {
        return Array.isArray(before) && Array.isArray(after)
            && before.length === after.length
            && Array.from(before).every((value, index) => jsonEqual(value, after[index]));
    }

    const beforeObject = before as Record<string, unknown>;
    const afterObject = after as Record<string, unknown>;
    const keys = Object.keys(beforeObject).filter((key) => beforeObject[key] !== undefined);
    const afterKeys = Object.keys(afterObject).filter((key) => afterObject[key] !== undefined);
    return keys.length === afterKeys.length
        && keys.every((key) => Object.hasOwn(afterObject, key) && jsonEqual(beforeObject[key], afterObject[key]));
}
