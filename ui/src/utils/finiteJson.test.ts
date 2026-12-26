import { describe, it, expect } from 'vitest';
import { nonFinitePaths, parseFiniteJson, parseJsonDraft } from './finiteJson.ts';
import { previewValue } from './valuePreview.ts';

describe('non-finite numbers in JSON', () => {
    it('finds them at any depth', () => {
        expect(nonFinitePaths({ a: [1, { b: Infinity }], c: -Infinity, d: 'Infinity', e: null }, 'config'))
            .toEqual(['config.a[1].b', 'config.c']);
        expect(nonFinitePaths(NaN, 'x')).toEqual(['x']);
        expect(nonFinitePaths({ a: 1e308 }, 'x')).toEqual([]);
    });

    it('refuses text whose numbers are out of range', () => {
        expect(parseFiniteJson('{"a":[1e308]}')).toEqual({ a: [1e308] });
        expect(() => parseFiniteJson('{"a":[1,1e999]}')).toThrow('the number at a[1] is too large');
        expect(() => parseFiniteJson('-1e999')).toThrow('the number is too large');
        expect(() => parseFiniteJson('{')).toThrow(SyntaxError);
    });

    it('keeps unusable text as a draft', () => {
        expect(parseJsonDraft('{"a":1}')).toEqual({ a: 1 });
        expect(parseJsonDraft('{"a":1e999}')).toBe('{"a":1e999}');
        expect(parseJsonDraft('{"a":')).toBe('{"a":');
    });

    it('previews such a draft as typed', () => {
        expect(previewValue('{"a":1e999}')).toMatchObject({ full: '{"a":1e999}', isJson: false });
    });
});
