import { useId, useState } from 'react';
import { type Node, type Edge } from '@xyflow/react';
import { ActionTypeSelect } from './ActionTypeSelect.tsx';
import { type FlowNodeData } from '../../utils/conversion.ts';
import type { ActionConfig, WorkflowInput } from '../../types/workflow.ts';
import { type EditorSpi } from '../../types/spi.ts';
import { type ActionTypeDescriptor, type AssigneeSuggestion } from '../../types/spi.ts';
import { type ActionTypeCatalog, type CatalogStatus } from '../../hooks/actionTypeCatalogState.ts';
import { isUnresolvedActionType } from '../../utils/unresolvedActionTypes.ts';
import { type HumanTaskOutput, type OutputWidget, type ActionOutputConfig } from '../../types/workflow.ts';
import { type ValidationProblem } from '../../types/validation.ts';
import { inputValueText } from '../../utils/mapInputs.ts';
import { lookbackMode, withLookback, type LookbackMode } from '../../utils/lookback.ts';
import { withCorrelationKeyField } from '../../utils/correlationKey.ts';
import { parseFiniteJson } from '../../utils/finiteJson.ts';
import { fieldText, listOf } from '../../utils/malformed.ts';
import { isObject } from '../../validation/workflowShape.ts';
import { AssigneesEditor } from './AssigneesEditor.tsx';
import { MalformedValue, ShapedField } from './MalformedValue.tsx';
import { MapInputsEditor } from './MapInputsEditor.tsx';
import { DefaultValueEditor, OptionsEditor } from './HumanTaskOutputFields.tsx';
import { evaluateCondition, ElEvaluationError } from '../../simulation/elEvaluator.ts';
import { JsonCodeEditor } from '../common/JsonCodeEditor.tsx';
import './PropertiesPanel.css';

interface PropertiesPanelProps {
  /** The editor's Action Type catalog. */
  actionTypeCatalog?: ActionTypeCatalog;
  /** Names offered for human-task assignees, loaded from `spi.assigneeSuggestions`. */
  assigneeSuggestions?: AssigneeSuggestion[];
  /** Stable logical node identity plus explicit history/import/selection reset token. */
  draftIdentity?: string;
  selectedNode?: Node<FlowNodeData>;
  selectedEdge?: Edge;
  nodeProblems?: ValidationProblem[];
  onNodeChange: (id: string, data: Partial<FlowNodeData>) => void;
  onNodeIdChange: (oldId: string, newId: string) => void;
  onEdgeChange: (id: string, data: Record<string, unknown>) => void;
  spi?: EditorSpi;
  /** A sample context used to seed the inline "Test condition" affordance. */
  sampleContext?: Record<string, unknown>;
  /** Current panel width in pixels. When omitted, the CSS default width is used. */
  width?: number;
  /** Starts a drag-resize when the user presses the panel's resize handle. */
  onResizeStart?: (e: React.MouseEvent) => void;
  /**
   * When true, field values are shown but every control is disabled (via a disabled fieldset) and
   * change callbacks are never invoked. Defaults to false.
   */
  readOnly?: boolean;
  /** Renders without side-panel chrome (border, fixed width, resize handle, header) for use inside a dialog. */
  embedded?: boolean;
}

const ignore = (): void => {};

/**
 * Lists the validation problems for the selected node (errors first) at the top
 * of the properties panel, so the reader can see exactly what is wrong with the
 * node they are editing.
 */
