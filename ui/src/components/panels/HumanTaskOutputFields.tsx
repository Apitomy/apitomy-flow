import type { HumanTaskOutput, JsonValue, OutputOption } from '../../types/workflow.ts';
import { parseJsonDraft } from '../../utils/finiteJson.ts';
import { fieldText, objectsOf } from '../../utils/malformed.ts';
import { isObject } from '../../validation/workflowShape.ts';
import { MalformedValue } from './MalformedValue.tsx';

/** Edits select options without discarding host extension fields on existing declarations. */
export function OptionsEditor({ options, onChange }: {
    options: OutputOption[];
    onChange: (options: OutputOption[]) => void;
}) {
    return (
        <div className="properties-panel__output-field">
            <label>Options</label>
            <div className="properties-panel__options-list">
                {options.map((opt, i) => !isObject(opt) ? (
                    <MalformedValue key={i} value={opt} expected="an option"
                        onRemove={() => onChange(options.filter((_, j) => j !== i))} />
                ) : (
                    <div key={i} className="properties-panel__option-row">
                        <input type="text" value={fieldText(opt.label)} placeholder="Label"
                            onChange={(e) => onChange(options.map((o, j) => j === i ? { ...o, label: e.target.value } : o))} />
                        <input type="text" value={fieldText(opt.value)} placeholder="Value"
                            onChange={(e) => onChange(options.map((o, j) => j === i ? { ...o, value: e.target.value } : o))} />
                        <button className="properties-panel__match-remove" title="Remove option"
                            onClick={() => onChange(options.filter((_, j) => j !== i))}>&times;</button>
                    </div>
                ))}
                <button className="properties-panel__match-add"
                    onClick={() => onChange([...options, { label: '', value: '' }])}>+ Add option</button>
            </div>
        </div>
    );
}

/** The declaration fields {@link DefaultValueEditor} reads (human-task outputs and start inputs). */
export type DefaultValueDeclaration = Pick<HumanTaskOutput, 'type' | 'defaultValue' | 'options'> & {
    widget?: string | null;
};

/** Type-aware default value form; invalid object text, including a number too large for JSON, stays editable as a string draft. */
export function DefaultValueEditor({ output, onChange }: {
    output: DefaultValueDeclaration;
    onChange: (value: JsonValue | undefined) => void;
}) {
    const type = output.type ?? 'string';
    if (type === 'boolean') {
        return <label className="properties-panel__input-required">
            <input type="checkbox" checked={output.defaultValue === true}
                onChange={(e) => onChange(e.target.checked ? true : undefined)} />
            Default checked
        </label>;
    }
    if (type === 'number') {
        return <input type="number" value={typeof output.defaultValue === 'number' ? output.defaultValue : ''}
            onChange={(e) => {
                const number = Number(e.target.value);
                // Too large a number would become Infinity: keep the previous value instead.
                if (Number.isFinite(number)) onChange(e.target.value === '' ? undefined : number);
            }} />;
    }
    if (type === 'string' && output.widget === 'select') {
        return <select value={typeof output.defaultValue === 'string' ? output.defaultValue : ''}
            onChange={(e) => onChange(e.target.value || undefined)}>
            <option value="">(none)</option>
            {objectsOf(output.options).map((o, i) => (
                <option key={i} value={fieldText(o.value)}>{fieldText(o.label || o.value)}</option>
            ))}
        </select>;
    }
    if (type === 'object') {
        const text = typeof output.defaultValue === 'string' ? output.defaultValue
            : output.defaultValue != null ? JSON.stringify(output.defaultValue) : '';
        return <textarea rows={2} value={text} placeholder='{ "key": "value" }' onChange={(e) => {
            const raw = e.target.value;
            if (raw === '') { onChange(undefined); return; }
            onChange(parseJsonDraft(raw));
        }} />;
    }
    return <input type="text" value={typeof output.defaultValue === 'string' ? output.defaultValue : ''}
        onChange={(e) => onChange(e.target.value || undefined)} />;
}
