import { type WorkflowNode, type ActionConfig, type HumanTaskConfig, type StartConfig,
  type ReceiveEventConfig, type NodeConfig } from '../types/workflow.ts';
import { assigneeEntries, assigneeText } from './assignees.ts';
import { isObject } from '../validation/workflowShape.ts';
import { fieldText, objectsOf } from './malformed.ts';
import { inputValueText } from './mapInputs.ts';
import { describeLookback } from './lookback.ts';

/**
 * A single labeled value in a node's definition view, e.g. `orderId: string` for a start node
 * input, or `messageId: string` for an action node output.
 */
export interface DefinitionField {
  /** Field name, or a human-friendly label when the source data provides one. */
  label: string;
  /** Formatted value (e.g. a description, expression, or literal config value). */
  value?: string;
  /** Short type/requiredness badge shown next to the label (e.g. `string`, `boolean?`). */
  badge?: string;
}

/** A labeled group of {@link DefinitionField}s, e.g. "Inputs", "Outputs", or "Config". */
export interface DefinitionSection {
  label: string;
  fields: DefinitionField[];
}

/** The as-authored definition of a {@link WorkflowNode}, shaped for display in the Viewer's detail panel. */
export interface NodeDefinitionView {
  id: string;
  type: string;
  name: string;
  /** Title EL expression (human-task nodes only), as authored. */
  title?: string;
  /** Free-text instructions (currently only populated for human-task nodes). */
  description?: string;
  sections: DefinitionSection[];
}

/** Fields consumed directly by the special-cased sections below, and therefore excluded from the generic Config fallback. */
const HANDLED_CONFIG_KEYS: Record<string, Set<string>> = {
  start: new Set(['inputs']),
  'human-task': new Set(['title', 'description', 'assignees', 'inputs', 'outputs']),
  action: new Set(['actionType', 'inputs', 'outputs']),
  'receive-event': new Set(['outputs', 'lookback', 'correlationKey']),
};

