import { useMemo, useRef, useState } from 'react';
import {
    Select, SelectOption, SelectList, MenuToggle, TextInputGroup,
    TextInputGroupMain, TextInputGroupUtilities, Button,
} from '@patternfly/react-core';
import { TimesIcon } from '@patternfly/react-icons';
import type { ActionTypeDescriptor } from '../../types/spi.ts';
import { changedActionType, CUSTOM_ACTION_TYPE_PREFIX, filterActionTypeOptions } from '../../utils/actionTypeFilter.ts';

/** Owns action-menu filtering, custom values, clear/open state and focus restoration. */
export function ActionTypeSelect({ value, actionTypes, loading, disabled = false, onSelect, onClear }: {
    value: string;
    /** Disables the toggle entirely (e.g. when the editor is read-only). */
    disabled?: boolean;
    actionTypes: ActionTypeDescriptor[];
    loading: boolean;
    /** Called only when the chosen type differs from `value`. */
    onSelect: (value: string) => void;
    /** Called only when there is a type to clear. */
    onClear: () => void;
}) {
    const [isOpen, setIsOpen] = useState(false);
    const [filterText, setFilterText] = useState('');
    const textInputRef = useRef<HTMLInputElement>(null);
    const displayValue = useMemo(() => {
        const match = actionTypes.find(action => action.value === value);
        return match ? match.label : value;
    }, [value, actionTypes]);
    const inputValue = isOpen ? filterText : displayValue;
    const { filterEnabled, options: filteredOptions } = useMemo(
        () => filterActionTypeOptions(actionTypes, filterText), [filterText, actionTypes]);
    const isCustom = isOpen && filterText && !actionTypes.some(action => action.value === filterText
        || action.label.toLowerCase() === filterText.toLowerCase());

    const onInputChange = (_event: React.FormEvent<HTMLInputElement>, text: string) => {
        setFilterText(text);
        if (!isOpen) setIsOpen(true);
    };
    const onOptionSelect = (_event: React.MouseEvent | undefined, option: string | number | undefined) => {
        const selected = changedActionType(String(option), value);
        if (selected !== undefined) onSelect(selected);
        setFilterText('');
        setIsOpen(false);
        textInputRef.current?.focus();
    };
    const handleClear = () => {
        setFilterText('');
        if (value) onClear();
        textInputRef.current?.focus();
    };
    const handleOpenChange = (open: boolean) => {
        setIsOpen(open);
        if (open) setFilterText('');
    };
    const toggle = (toggleRef: React.Ref<HTMLButtonElement>) => (
        <MenuToggle ref={toggleRef} variant="typeahead"
            onClick={() => { handleOpenChange(!isOpen); textInputRef.current?.focus(); }}
            isExpanded={isOpen} isDisabled={loading || disabled} isFullWidth>
            <TextInputGroup isPlain>
                <TextInputGroupMain value={inputValue} onClick={() => { if (!isOpen) setIsOpen(true); }}
                    onChange={onInputChange} innerRef={textInputRef}
                    placeholder={loading ? 'Loading...' : filterEnabled ? 'Filter action types...' : 'Select or type an action type'}
                    autoComplete="off" />
                {(value || inputValue) && !disabled && <TextInputGroupUtilities>
                    <Button variant="plain" onClick={handleClear} aria-label="Clear action type"><TimesIcon /></Button>
                </TextInputGroupUtilities>}
            </TextInputGroup>
        </MenuToggle>
    );
    return (
        <Select isOpen={isOpen} selected={value} onSelect={onOptionSelect} onOpenChange={handleOpenChange}
            toggle={toggle} shouldFocusFirstItemOnOpen={false}>
            <SelectList>
                {filteredOptions.map(action => (
                    <SelectOption key={action.value} value={action.value} description={action.description}
                        icon={action.icon}>
                        {action.label}
                    </SelectOption>
                ))}
                {isCustom && <SelectOption value={`${CUSTOM_ACTION_TYPE_PREFIX}${inputValue}`}>
                    {`Use custom type "${inputValue}"`}
                </SelectOption>}
                {filteredOptions.length === 0 && !isCustom && <SelectOption isDisabled>
                    {filterEnabled ? 'No matching action types' : 'No results found'}
                </SelectOption>}
            </SelectList>
        </Select>
    );
}
