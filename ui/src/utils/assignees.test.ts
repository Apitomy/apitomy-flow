import { describe, expect, it } from 'vitest';
import { classifyExpression, resolveExpression } from '../simulation/elEvaluator.ts';
import { assigneeEntries, assigneeText, entryToName, loadAssigneeSuggestions, nameToEntry } from './assignees.ts';

describe('assignee entries', () => {
  it.each(['alice', "o'brien", 'a\\b', 'say "hi"', 'Ann Lee', 'a@b.example'])('round-trips the name %s through a valid literal', name => {
    const entry = nameToEntry(name);
    expect(classifyExpression(entry)).toBe('supported');
    expect(resolveExpression(entry, { context: {} })).toBe(name);
    expect(entryToName(entry)).toBe(name);
  });

  it('keeps an empty name blank', () => {
    expect(nameToEntry('')).toBe('');
    expect(entryToName(' ')).toBe('');
  });

  it('does not treat other expressions as names', () => {
    for (const entry of ['context.owner', 'alice', "'a' += 'b'", "'open", "'a'b'"]) expect(entryToName(entry)).toBeNull();
  });

  it('reads double-quoted literals', () => {
    expect(entryToName('"alice"')).toBe('alice');
    expect(entryToName('"say \\"hi\\""')).toBe('say "hi"');
  });

  it('shows literals with escapes Jakarta EL rejects as expressions', () => {
    for (const entry of [String.raw`'say \"hi\"'`, String.raw`"o\'brien"`, String.raw`'a\nb'`]) expect(entryToName(entry)).toBeNull();
  });

  it('shows names without quotes and expressions as authored', () => {
    expect(["'alice'", 'context.owner', ''].map(assigneeText)).toEqual(['alice', 'context.owner', '']);
  });

  it('ignores malformed configuration', () => {
    expect(assigneeEntries('alice')).toEqual([]);
    expect(assigneeEntries(undefined)).toEqual([]);
    expect(assigneeEntries(["'a'", 4, null])).toEqual(["'a'"]);
  });
});

describe('loadAssigneeSuggestions', () => {
  it('accepts lists, functions and promises', async () => {
    const list = [{ value: 'alice', label: 'Alice' }];
    expect(await loadAssigneeSuggestions(list)).toEqual(list);
    expect(await loadAssigneeSuggestions(async () => list)).toEqual(list);
    expect(await loadAssigneeSuggestions(undefined)).toEqual([]);
  });

  it('skips malformed suggestions', async () => {
    expect(await loadAssigneeSuggestions([null, 'bob', { label: 'No value' }, { value: 'alice' }] as never))
      .toEqual([{ value: 'alice' }]);
  });

  it('yields no suggestions when the provider fails', async () => {
    expect(await loadAssigneeSuggestions(() => Promise.reject(new Error('offline')))).toEqual([]);
    expect(await loadAssigneeSuggestions((() => { throw new Error('sync'); }) as never)).toEqual([]);
  });
});