function formatConfigValue(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

/** Builds an "Inputs" section from expressions or JSON literals on action and human-task nodes. */
function mapInputsSection(config: ActionConfig | HumanTaskConfig): DefinitionSection | null {
  const inputs = config.inputs;
  if (!inputs || typeof inputs !== 'object' || Array.isArray(inputs) || Object.keys(inputs).length === 0) return null;
  return {
    label: 'Inputs',
    fields: Object.entries(inputs).map(([key, value]) => ({
      label: key,
      value: inputValueText(value),
    })),
  };
}

function startInputsSection(config: StartConfig): DefinitionSection | null {
  const inputs = objectsOf(config.inputs);
  if (inputs.length === 0) return null;
  return {
    label: 'Inputs',
    fields: inputs.map(input => {
      const parts = [
        fieldText(input.description) || undefined,
        input.defaultValue !== undefined ? `default: ${JSON.stringify(input.defaultValue)}` : undefined,
      ].filter((p): p is string => p !== undefined);
      return {
        label: fieldText(input.name),
        badge: `${fieldText(input.type ?? 'string')}${input.required ? '' : '?'}`,
        value: parts.length > 0 ? parts.join(' — ') : undefined,
      };
    }),
  };
}

function assigneesSection(config: HumanTaskConfig): DefinitionSection | null {
  const entries = assigneeEntries(config.assignees);
  return entries.length === 0 ? null
    : { label: 'Assignees', fields: entries.map(entry => ({ label: assigneeText(entry) })) };
}

function humanTaskOutputsSection(config: HumanTaskConfig): DefinitionSection | null {
  const outputs = objectsOf(config.outputs);
  if (outputs.length === 0) return null;
  return {
    label: 'Outputs',
    fields: outputs.map(output => ({
      label: fieldText(output.label ?? output.name),
      badge: fieldText(output.type ?? 'string'),
      value: describeOutputValue(output.description, output.contextKey),
    })),
  };
}

/**
 * Combines an output's optional description with its optional `contextKey` override into a single
 * display value, e.g. `"Approve or reject — stored as context.managerApproved"`, or just
 * `"stored as context.managerApproved"` when there's no description. Returns `undefined` when
 * neither is present.
 */
function describeOutputValue(description: string | null | undefined, contextKey: string | null | undefined): string | undefined {
  const storedAs = contextKey ? `stored as context.${fieldText(contextKey)}` : undefined;
  if (description && storedAs) return `${fieldText(description)} — ${storedAs}`;
  return description == null ? storedAs : fieldText(description);
}

function actionSections(config: ActionConfig): DefinitionSection[] {
  const sections: DefinitionSection[] = [];

  if (config.actionType !== undefined) {
    sections.push({
      label: 'Config',
      fields: [{ label: 'actionType', value: inputValueText(config.actionType) }],
    });
  }

  const inputs = mapInputsSection(config);
  if (inputs) sections.push(inputs);

  const outputs = objectsOf(config.outputs);
  if (outputs.length > 0) {
    sections.push({
      label: 'Outputs',
      fields: outputs.map(output => ({
        label: fieldText(output.name),
        badge: fieldText(output.type ?? 'string'),
        value: describeOutputValue(undefined, output.contextKey),
      })),
    });
  }

  return sections;
}

function receiveEventCorrelationKeySection(config: ReceiveEventConfig): DefinitionSection | null {
  const key = config.correlationKey;
  if (key === null || typeof key !== 'object') return null;
  return {
    label: 'Correlation key',
    fields: [
      { label: 'subscriptionKey', value: typeof key.subscriptionKey === 'string' ? key.subscriptionKey : undefined },
      { label: 'eventKey', value: typeof key.eventKey === 'string' ? key.eventKey : undefined },
    ],
  };
}

function receiveEventOutputsSection(config: ReceiveEventConfig): DefinitionSection | null {
  const fields = objectsOf(config.outputs).map(output => ({
    label: fieldText(output.contextKey ?? '(missing contextKey)'),
    value: output.expression == null ? undefined : fieldText(output.expression),
  }));
  if (fields.length === 0) return null;
  return {
    label: 'Output mappings',
    fields,
  };
}

function genericConfigSection(config: NodeConfig, handledKeys: Set<string>): DefinitionSection | null {
  if (!isObject(config)) return { label: 'Config', fields: [{ label: 'config', value: formatConfigValue(config) }] };
  const entries = Object.entries(config).filter(([key]) => !handledKeys.has(key));
  if (entries.length === 0) return null;
  return {
    label: 'Config',
    fields: entries.map(([key, value]) => ({ label: key, value: formatConfigValue(value) })),
  };
}

/**
 * Derives the as-authored definition of a workflow node — its id/type/name plus type-specific
 * sections (e.g. inputs/outputs) — for display in the Viewer's "Definition" detail view.
 *
 * @param node the workflow node to describe
 * @return a display-ready definition view; sections that would be empty are omitted
 */
export function getNodeDefinition(node: WorkflowNode): NodeDefinitionView {
  const config = node.config ?? {};
  const handledKeys = HANDLED_CONFIG_KEYS[node.type] ?? new Set<string>();

  let sections: DefinitionSection[];
  let description: string | undefined;
  let title: string | undefined;
  if (node.type === 'start') {
    sections = [startInputsSection(node.config ?? {})].filter((s): s is DefinitionSection => s !== null);
  } else if (node.type === 'human-task') {
    title = typeof config.title === 'string' && config.title.trim() ? config.title : undefined;
    description = typeof config.description === 'string' && config.description ? config.description : undefined;
    sections = [assigneesSection(node.config ?? {}), mapInputsSection(node.config ?? {}), humanTaskOutputsSection(node.config ?? {})]
      .filter((s): s is DefinitionSection => s !== null);
  } else if (node.type === 'action') {
    sections = actionSections(node.config ?? {});
  } else if (node.type === 'receive-event') {
    const eventConfig: ReceiveEventConfig = node.config ?? {};
    sections = [
      { label: 'Event lookback', fields: [{ label: 'lookback', value: describeLookback(eventConfig.lookback) }] },
      receiveEventCorrelationKeySection(eventConfig),
      receiveEventOutputsSection(eventConfig),
    ].filter((s): s is DefinitionSection => s !== null);
  } else {
    sections = [];
  }

  const generic = genericConfigSection(config, handledKeys);
  if (generic) sections = [...sections, generic];

  return { id: node.id, type: node.type, name: node.name, title, description, sections };
}
