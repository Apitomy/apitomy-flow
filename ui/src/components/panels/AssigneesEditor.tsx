import { useId, useState } from 'react';
import type { AssigneeSuggestion } from '../../types/spi.ts';
import { entryToName, nameToEntry } from '../../utils/assignees.ts';
import { MalformedValue } from './MalformedValue.tsx';

/**
 * Editor for a human-task node's `assignees`. Each row is a plain name (stored as a quoted EL literal) or an
 * EL expression. Rows the author switched to "Expression" stay so even while their text happens to be a
 * literal, so typing `'team-' += context.team` does not flip the row midway. Give it a `key` that changes
 * with the edited node to reset that local state. Malformed entries keep their place until removed.
 */
export function AssigneesEditor({ entries, suggestions = [], onChange }: {
  entries: string[];
  suggestions?: AssigneeSuggestion[];
  onChange: (entries: string[]) => void;
}) {
  const [expressionRows, setExpressionRows] = useState<readonly number[]>([]);
  const listId = useId();
  const update = (i: number, entry: string) => onChange(entries.map((e, j) => (j === i ? entry : e)));

  return (
    <div className="properties-panel__inputs-list">
      {suggestions.length > 0 && (
        <datalist id={listId}>
          {suggestions.map(s => <option key={s.value} value={s.value}>{s.label ?? s.value}</option>)}
        </datalist>
      )}
      {entries.map((entry, i) => {
        const remove = () => {
          setExpressionRows(rows => rows.filter(row => row !== i).map(row => (row > i ? row - 1 : row)));
          onChange(entries.filter((_, j) => j !== i));
        };
        if (typeof entry !== 'string') {
          return <MalformedValue key={i} value={entry} expected="a string" onRemove={remove} />;
        }
        const name = expressionRows.includes(i) ? null : entryToName(entry);
        const isName = name !== null;
        return (
          <div key={i} className="properties-panel__input-row">
            <select
              aria-label={`Assignee ${i + 1} kind`}
              value={isName ? 'name' : 'expression'}
              onChange={(e) => {
                const toName = e.target.value === 'name';
                setExpressionRows(rows => (toName ? rows.filter(row => row !== i) : [...rows, i]));
                // An expression that is not a literal has no name equivalent; keep its text as the name.
                if (toName && entryToName(entry) === null) update(i, nameToEntry(entry));
              }}
            >
              <option value="name">Name</option>
              <option value="expression">Expression</option>
            </select>
            <input
              type="text"
              aria-label={`Assignee ${i + 1}`}
              list={isName && suggestions.length > 0 ? listId : undefined}
              value={isName ? name : entry}
              placeholder={isName ? 'e.g. alice' : 'e.g. context.event.owner'}
              onChange={(e) => update(i, isName ? nameToEntry(e.target.value) : e.target.value)}
            />
            <button
              className="properties-panel__match-remove"
              title="Remove assignee"
              onClick={remove}
            >
              &times;
            </button>
          </div>
        );
      })}
      <button className="properties-panel__match-add" onClick={() => onChange([...entries, ''])}>
        + Add assignee
      </button>
    </div>
  );
}
