import type { ReactNode } from 'react';
import { inputValueText } from '../../utils/mapInputs.ts';

/** Shows a wrongly shaped config value as read-only JSON, so it is kept until the author removes it. */
export function MalformedValue({ value, expected, onRemove }: {
    value: unknown;
    /** What the value should have been, e.g. "a list". */
    expected: string;
    onRemove: () => void;
}) {
    return (
        <div className="properties-panel__input-item">
            <div className="properties-panel__input-row">
                <input type="text" readOnly aria-label="Malformed value" className="properties-panel__input-invalid"
                    value={inputValueText(value)} />
                <button className="properties-panel__match-remove" title="Remove malformed value"
                    onClick={onRemove}>&times;</button>
            </div>
            <div className="properties-panel__input-warning">Expected {expected}. Remove this value to replace it.</div>
        </div>
    );
}

/**
 * Container for an editor of a list or map. When the whole value has the wrong shape it shows that value
 * instead, because adding to or editing it would silently discard what is there.
 */
export function ShapedField({ value, isValid, expected, onRemove, className, children }: {
    value: unknown;
    isValid: (value: unknown) => boolean;
    expected: string;
    onRemove: () => void;
    className?: string;
    children: ReactNode;
}) {
    return (
        <div className={className}>
            {value == null || isValid(value) ? children
                : <MalformedValue value={value} expected={expected} onRemove={onRemove} />}
        </div>
    );
}