function NodeProblems({ problems }: { problems: ValidationProblem[] }) {
  if (problems.length === 0) return null;
  const sorted = [...problems].sort((a, b) =>
    a.severity === b.severity ? 0 : a.severity === 'error' ? -1 : 1,
  );
  return (
    <div className="properties-panel__problems">
      <ul className="properties-panel__problems-list">
        {sorted.map((p, i) => (
          <li key={`${p.code}-${i}`} className="properties-panel__problems-item">
            <span className={p.severity === 'error'
              ? 'properties-panel__problems-severity-error'
              : 'properties-panel__problems-severity-warning'}>
              {p.severity === 'error' ? 'E' : 'W'}
            </span>
            <span className="properties-panel__problems-body">
              <span className="properties-panel__problems-message">{p.message}</span>
              <span className="properties-panel__problems-code">{p.code}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const OUTPUT_WIDGETS: OutputWidget[] = ['text', 'textarea', 'select'];

/** Timeout duration input of a blocking node, with a reminder to connect the timeout port once it is set. */
function TimeoutField({ timeout: authoredTimeout, elapsedHint, onChange }: {
  timeout: string | null | undefined;
  /** When the timeout path is taken, e.g. "when no event arrives in time". */
  elapsedHint: string;
  onChange: (timeout: string | undefined) => void;
}) {
  const id = useId(); // unique when several editors on a page show the same node
  const timeout = fieldText(authoredTimeout);
  return (
    <div className="properties-panel__field">
      <label htmlFor={id}>Timeout (ISO 8601, optional)</label>
      <input
        id={id}
        type="text"
        value={timeout}
        placeholder="e.g. PT1H — leave blank to wait indefinitely"
        onChange={(e) => onChange(e.target.value === '' ? undefined : e.target.value)}
      />
      {timeout && (
        <div className="properties-panel__hint">
          Connect the node&apos;s bottom <em>timeout</em> port to the path taken {elapsedHint}.
        </div>
      )}
    </div>
  );
}

/**
 * Editor for a human-task node's `outputs` — the form fields a person fills in to complete the task.
 * The minimal case (name / type / required) stays inline; label, description, widget, select options
 * and default value live behind a per-output "Advanced" toggle (progressive disclosure) so simple
 * outputs stay uncluttered.
 */
function HumanTaskOutputsEditor({ outputs, onChange }: {
  outputs: HumanTaskOutput[];
  onChange: (outputs: HumanTaskOutput[]) => void;
}) {
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});

  const update = (i: number, patch: Partial<HumanTaskOutput>) =>
    onChange(outputs.map((o, j) => (j === i ? { ...o, ...patch } : o)));

  return (
    <>
      {outputs.map((output, i) => {
        if (!isObject(output)) {
          return <MalformedValue key={i} value={output} expected="an output"
            onRemove={() => onChange(outputs.filter((_, j) => j !== i))} />;
        }
        const type = output.type ?? 'string';
        const isOpen = !!expanded[i];
        return (
          <div key={i} className="properties-panel__input-item">
            <div className="properties-panel__input-row">
              <input
                type="text"
                value={fieldText(output.name)}
                placeholder="Name"
                onChange={(e) => update(i, { name: e.target.value })}
              />
              <select
                value={type}
                onChange={(e) => {
                  const newType = e.target.value as HumanTaskOutput['type'];
                  const patch: Partial<HumanTaskOutput> = { type: newType };
                  if (newType !== 'string') {
                    // widget/options only apply to string outputs; clear stale values
                    patch.widget = undefined;
                    patch.options = undefined;
                  }
                  update(i, patch);
                }}
              >
                <option value="string">string</option>
                <option value="number">number</option>
                <option value="boolean">boolean</option>
                <option value="object">object</option>
              </select>
              <button
                className="properties-panel__match-remove"
                title="Remove output"
                onClick={() => onChange(outputs.filter((_, j) => j !== i))}
              >
                &times;
              </button>
            </div>
            <label className="properties-panel__input-required">
              <input
                type="checkbox"
                checked={!!output.required}
                onChange={(e) => update(i, { required: e.target.checked })}
              />
              Required
            </label>
            <button
              type="button"
              className="properties-panel__output-advanced-toggle"
              onClick={() => setExpanded((prev) => ({ ...prev, [i]: !prev[i] }))}
            >
              {isOpen ? '▾' : '▸'} Advanced
            </button>
            {isOpen && (
              <div className="properties-panel__output-advanced">
                <div className="properties-panel__output-field">
                  <label>Label</label>
                  <input
                    type="text"
                    value={fieldText(output.label)}
                    placeholder={fieldText(output.name) || 'Field label'}
                    onChange={(e) => update(i, { label: e.target.value || undefined })}
                  />
                </div>
                <div className="properties-panel__output-field">
                  <label>Description</label>
                  <textarea
                    rows={2}
                    value={fieldText(output.description)}
                    placeholder="Help text shown under the field"
                    onChange={(e) => update(i, { description: e.target.value || undefined })}
                  />
                </div>
                {type === 'string' && (
                  <div className="properties-panel__output-field">
                    <label>Widget</label>
                    <select
                      value={output.widget ?? 'text'}
                      onChange={(e) => update(i, { widget: e.target.value as OutputWidget })}
                    >
                      {OUTPUT_WIDGETS.map((w) => <option key={w} value={w}>{w}</option>)}
                    </select>
                  </div>
                )}
                {type === 'string' && output.widget === 'select' && (
                  <ShapedField value={output.options} isValid={Array.isArray} expected="a list of options"
                    onRemove={() => update(i, { options: undefined })}>
                    <OptionsEditor
                      options={listOf(output.options)}
                      onChange={(options) => update(i, { options })}
                    />
                  </ShapedField>
                )}
                <div className="properties-panel__output-field">
                  <label>Default value</label>
                  <DefaultValueEditor
                    output={output}
                    onChange={(defaultValue) => update(i, { defaultValue })}
                  />
                </div>
                <div className="properties-panel__output-field">
                  <label>Context key</label>
                  <input
                    type="text"
                    value={fieldText(output.contextKey)}
                    placeholder={fieldText(output.name) || 'Defaults to name'}
                    onChange={(e) => update(i, { contextKey: e.target.value || undefined })}
                  />
                  <div className="properties-panel__field-hint">
                    Context key the answer is stored under. Override this to avoid collisions when
                    the same output name is used by more than one node.
                  </div>
                </div>
              </div>
            )}
          </div>
        );
      })}
      <button
        className="properties-panel__match-add"
        onClick={() => onChange([...outputs, { name: '', type: 'string', required: true }])}
      >
        + Add output
      </button>
    </>
  );
}

/** Coordinates selected entity editing; child forms own their local presentation and draft state. */
export function PropertiesPanel(props: PropertiesPanelProps) {
  const { selectedNode, selectedEdge, draftIdentity, nodeProblems = [], sampleContext, width, onResizeStart,
    readOnly = false, embedded = false } = props;
  const onNodeChange = readOnly ? ignore : props.onNodeChange;
  const onNodeIdChange = readOnly ? ignore : props.onNodeIdChange;
  const onEdgeChange = readOnly ? ignore : props.onEdgeChange;
  const catalog = props.actionTypeCatalog ?? { actionTypes: [], status: 'none' as const };
  const actionTypes = catalog.actionTypes;
  const actionTypesLoading = catalog.status === 'loading';

  // Wrap every panel state in a common shell that carries the (optionally
  // drag-resized) width and the resize handle, so the panel behaves the same
  // whether a node, an edge, or nothing is selected.
  const wrap = (children: React.ReactNode) => (
    <div className={`properties-panel${embedded ? ' properties-panel--embedded' : ''}`}
      style={width != null && !embedded ? { width } : undefined}>
      {onResizeStart && !embedded && (
        <div className="properties-panel__resize-handle" onMouseDown={onResizeStart} />
      )}
      {readOnly ? (
        <fieldset className="properties-panel__readonly" disabled aria-readonly="true">{children}</fieldset>
      ) : children}
    </div>
  );

  if (!selectedNode && !selectedEdge) {
    return wrap(
      <div className="properties-panel__empty">
        Select a node or edge to view its properties
      </div>,
    );
  }

  if (selectedNode) {
    // Capture narrowed configs for callbacks; narrowing mutable nested properties is not retained in closures.
    // Lists keep malformed entries at their index, so editing one entry never drops or moves another.
    const startInputs = selectedNode.data.nodeType === 'start' ? listOf(selectedNode.data.config.inputs) : [];
    const eventConfig = selectedNode.data.nodeType === 'receive-event' ? selectedNode.data.config : {};
    const eventMatch = listOf(eventConfig.match);
    const eventOutputs = listOf(eventConfig.outputs);
    const setConfig = (patch: Record<string, unknown>) => onNodeChange(selectedNode.id, {
      config: { ...selectedNode.data.config, ...patch } as FlowNodeData['config'],
    });
    const identity = (
      <>
        <div className="properties-panel__header">
          {fieldText(selectedNode.data.nodeType)} Node
        </div>
        <NodeProblems problems={nodeProblems} />
        <div className="properties-panel__field">
          <label>Node ID</label>
          <input
            type="text"
            value={fieldText(selectedNode.id)}
            onChange={(e) => onNodeIdChange(selectedNode.id, e.target.value)}
          />
        </div>
        <div className="properties-panel__field">
          <label>Name</label>
          <input
            type="text"
            value={selectedNode.data.name}
            onChange={(e) => onNodeChange(selectedNode.id, { name: e.target.value })}
          />
        </div>
      </>
    );
    if (!isObject(selectedNode.data.config)) {
      return wrap(
        <>
          {identity}
          <div className="properties-panel__field">
            <label>Config</label>
            <MalformedValue value={selectedNode.data.config} expected="an object"
              onRemove={() => onNodeChange(selectedNode.id, { config: {} })} />
          </div>
        </>,
      );
    }
    return wrap(
      <>
        {identity}
        {selectedNode.data.nodeType === 'start' && (
          <div className="properties-panel__field">
            <label>Inputs</label>
            <ShapedField className="properties-panel__inputs-list" value={selectedNode.data.config.inputs}
              isValid={Array.isArray} expected="a list of inputs" onRemove={() => setConfig({ inputs: undefined })}>
              {startInputs.map((input, i) => !isObject(input) ? (
                <MalformedValue key={i} value={input} expected="an input"
                  onRemove={() => setConfig({ inputs: startInputs.filter((_, j) => j !== i) })} />
              ) : (
                <div key={i} className="properties-panel__input-item">
                  <div className="properties-panel__input-row">
                    <input
                      type="text"
                      value={fieldText(input.name)}
                      placeholder="Name"
                      onChange={(e) => {
                        const inputs = [...startInputs];
                        inputs[i] = { ...inputs[i], name: e.target.value };
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, inputs },
                        });
                      }}
                    />
                    <select
                      value={input.type ?? 'string'}
                      onChange={(e) => {
                        const inputs = [...startInputs];
                        inputs[i] = { ...inputs[i], type: e.target.value as WorkflowInput['type'] };
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, inputs },
                        });
                      }}
                    >
                      <option value="string">string</option>
                      <option value="number">number</option>
                      <option value="boolean">boolean</option>
                      <option value="object">object</option>
                    </select>
                    <button
                      className="properties-panel__match-remove"
                      title="Remove input"
                      onClick={() => {
                        const inputs = startInputs.filter((_, j) => j !== i);
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, inputs },
                        });
                      }}
                    >
                      &times;
                    </button>
                  </div>
                  <label className="properties-panel__input-required">
                    <input
                      type="checkbox"
                      checked={input.required ?? false}
                      onChange={(e) => {
                        const inputs = [...startInputs];
                        inputs[i] = { ...inputs[i], required: e.target.checked };
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, inputs },
                        });
                      }}
                    />
                    Required
                  </label>
                  <div className="properties-panel__output-field">
                    <label>Default value</label>
                    <DefaultValueEditor
                      output={input}
                      onChange={(defaultValue) => {
                        const inputs = [...startInputs];
                        inputs[i] = { ...inputs[i], defaultValue };
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, inputs },
                        });
                      }}
                    />
                  </div>
                </div>
              ))}
              <button
                className="properties-panel__match-add"
                onClick={() => {
                  const inputs: WorkflowInput[] = [...startInputs, { name: '', type: 'string', required: true }];
                  onNodeChange(selectedNode.id, {
                    config: { ...selectedNode.data.config, inputs },
                  });
                }}
              >
                + Add input
              </button>
            </ShapedField>
          </div>
        )}
        {selectedNode.data.nodeType === 'human-task' && (
          <>
            <div className="properties-panel__field">
              <label htmlFor={`task-title-${selectedNode.id}`}>Title (EL expression)</label>
              <input
                id={`task-title-${selectedNode.id}`}
                type="text"
                value={fieldText(selectedNode.data.config.title)}
                placeholder="e.g. 'Review ' += context.cveId"
                onChange={(e) => onNodeChange(selectedNode.id, {
                  config: { ...selectedNode.data.config, title: e.target.value },
                })}
              />
              <div className="properties-panel__hint">
                Task inbox subject. Join text with <code>+=</code>. Leave blank to use the node name.
              </div>
            </div>
            <div className="properties-panel__field">
              <label>Description</label>
              <textarea
                rows={3}
                value={fieldText(selectedNode.data.config.description)}
                placeholder="Instructions for the person completing this task"
                onChange={(e) => onNodeChange(selectedNode.id, {
                  config: { ...selectedNode.data.config, description: e.target.value },
                })}
              />
            </div>
            <div className="properties-panel__field">
              <label htmlFor={`task-body-${selectedNode.id}`}>Body (markdown template)</label>
              <textarea
                id={`task-body-${selectedNode.id}`}
                rows={6}
                value={fieldText(selectedNode.data.config.body)}
                placeholder={'e.g. ## Review ${context.cveId}\n\nSeverity: **${context.severity}**'}
                onChange={(e) => onNodeChange(selectedNode.id, {
                  config: { ...selectedNode.data.config, body: e.target.value },
                })}
              />
              <div className="properties-panel__hint">
                Rich task content shown to the assignee. Embed EL with <code>{'${...}'}</code>. Leave blank to
                use the description.
              </div>
            </div>
            <div className="properties-panel__field">
              <label>Assignees (optional)</label>
              <ShapedField value={selectedNode.data.config.assignees} isValid={Array.isArray}
                expected="a list of assignees" onRemove={() => setConfig({ assignees: undefined })}>
                <AssigneesEditor
                  key={draftIdentity ?? selectedNode.id}
                  entries={listOf(selectedNode.data.config.assignees)}
                  suggestions={props.assigneeSuggestions}
                  onChange={(assignees) => setConfig({ assignees: assignees.length > 0 ? assignees : undefined })}
                />
              </ShapedField>
              <div className="properties-panel__hint">
                Who should complete the task. Leave empty to use the host&apos;s default.
              </div>
            </div>
            <div className="properties-panel__field">
              <label>Inputs (values to display)</label>
              <ShapedField value={selectedNode.data.config.inputs} isValid={isObject}
                expected="named inputs" onRemove={() => setConfig({ inputs: undefined })}>
                <MapInputsEditor
                  map={selectedNode.data.config.inputs}
                  draftIdentity={draftIdentity ?? selectedNode.id}
                  keyPlaceholder="Label"
                  valuePlaceholder="e.g. context.creditScore"
                  onChange={(inputs) => setConfig({ inputs })}
                />
              </ShapedField>
            </div>
            <div className="properties-panel__field">
              <label>Outputs (form fields for completion)</label>
              <ShapedField className="properties-panel__inputs-list" value={selectedNode.data.config.outputs}
                isValid={Array.isArray} expected="a list of outputs" onRemove={() => setConfig({ outputs: undefined })}>
                <HumanTaskOutputsEditor
                  outputs={listOf(selectedNode.data.config.outputs)}
                  onChange={(outputs) => setConfig({ outputs })}
                />
              </ShapedField>
            </div>
            <TimeoutField
              timeout={selectedNode.data.config.timeout}
              elapsedHint="when nobody completes the task in time"
              onChange={(timeout) => onNodeChange(selectedNode.id, {
                config: { ...selectedNode.data.config, timeout },
              })}
            />
          </>
        )}
        {selectedNode.data.nodeType === 'wait' && (
          <div className="properties-panel__field">
            <label>Duration (ISO 8601)</label>
            <input
              type="text"
              value={fieldText(selectedNode.data.config.duration)}
              placeholder="e.g. PT30M, PT2H, P1D"
              onChange={(e) => onNodeChange(selectedNode.id, {
                config: { ...selectedNode.data.config, duration: e.target.value },
              })}
            />
          </div>
        )}
        {selectedNode.data.nodeType === 'action' && (
          <ActionNodeFields
            readOnly={readOnly}
            draftIdentity={draftIdentity}
            node={selectedNode}
            onNodeChange={onNodeChange}
            actionTypes={actionTypes}
            actionTypesLoading={actionTypesLoading}
            catalogStatus={catalog.status}
            openActionType={props.spi?.openActionType}
          />
        )}
        {selectedNode.data.nodeType === 'receive-event' && (
          <>
            <div className="properties-panel__field">
              <label>Event Type</label>
              <input
                type="text"
                value={fieldText(selectedNode.data.config.eventType)}
                onChange={(e) => onNodeChange(selectedNode.id, {
                  config: { ...selectedNode.data.config, eventType: e.target.value },
                })}
              />
            </div>
            <TimeoutField
              timeout={eventConfig.timeout}
              elapsedHint="when no event arrives in time"
              onChange={(timeout) => onNodeChange(selectedNode.id, {
                config: { ...selectedNode.data.config, timeout },
              })}
            />
            <div className="properties-panel__field">
              <label>Match Expressions (EL)</label>
              <ShapedField className="properties-panel__match-list" value={eventConfig.match}
                isValid={Array.isArray} expected="a list of expressions" onRemove={() => setConfig({ match: undefined })}>
                {eventMatch.map((expr, i) => typeof expr !== 'string' ? (
                  <MalformedValue key={i} value={expr} expected="an expression"
                    onRemove={() => setConfig({ match: eventMatch.filter((_, j) => j !== i) })} />
                ) : (
                  <div key={i} className="properties-panel__match-item">
                    <input
                      type="text"
                      value={expr}
                      placeholder="e.g. event.repo == context.repo"
                      onChange={(e) => {
                        const match = [...eventMatch];
                        match[i] = e.target.value;
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, match },
                        });
                      }}
                    />
                    <button
                      className="properties-panel__match-remove"
                      title="Remove expression"
                      onClick={() => {
                        const match = eventMatch.filter((_, j) => j !== i);
                        onNodeChange(selectedNode.id, {
                          config: { ...selectedNode.data.config, match },
                        });
                      }}
                    >
                      &times;
                    </button>
                  </div>
                ))}
                <button
                  className="properties-panel__match-add"
                  onClick={() => {
                    const match = [...eventMatch, ''];
                    onNodeChange(selectedNode.id, {
                      config: { ...selectedNode.data.config, match },
                    });
                  }}
                >
                  + Add expression
                </button>
              </ShapedField>
            </div>
            <div className="properties-panel__field">
              <label>Lookback</label>
              <select
                aria-label="Lookback"
                value={lookbackMode(eventConfig.lookback)}
                onChange={(e) => onNodeChange(selectedNode.id, {
                  config: withLookback(eventConfig, e.target.value as LookbackMode),
                })}
              >
                <option value="run-start">Since run start (default)</option>
                <option value="none">None (only events after parking)</option>
                <option value="duration">Duration</option>
              </select>
              {lookbackMode(eventConfig.lookback) === 'duration' && (
                <input
                  type="text"
                  aria-label="Lookback duration"
                  value={fieldText(eventConfig.lookback)}
                  placeholder="e.g. PT10M"
                  onChange={(e) => onNodeChange(selectedNode.id, {
                    config: withLookback(eventConfig, 'duration', e.target.value),
                  })}
                />
              )}
            </div>
            <ShapedField value={eventConfig.correlationKey} isValid={isObject} expected="a correlation key"
              onRemove={() => setConfig({ correlationKey: undefined })}>
              <div className="properties-panel__field">
                <label>Correlation Key: Subscription Key (EL, context)</label>
                <input
                  type="text"
                  value={fieldText(eventConfig.correlationKey?.subscriptionKey)}
                  placeholder="e.g. context.orderId"
                  onChange={(e) => onNodeChange(selectedNode.id, {
                    config: withCorrelationKeyField(selectedNode.data.config, 'subscriptionKey', e.target.value),
                  })}
                />
              </div>
              <div className="properties-panel__field">
                <label>Correlation Key: Event Key (EL, event)</label>
                <input
                  type="text"
                  value={fieldText(eventConfig.correlationKey?.eventKey)}
                  placeholder="e.g. event.data.orderId"
                  onChange={(e) => onNodeChange(selectedNode.id, {
                    config: withCorrelationKeyField(selectedNode.data.config, 'eventKey', e.target.value),
                  })}
                />
              </div>
            </ShapedField>
            <div className="properties-panel__field">
              <label>Outputs</label>
              <div className="properties-panel__hint">
                Each output writes the value of an expression over the received <code>event</code> to the
                named context key. With no outputs, nothing is written to the context.
              </div>
              <ShapedField className="properties-panel__inputs-list" value={eventConfig.outputs}
                isValid={Array.isArray} expected="a list of outputs" onRemove={() => setConfig({ outputs: undefined })}>
                {eventOutputs.map((mapping, i) => !isObject(mapping) ? (
                  <MalformedValue key={i} value={mapping} expected="an output"
                    onRemove={() => setConfig({ outputs: eventOutputs.filter((_, j) => j !== i) })} />
                ) : (
                  <div key={i} className="properties-panel__input-item">
                    <div className="properties-panel__input-row">
                      <input
                        type="text"
                        value={fieldText(mapping.contextKey)}
                        placeholder="Name"
                        onChange={(e) => {
                          const outputs = [...eventOutputs];
                          outputs[i] = { ...outputs[i], contextKey: e.target.value };
                          onNodeChange(selectedNode.id, {
                            config: { ...selectedNode.data.config, outputs },
                          });
                        }}
                      />
                      <input
                        type="text"
                        value={fieldText(mapping.expression)}
                        placeholder="e.g. event.payload.id"
                        onChange={(e) => {
                          const outputs = [...eventOutputs];
                          outputs[i] = { ...outputs[i], expression: e.target.value };
                          onNodeChange(selectedNode.id, {
                            config: { ...selectedNode.data.config, outputs },
                          });
                        }}
                      />
                      <button
                        className="properties-panel__match-remove"
                        title="Remove output"
                        onClick={() => {
                          const outputs = eventOutputs.filter((_, j) => j !== i);
                          onNodeChange(selectedNode.id, {
                            config: { ...selectedNode.data.config, outputs },
                          });
                        }}
                      >
                        &times;
                      </button>
                    </div>
                  </div>
                ))}
                <button
                  className="properties-panel__match-add"
                  onClick={() => {
                    const outputs = [
                      ...eventOutputs,
                      { contextKey: '', expression: '' },
                    ];
                    onNodeChange(selectedNode.id, {
                      config: { ...selectedNode.data.config, outputs },
                    });
                  }}
                >
                  + Add output
                </button>
              </ShapedField>
            </div>
          </>
        )}
      </>,
    );
  }

  if (selectedEdge) {
    return wrap(
      <>
        <div className="properties-panel__header">{selectedEdge.data?.isTimeout ? 'Timeout Edge' : 'Edge'}</div>
        {Boolean(selectedEdge.data?.isTimeout) && (
          <div className="properties-panel__hint">
            Followed only when the source node&apos;s timeout elapses; conditions are ignored.
          </div>
        )}
        <div className="properties-panel__field">
          <label>Label</label>
          <input
            type="text"
            value={fieldText(selectedEdge.data?.label)}
            onChange={(e) => onEdgeChange(selectedEdge.id, { label: e.target.value })}
          />
        </div>
        <div className="properties-panel__field">
          <label>Condition (EL expression)</label>
          <textarea
            rows={3}
            value={fieldText(selectedEdge.data?.condition)}
            onChange={(e) => onEdgeChange(selectedEdge.id, { condition: e.target.value })}
          />
          <ConditionTester
            condition={fieldText(selectedEdge.data?.condition)}
            sampleContext={sampleContext}
          />
        </div>
        <div className="properties-panel__field">
          <label>Priority</label>
          <input
            type="number"
            value={fieldText(selectedEdge.data?.priority ?? 0)}
            onChange={(e) => {
              const priority = parseInt(e.target.value) || 0;
              if (Number.isFinite(priority)) onEdgeChange(selectedEdge.id, { priority });
            }}
          />
        </div>
        <div className="properties-panel__field">
          <label>
            <input
              type="checkbox"
              checked={Boolean(selectedEdge.data?.isDefault)}
              onChange={(e) => onEdgeChange(selectedEdge.id, { isDefault: e.target.checked })}
            />
            Default edge (fallback when no conditions match)
          </label>
        </div>
        <div className="properties-panel__field">
          <label>Edge ID</label>
          <input type="text" value={fieldText(selectedEdge.id)} disabled />
        </div>
      </>,
    );
  }

  return null;
}

