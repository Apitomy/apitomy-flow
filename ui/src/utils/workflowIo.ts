import { type Workflow } from '../types/workflow.ts';
import { type ValidationProblem } from '../types/validation.ts';
import { validateWorkflow } from '../validation/validateWorkflow.ts';
import { normalizeWorkflow } from '../validation/workflowShape.ts';
import { fieldText } from './malformed.ts';
import { layoutWorkflow } from '../layout/layoutWorkflow.ts';

/** Outcome of importing a workflow definition from JSON text. */
export interface ImportResult {
  /**
   * The imported workflow, present only when the text parsed into a structurally
   * valid definition with no error-severity validation problems. Left undefined
   * when the import is rejected so callers never render a broken graph.
   */
  workflow?: Workflow;
  /** Built-in validation problems found in the parsed definition. */
  problems: ValidationProblem[];
  /** Fatal message when the text could not be parsed/shaped into a workflow. */
  error?: string;
}

/** Serializes a workflow to pretty-printed, portable JSON. */
export function serializeWorkflow(workflow: Workflow): string {
  return JSON.stringify(workflow, null, 2);
}

/**
 * Parses and validates a workflow definition from JSON text.
 *
 * Import is deliberately defensive: malformed JSON or a structurally invalid
 * shape yields a fatal `error`, and an otherwise-parseable definition is run
 * through the built-in validation so problems are surfaced rather than a broken
 * graph being loaded silently. When error-severity problems are present the
 * `workflow` is withheld so callers refuse the import. Unexpected normalization
 * or validation exceptions also become a fatal error and structured problem.
 */
export function parseWorkflow(text: string): ImportResult {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (e) {
    return { problems: [], error: `Not valid JSON: ${(e as Error).message}` };
  }

  let normalized: ReturnType<typeof normalizeWorkflow>;
  let problems: ValidationProblem[];
  try {
    normalized = normalizeWorkflow(raw);
    if (!normalized.workflow) {
      return { problems: normalized.problems, error: normalized.problems[0]?.message };
    }
    problems = validateWorkflow(normalized.workflow);
  } catch (e) {
    const message = `Invalid workflow definition: ${e instanceof Error ? e.message : String(e)}`;
    return { problems: [{ severity: 'error', code: 'VALIDATION_FAILED', message }], error: message };
  }

  const workflow = normalized.workflow;
  if (problems.some(p => p.severity === 'error')) {
    return { problems };
  }
  if (normalized.needsLayout) {
    try {
      workflow.nodes = layoutWorkflow(workflow.nodes, workflow.edges);
    } catch {
      const message = 'Automatic layout failed to produce valid node positions.';
      return { problems: [...problems, { severity: 'error', code: 'LAYOUT_FAILED', message }], error: message };
    }
  }
  return { workflow, problems };
}

/** Builds a filesystem-friendly base filename (no extension) from a workflow's id/name. */
export function workflowFileName(workflow: Workflow): string {
  const base = (fieldText(workflow.id) || fieldText(workflow.name) || 'workflow')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return base || 'workflow';
}

/** Triggers a browser download of a data/object URL under the given file name. */
export function triggerDownload(fileName: string, url: string): void {
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

/** Triggers a browser download of the current workflow as a pretty-printed JSON file. */
export function downloadWorkflowJson(workflow: Workflow): void {
  const blob = new Blob([serializeWorkflow(workflow)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  triggerDownload(`${workflowFileName(workflow)}.json`, url);
  // Defer revocation so the download has a chance to start in all browsers.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