/**
 * An inline affordance for spot-checking a single edge condition against a pasted/sample context,
 * using the same {@code evaluateCondition} the simulator (and the Java engine) uses. Shows the
 * evaluated boolean or a clear evaluation error, without needing a full simulation run.
 */
function ConditionTester({ condition, sampleContext }: {
  condition: string;
  sampleContext?: Record<string, unknown>;
}) {
  const [open, setOpen] = useState(false);
  const [contextText, setContextText] = useState(() => JSON.stringify(sampleContext ?? {}, null, 2));
  const [result, setResult] = useState<{ value: boolean } | { error: string } | null>(null);

  const evaluate = () => {
    let context: unknown;
    try {
      context = contextText.trim() === '' ? {} : parseFiniteJson(contextText);
    } catch (e) {
      setResult({ error: `Invalid JSON: ${(e as Error).message}` });
      return;
    }
    if (context === null || typeof context !== 'object' || Array.isArray(context)) {
      setResult({ error: 'Context must be a JSON object' });
      return;
    }
    try {
      const value = evaluateCondition(condition, { context: context as Record<string, unknown> });
      setResult({ value });
    } catch (e) {
      const message = e instanceof ElEvaluationError ? e.message : (e as Error).message;
      setResult({ error: message });
    }
  };

  if (!open) {
    return (
      <button className="properties-panel__test-toggle" onClick={() => setOpen(true)}>
        Test condition
      </button>
    );
  }

  return (
    <div className="properties-panel__test">
      <JsonCodeEditor
        value={contextText}
        onChange={setContextText}
        minRows={4}
        ariaLabel="Sample context (JSON)"
      />
      <div className="properties-panel__test-actions">
        <button onClick={evaluate}>Evaluate</button>
        <button onClick={() => { setOpen(false); setResult(null); }}>Close</button>
      </div>
      {result && 'value' in result && (
        <div className={`properties-panel__test-result is-${result.value}`}>
          Result: {String(result.value)}
        </div>
      )}
      {result && 'error' in result && (
        <div className="properties-panel__test-result is-error">{result.error}</div>
      )}
    </div>
  );
}

function ActionNodeFields({ node, onNodeChange, actionTypes, actionTypesLoading, catalogStatus, draftIdentity, readOnly = false, openActionType }: {
  draftIdentity?: string;
  openActionType?: (request: { value: string; resolved: boolean }) => void;
  readOnly?: boolean;
  node: Node<FlowNodeData>;
  onNodeChange: (id: string, data: Partial<FlowNodeData>) => void;
  actionTypes: ActionTypeDescriptor[];
  actionTypesLoading: boolean;
  catalogStatus: CatalogStatus;
}) {
  if (node.data.nodeType !== 'action') return null;
  const config = node.data.config;
  const outputList = listOf(config.outputs);
  const setConfig = (patch: Partial<ActionConfig>) => onNodeChange(node.id, { config: { ...config, ...patch } });
  const rawActionType: unknown = config.actionType;
  const currentActionType = typeof rawActionType === 'string' ? rawActionType : '';
  const descriptor = actionTypes.find(at => at.value === currentActionType);
  const unresolved = isUnresolvedActionType(rawActionType, { actionTypes, status: catalogStatus });
  const hasSpi = actionTypes.length > 0 || actionTypesLoading;
  const requestOpen = () => {
    if (!openActionType) return;
    try {
      openActionType({ value: currentActionType, resolved: !unresolved });
    } catch (error) {
      console.error('openActionType threw', error);
    }
  };

  const onActionTypeSelected = (value: string) => {
    const selected = actionTypes.find(at => at.value === value);
    const inputs: Record<string, string> = {};
    if (selected?.inputs) {
      for (const field of selected.inputs) {
        inputs[field.name] = '';
      }
    }
    const outputs = selected?.outputs?.map(f => ({
      name: f.name,
      type: f.type,
      required: f.required ?? false,
    })) ?? [];

    onNodeChange(node.id, {
      config: {
        ...node.data.config,
        actionType: value,
        inputs,
        outputs,
      },
    });
  };

  return (
    <>
      <div className="properties-panel__field">
        <label>Action Type</label>
        <div className="properties-panel__action-type-row">
          {hasSpi ? (
            <ActionTypeSelect
              value={fieldText(rawActionType)}
              actionTypes={actionTypes}
              loading={actionTypesLoading}
              disabled={readOnly}
              onSelect={(value) => {
                const match = actionTypes.find(at => at.value === value);
                if (match) {
                  onActionTypeSelected(value);
                } else {
                  onNodeChange(node.id, {
                    config: { ...node.data.config, actionType: value },
                  });
                }
              }}
              onClear={() => onActionTypeSelected('')}
            />
          ) : (
            <input
              type="text"
              value={fieldText(rawActionType)}
              onChange={(e) => onNodeChange(node.id, {
                config: { ...node.data.config, actionType: e.target.value },
              })}
            />
          )}
          {openActionType && currentActionType.trim() !== '' && (
            // A role="button" element rather than <button>: the read-only panel wraps everything in a
            // disabled <fieldset>, which would disable a real button, and this one must work read-only.
            <span role="button" tabIndex={0} className="properties-panel__open-action-type"
              onClick={() => requestOpen()}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  requestOpen();
                }
              }}>
              {unresolved ? 'Create…' : 'Open'}
            </span>
          )}
        </div>
        {descriptor?.description && (
          <div className="properties-panel__field-hint">{descriptor.description}</div>
        )}
        {unresolved && (
          <div className="properties-panel__field-hint properties-panel__field-hint--unresolved">Not in the catalog yet</div>
        )}
      </div>

      {hasSpi && descriptor ? (
        <>
          {descriptor.inputs && descriptor.inputs.length > 0 && (
            <div className="properties-panel__field">
              <label>Inputs</label>
              <ShapedField className="properties-panel__inputs-list" value={config.inputs} isValid={isObject}
                expected="named inputs" onRemove={() => setConfig({ inputs: undefined })}>
                {descriptor.inputs.map((field) => {
                  const inputs = config.inputs || {};
                  return (
                    <div key={field.name} className="properties-panel__input-item">
                      <div className="properties-panel__spi-field-header">
                        <span className="properties-panel__spi-field-name">
                          {field.name}
                          {field.required && <span className="properties-panel__spi-required">*</span>}
                        </span>
                        <span className="properties-panel__spi-field-type">{field.type}</span>
                      </div>
                      {field.description && (
                        <div className="properties-panel__field-hint">{field.description}</div>
                      )}
                      <input
                        type="text"
                        value={inputValueText(inputs[field.name])}
                        placeholder={`e.g. context.${field.name}`}
                        onChange={(e) => {
                          const updated = { ...inputs, [field.name]: e.target.value };
                          onNodeChange(node.id, {
                            config: { ...node.data.config, inputs: updated },
                          });
                        }}
                      />
                    </div>
                  );
                })}
              </ShapedField>
            </div>
          )}
          {descriptor.outputs && descriptor.outputs.length > 0 && (
            <div className="properties-panel__field">
              <label>Outputs</label>
              <ShapedField className="properties-panel__inputs-list" value={config.outputs} isValid={Array.isArray}
                expected="a list of outputs" onRemove={() => setConfig({ outputs: undefined })}>
                {descriptor.outputs.map((field) => {
                  // Entries may be malformed (even null); those are kept as they are.
                  const configOutput = outputList.find(o => o?.name === field.name);
                  return (
                    <div key={field.name} className="properties-panel__input-item">
                      <div className="properties-panel__spi-field-header">
                        <span className="properties-panel__spi-field-name">{field.name}</span>
                        <span className="properties-panel__spi-field-type">
                          {field.type}{field.required ? '' : '?'}
                        </span>
                      </div>
                      {field.description && (
                        <div className="properties-panel__field-hint">{field.description}</div>
                      )}
                      <input
                        type="text"
                        value={fieldText(configOutput?.contextKey)}
                        placeholder={`Context key (defaults to "${field.name}")`}
                        onChange={(e) => {
                          const contextKey = e.target.value || undefined;
                          const nextOutputs = outputList.some(o => o?.name === field.name)
                            ? outputList.map(o => (o?.name === field.name ? { ...o, contextKey } : o))
                            : [...outputList, {
                              name: field.name, type: field.type, required: field.required ?? false, contextKey,
                            }];
                          onNodeChange(node.id, {
                            config: { ...node.data.config, outputs: nextOutputs },
                          });
                        }}
                      />
                    </div>
                  );
                })}
              </ShapedField>
            </div>
          )}
        </>
      ) : (
        <>
          <div className="properties-panel__field">
            <label>Inputs (values to pass to executor)</label>
            <ShapedField value={config.inputs} isValid={isObject} expected="named inputs"
              onRemove={() => setConfig({ inputs: undefined })}>
              <MapInputsEditor
                map={config.inputs}
                draftIdentity={draftIdentity ?? node.id}
                keyPlaceholder="Label"
                valuePlaceholder="e.g. context.loanAmount"
                onChange={(inputs) => setConfig({ inputs })}
              />
            </ShapedField>
          </div>
          <div className="properties-panel__field">
            <label>Outputs (expected results)</label>
            <ShapedField className="properties-panel__inputs-list" value={config.outputs} isValid={Array.isArray}
              expected="a list of outputs" onRemove={() => setConfig({ outputs: undefined })}>
              {outputList.map((output, i) => !isObject(output) ? (
                <MalformedValue key={i} value={output} expected="an output"
                  onRemove={() => setConfig({ outputs: outputList.filter((_, j) => j !== i) })} />
              ) : (
                <div key={i} className="properties-panel__input-item">
                  <div className="properties-panel__input-row">
                    <input
                      type="text"
                      value={fieldText(output.name)}
                      placeholder="Name"
                      onChange={(e) => {
                        const outputs = [...outputList];
                        outputs[i] = { ...outputs[i], name: e.target.value };
                        onNodeChange(node.id, {
                          config: { ...node.data.config, outputs },
                        });
                      }}
                    />
                    <select
                      value={output.type ?? 'string'}
                      onChange={(e) => {
                        const outputs = [...outputList];
                        outputs[i] = { ...outputs[i], type: e.target.value as ActionOutputConfig['type'] };
                        onNodeChange(node.id, {
                          config: { ...node.data.config, outputs },
                        });
                      }}
                    >
                      <option value="string">string</option>
                      <option value="number">number</option>
                      <option value="boolean">boolean</option>
                      <option value="object">object</option>
                    </select>
                    <button
                      className="properties-panel__match-remove"
                      title="Remove output"
                      onClick={() => {
                        const outputs = outputList.filter((_, j) => j !== i);
                        onNodeChange(node.id, {
                          config: { ...node.data.config, outputs },
                        });
                      }}
                    >
                      &times;
                    </button>
                  </div>
                  <label className="properties-panel__input-required">
                    <input
                      type="checkbox"
                      checked={output.required ?? false}
                      onChange={(e) => {
                        const outputs = [...outputList];
                        outputs[i] = { ...outputs[i], required: e.target.checked };
                        onNodeChange(node.id, {
                          config: { ...node.data.config, outputs },
                        });
                      }}
                    />
                    Required
                  </label>
                  <div className="properties-panel__output-field">
                    <label>Context key</label>
                    <input
                      type="text"
                      value={fieldText(output.contextKey)}
                      placeholder={fieldText(output.name) || 'Defaults to name'}
                      onChange={(e) => {
                        const outputs = [...outputList];
                        outputs[i] = { ...outputs[i], contextKey: e.target.value || undefined };
                        onNodeChange(node.id, {
                          config: { ...node.data.config, outputs },
                        });
                      }}
                    />
                  </div>
                </div>
              ))}
              <button
                className="properties-panel__match-add"
                onClick={() => {
                  const outputs: ActionOutputConfig[] = [...outputList, { name: '', type: 'string', required: true }];
                  onNodeChange(node.id, {
                    config: { ...node.data.config, outputs },
                  });
                }}
              >
                + Add output
              </button>
            </ShapedField>
          </div>
        </>
      )}
    </>
  );
}
