# Visual Editor

The `WorkflowEditor` component provides a drag-and-drop workflow builder with real-time validation.

## Usage

```tsx
import { WorkflowEditor } from '@apitomy/flow-ui';
import { useState } from 'react';
import type { Workflow } from '@apitomy/flow-ui';

function MyWorkflowEditor({ initialWorkflow }: { initialWorkflow: Workflow }) {
    const [workflow, setWorkflow] = useState<Workflow>(initialWorkflow);
    return (
        <div style={{ height: 700 }}>
            <WorkflowEditor workflow={workflow} onChange={setWorkflow} theme="light" />
        </div>
    );
}
```

## Props

| Prop | Type | Required | Description |
|------|------|----------|-------------|
| `workflow` | `Workflow` | Yes | Mount-time graph and live host metadata; see synchronization below |
| `onChange` | `(workflow: Workflow, meta: ChangeMeta) => void` | No | Publishes committed document revisions, including undo/redo and import. `meta.origin` tells user, host and agent changes apart; `meta.contentRevision` is the base revision for the next change set. Never called when `readOnly` is true |
| `readOnly` | `boolean` | No | Presents the definition without allowing changes (default: `false`). See [Read-only mode](#read-only-mode) |
| `theme` | `FlowTheme` | No | `'light'` or `'dark'` (default: `'light'`). Controls the color scheme of the editor and React Flow canvas |
| `onValidationChange` | `(problems: ValidationProblem[]) => void` | No | Called when validation results change (e.g. to disable a Save button when errors exist). Receives the merged built-in and host problems |
| `spi` | `EditorSpi` | No | Host extension object. Supplies action-type descriptors (`actionTypes`) and/or a custom `validate` function. See [Host Extension (SPI)](#host-extension-spi) |
| `propertiesDisplay` | `'panel' \| 'dialog'` | No | Where node and edge properties are edited (default: `'panel'`). See [Properties dialog](#properties-dialog) |
| `features` | `EditorFeatures` | No | Switches individual toolbar features off, e.g. `{ import: false, simulate: false }`. See [Optional features](#optional-features) |
| `ref` | `Ref<WorkflowEditorHandle>` | No | Imperative handle for proposing and applying change sets. See [The editor handle](ai-assisted-editing.md#the-editor-handle) |
| `onProposalResolved` | `(id: string, outcome: ProposalOutcome) => void` | No | Called once for each proposal: accepted, rejected, stale or withdrawn. See [Events](ai-assisted-editing.md#events) |
| `onSelectionChange` | `(selection: EditorSelection) => void` | No | Called when the set of selected nodes and edges changes |
| `highlightApplied` | `boolean` | No | Select the elements an applied change set added or changed (default: `true`). See [Review UX](ai-assisted-editing.md#review-ux) |
| `appliedChangeLayout` | `'place' \| 'tidy'` | No | How applied change sets are laid out (default: `'place'`). See [Review UX](ai-assisted-editing.md#review-ux) |

## Features

### Document ownership and synchronization

The graph is **mount-initialized**, not a controlled value. Parent `id`, `name`, `description`, and
`version` changes apply to the current graph as document edits. Replacing prop nodes/edges does not
replace an in-progress canvas. To open a different document or accept a remote full replacement, remount:

```tsx
<WorkflowEditor key={documentSessionId} workflow={workflow} onChange={setWorkflow} />
```

`documentSessionId` is a host-managed replacement key, not a counter incremented on each local edit.
Remounting resets local history, selection, drafts, and simulation. Stable `onChange` echoes are supported;
the API does not reconcile remote edits or distinguish asynchronous replay of old metadata. Broader host
synchronization is tracked in [#121](https://github.com/Apitomy/apitomy-flow/issues/121).

A positioned mount emits no `onChange`. Fallback layout emits its computed positions once and establishes
the initial history baseline. Selection, measurements, and in-progress drag frames do not publish edits.
Imports commit metadata and graph together and are undoable. Pass new immutable values from the host.

### Undo, drafts, and interaction modes

Node/edge properties, IDs, add/delete/connect/clone, completed drags, tidy, imports, and metadata edits
participate in document history. A typing session in one field coalesces; changing focus/field ends that
group. Discrete controls form separate edits. Node deletion removes incident edges atomically.

Undo/redo restores panel selection and canvas node/edge selection together with the document snapshot;
selection-only actions still create no history entry and emit no document change.

Keyboard undo/delete belongs to the focused editor; text controls retain native shortcuts and IME input.
Simulation blocks document mutations and history commands. Manual canvas lock blocks structural canvas
edits but still allows property edits, import, and history. Inspection remains available.

Input-map rows retain stable local identities, including separate rows with empty or duplicate keys.
The persisted map includes the empty-string key (`''`); repeated keys, including empty keys, serialize
last-entry-wins even though their separate rows remain in the local draft. Empty and duplicate keys show
warnings. Untouched JSON literals retain their types; editing a value field makes it an expression string.
Drafts reset on selection, import, or history travel.

### Read-only mode

Set `readOnly` to preview a workflow definition with the full editor presentation, e.g. before applying a
generated definition:

```tsx
<WorkflowEditor workflow={workflow} readOnly />
```

When read-only:

- the node palette, the interactivity lock, the Undo/Redo/Tidy up/Import toolbar actions, and the Simulate
  switch are hidden (an active simulation is ended);
- nodes and edges cannot be added, deleted, moved, connected, reconnected, or cloned;
- the properties panel still opens on selection, but every field is rendered disabled;
- keyboard delete and undo/redo shortcuts are ignored;
- `onChange` is never called.

Pan, zoom, selection, fit view, validation display, the Problems panel, and JSON/image export remain
available. Omitting `readOnly` leaves the editor fully editable.

### Optional features

Hosts can switch off individual toolbar features with the `features` prop. Every feature is enabled unless
set to `false`, and a switched-off feature's control is hidden.

| Key | Controls |
|-----|----------|
| `import` | The **Import** button (load a workflow from a JSON file) |
| `export` | The **Export** button (save the workflow as a JSON file) |
| `image` | The **Image** button (export the canvas as a PNG image) |
| `simulate` | The **Simulate** switch and the simulation panel |

```tsx
<WorkflowEditor workflow={workflow} onChange={save} features={{ import: false, simulate: false }} />
```

Read-only mode still hides Import and Simulate regardless of `features`. Switching `simulate` off while a
simulation is running ends it. The features only affect the toolbar: a host can still replace the document
through the editor handle (`replace`) with `import` switched off.

### Node Palette

A toolbar at the top lists all six node types. Drag a node type from the palette onto the canvas to add it.

The toolbar also has a **Tidy up** button that runs auto-layout (see [Auto-Layout](#auto-layout)
below), **Import** / **Export** / **Image** buttons for moving definitions in and out of the editor
(see [Import and Export](#import-and-export) below), and a **Simulate** switch that opens interactive
routing simulation (see [Simulation and Condition Testing](#simulation-and-condition-testing) below).

### Canvas

The canvas uses [React Flow](https://reactflow.dev/) for rendering and interaction:

- **Drag** nodes to reposition them
- **Connect** nodes by dragging from a source handle to a target handle
- **Select** a node or edge by clicking it
- **Pan** the canvas by dragging the background
- **Zoom** with the scroll wheel or the controls in the bottom-left

### Custom Nodes

Each node type has a distinct visual style:

| Type | Color | Icon | Shape |
|------|-------|------|-------|
| Start | Green | Play | Pill |
| End | Red | Flag | Pill |
| Action | Blue | Gear | Rounded rectangle |
| Human Task | Light blue | User | Rounded rectangle |
| Receive Event | Cyan | Bolt | Rounded rectangle |
| Wait | Teal | Clock | Rounded rectangle |

### Custom Edges

Edges display a small badge at their midpoint showing:

- The edge's **label** (if set)
- The word **"default"** (for default fallback edges, styled with a blue badge)
- The **condition expression** (if set and no label)

### Properties Panel

A panel on the right side shows configuration fields for the selected node or edge:

**Node properties:**

- Name (all node types)
- Action Type (action nodes)
- Event Type, Match Expressions, Lookback (`run-start` default, `none`, or a duration), and Outputs
  (receive-event nodes; each output is a Name plus an EL expression over `event`, and with no outputs
  nothing is written to the context)
- Title (an EL expression for the task inbox subject; blank uses the node name), Description, Assignees
  (each a plain name, stored as a quoted EL literal, or an expression; the host can offer
  [suggestions](#assignee-suggestions)), Inputs
  (label/expression pairs), Outputs, and Timeout (human task nodes; connect the node's bottom *timeout* port
  to the path taken when nobody answers in time). Each output is a
  form field the assignee fills in to complete the task and supports rich authoring metadata: name,
  type dropdown, required checkbox, label, help/description text, a widget (`text` / `textarea` /
  `select`), a default value, and — for the `select` widget — an editable list of label/value
  options. Only the name is required; the rest are optional and drive the runtime completion form
  the host renders. See [Engine Usage](engine-usage.md#output-field-metadata) for the full field
  reference.
- Duration (ISO 8601 string) (wait nodes)
- Node ID (editable). Nonblank unique IDs update connected edge endpoints and selection atomically;
  blank/duplicate IDs are not committed. Renaming does not rewrite arbitrary host metadata or expressions.

**Edge properties:**

- Label
- Condition (EL expression), with an inline **Test condition** affordance (see
  [Simulation and Condition Testing](#simulation-and-condition-testing))
- Priority
- Default edge checkbox
- Edge ID (read-only)

Click the canvas background to deselect and hide the properties panel.

#### Properties dialog

Set `propertiesDisplay="dialog"` to edit properties in a modal dialog instead of the side panel. The canvas
then uses the full width; the side panel only returns while simulating, to show the simulation.

```tsx
<WorkflowEditor workflow={workflow} onChange={save} propertiesDisplay="dialog" />
```

Open the dialog for a node or edge by:

- **double-clicking** it;
- choosing **Properties**, the first item in its context menu (also reachable from the keyboard with
  Shift+F10 or the ContextMenu key on a focused node or edge).

Clicking a row in the **Problems** panel behaves as in panel mode: it makes the problem's node or edge the
(highlighted) selection and centers the view on it, without opening the dialog.

The dialog contains the same fields as the panel and edits are **live**: each change is applied
immediately, with the same undo steps as the panel, and the canvas updates behind the dialog. Close it with
**Close**, the × button or Escape. In a read-only editor the dialog shows the fields disabled, and
**Properties** remains in the context menu even though Clone and Delete are hidden. The dialog closes by
itself if its node or edge disappears (for example after Undo) or when simulation starts; it stays open
while you edit the node's ID.

![Node properties in a dialog](images/properties-dialog/2-node-dialog.png)

### Live Validation

The editor validates semantic document revisions. Selection and layout-only edits reuse the prior semantic
revision; built-in and host validation do not rerun just to move a node. Feedback is displayed in two ways:

**Inline indicators:** Nodes with errors show a red border. Nodes with warnings show an amber border.
Each affected node also shows a small corner badge in the top-right — red for errors, amber for
warnings — carrying the highest-severity problem for that node, with the message available on hover.

**Problems panel:** A collapsible panel groups problems by severity, errors first. Click a problem to
select (and highlight) its affected node or edge and center the view on it. Some problems offer a
built-in quick fix from the row's context menu or "⋯" button: for example, `REDUNDANT_DEFAULT_EDGE` offers
**Remove default flag**, which clears the edge's default flag in one undoable step.

**Malformed values:** A value with the wrong shape, such as an object where text is expected or a map where a
list is expected, is listed in the Problems panel. Text fields, lists and maps show it as JSON. It stays in the
document until you edit that field or remove the value; editing other list entries does not affect it. If `nodes`
or `edges` is not a list of objects, the editor shows what it can and allows no edits except Undo and Redo until
the document is replaced.

A number that JSON cannot represent is listed as `NON_FINITE_NUMBER`: for example, `JSON.parse` reads `1e999` as
`Infinity`. It would be exported as `null`. Typed into a JSON field, such text is kept as a draft and not converted.

### Fork/Join Hint

The editor tags nodes with a small corner badge showing their role in a parallel region: **Fork** on a
node whose outgoing edges all run in parallel, and **Join** on the node where those branches
re-converge. The hint is derived live from the graph shape as you draw edges, so it appears as soon as
a node gains two or more unconditional outgoing edges and disappears if you add a condition or default
that turns the branch into an exclusive choice.

To author a fork, draw two or more edges out of a node and leave them all unconditional (no condition,
no default). To make the same node an exclusive choice instead, give the edges conditions and mark one
as the default. The editor validates parallel structure live and flags `MIXED_FORK_EDGES`,
`FORK_WITHOUT_JOIN`, and `PARALLEL_BRANCH_REACHES_END` in the Problems panel and on the node.

### Auto-Layout

The editor can arrange nodes automatically using a layered graph layout (powered by
[dagre](https://github.com/dagrejs/dagre)), so you never have to position nodes by hand.

- **Tidy up button** — click **Tidy up** in the toolbar at any time to re-flow the whole graph
  left-to-right and fit it to the viewport.
- **Automatic on load** — when a workflow is opened whose nodes have no positions (or whose nodes
  all overlap at the same coordinates), the editor lays it out automatically and emits the computed
  positions through `onChange`. Workflows that already have valid positions are left untouched.

### Import and Export

Workflow definitions are portable artifacts — plain JSON that can be moved between environments,
shared, checked into source control, or seeded as examples. The editor toolbar provides three
affordances for this:

- **Import** — load a workflow definition from a `.json` file into the editor. Import is defensive:
  the file is parsed and run through the built-in validation *before* it is rendered. Malformed JSON
  or a definition that is missing required structure (`id`, `name`, `nodes`, `edges`) is rejected
  with an error banner, and a definition with error-severity validation problems is refused rather
  than loading a broken graph. A successfully imported definition replaces the canvas contents and is
  emitted through `onChange`; nodes without positions are auto-laid-out.
- **Export** — download the current definition as a pretty-printed JSON file, named after the
  workflow's id.
- **Image** — export the current canvas as a PNG image, framed to fit the whole graph. Useful for
  documentation, PR descriptions, and design discussions.

The JSON helpers are also exported for host reuse:

```ts
import { serializeWorkflow, parseWorkflow, downloadWorkflowJson } from '@apitomy/flow-ui';

const json = serializeWorkflow(workflow);        // pretty-printed, portable JSON
const result = parseWorkflow(json);              // { workflow?, problems, error? }
if (result.workflow) {
  // accepted: no fatal error and no error-severity validation problems
}
```

### Simulation and Condition Testing

The **Simulate** switch in the toolbar opens an interactive simulation of the workflow's routing
logic against a sample context — without deploying or running a real instance. It answers "which
branch does this input take?" and "does my condition evaluate the way I think?" entirely at
authoring time. Shared conformance fixtures verify priority-ordered edge selection, `isDefault`
fallback, structured fork/join routing, and the EL subset that the Java and Python engines
evaluate. Simulation is an authoring aid; verify host execution with the engine you run (Java or Python).

**Running a simulation:**

1. Turn on **Simulate** to open the simulation panel on the right.
2. Enter a **sample start context** as JSON. Numbers too large for JavaScript, such as `1e999`, are refused.
3. Click **Start**, then **Step** (advance one runnable branch, dispatching all children at a fork) or
   **Run** (repeat advancement until blocked or terminal). A Step can consume several budget units at a
   fork; it is not necessarily one transition-budget unit. **Reset** clears the run.
4. Where a node would block for real work — `action`, `human-task`, or `receive-event` — the
   simulation pauses so you can supply a **mock output** (JSON). The output is merged into the
   context using declared output aliases and receive-event outputs (a receive-event node with no outputs
   writes nothing), and the run continues. `wait`
   nodes route through immediately (no input needed); real engine waits pause for external completion.

**Expression support:** the browser, like both engines, supports JSON property/index access, literals, arithmetic,
comparisons, logical operators, `empty`, string concatenation (`'Review ' += context.id`), and lazy
ternary expressions (`condition ? yes : no`). Conditions select an edge only when the result is boolean
`true`. Method/function calls, collection literals, lambdas, assignments and sequences are not
supported: compute such a value in an action and store it in the context.
The editor retains such expressions and reports `UNSUPPORTED_EXPRESSION_DIALECT`, rather than calling
them malformed. They also fail when a Java or Python engine evaluates them.
Trying to simulate them produces an explicit unsupported-dialect error. Edge conditions and event-output
mappings use the same parser; malformed supported syntax such as `1e` or `1 +` is diagnosed in both.
Unquoted Unicode identifiers such as `context.café` also receive the unsupported warning and
remain importable. Use quoted keys such as `context['café']` instead. The browser does not check the engines'
[nesting limits](workflow-model.md#migrating-java-definitions-that-use-other-el-syntax), so validate very deeply
nested expressions with an engine.

**Loop guard:** each advancement allows 100 edge moves across runnable branches. Successful fork selection
has no extra charge; each dispatched child edge consumes one unit. Exactly 100 moves can park all children;
an additional move fails before entering that child, retaining prior branch arrivals, order, context, and
history. Moves before the fork reduce its remaining budget. Resuming a blocked node starts a fresh budget;
repeated Step/Run calls do not. Actions always pause in the simulator, while real synchronous actions can
run uninterrupted, so budget placement can differ from a real run. Shared `conformance/fork-budgets.json`
fixtures exercise exact/excess initial and partial-budget forks through both Step and Run.
Simulation does not exercise event correlation, timers, required-output enforcement or error-handler
retries. Numeric extremes and Java-specific coercions are outside the verified browser contract.

**What the canvas shows:**

- **Path taken** — visited nodes stay fully opaque; unvisited nodes dim; the current node is ringed.
  A blocked node is ringed in amber and a failed node in red.
- **Edge outcomes** — the edge that was taken is drawn in green; conditions that evaluated false are
  dimmed/dashed in red; edges skipped after an earlier match are faded; an edge whose condition
  threw an error is highlighted in red.

The panel also shows the run **status**, the **path** (click any step to focus that node), the
evolving **context**, and any **error** — tied to the offending node or edge, with a jump-to link.

**Inline condition testing:** when an edge is selected (outside simulation mode), the properties
panel shows a **Test condition** affordance below the condition field. Paste or edit a sample
context and click **Evaluate** to see the condition's boolean result — or a clear evaluation error —
for that one edge, using the same evaluator as the full simulation.

Simulation supports parallel workflows. After a fork, the panel lists every active node and animates
each active branch on the canvas. When more than one branch is blocked on input, a picker lets you
choose which blocked node to resume: fill in its mock output, deliver it, and repeat for the next
blocked branch. The execution path is shown grouped per branch.

> Simulation executes routing logic only. It never runs real host node executors or side effects,
> and simulation state is transient — it is never persisted into the saved workflow.

This means a host can construct a `Workflow` without assigning any `position` values and the editor
will produce a sensible layout on first render.

### Host Extension (SPI)

A host application can extend the editor by passing an `EditorSpi` object to the `spi` prop:

```ts
import { type EditorSpi } from '@apitomy/flow-ui';

const spi: EditorSpi = {
  actionTypes: [ /* ... */ ],
  validate: async (workflow) => [ /* ... */ ],
};
```

```ts
interface EditorSpi {
  actionTypes?: ActionTypeProvider;   // action-type descriptors for the properties panel
  openActionType?: (request: { value: string; resolved: boolean }) => void;  // open the host's editor
  assigneeSuggestions?: AssigneeSuggestionProvider;  // names offered for human-task assignees
  validate?: WorkflowValidator;       // host-contributed validation
  contextActions?: (context: FlowContext) => ContextAction[];  // host items in context menus
}
```

All fields are optional; provide any combination. `openActionType` and `contextActions` are described in
[Live Action Type catalog](ai-assisted-editing.md#live-action-type-catalog) and
[Context actions](ai-assisted-editing.md#context-actions).

#### Action-type descriptors

`actionTypes` supplies the set of action types a host understands, so the properties panel can offer
them as choices and render typed input/output fields. It is either an array of descriptors or a
function returning a `Promise` of them (so the list can be fetched from a backend):

```ts
type ActionTypeProvider = ActionTypeDescriptor[] | (() => Promise<ActionTypeDescriptor[]>);

interface ActionTypeDescriptor {
  value: string;                 // stored in the node's actionType config
  label: string;                 // shown in the dropdown
  description?: string;
  inputs?: ActionTypeField[];
  outputs?: ActionTypeField[];
  icon?: ReactNode;              // shown on Action nodes of this type and in the dropdown
  color?: string;                // accent color (any CSS color) for the node border and icon
}

interface ActionTypeField {
  name: string;
  type: 'string' | 'number' | 'boolean' | 'object';
  required?: boolean;
  description?: string;
}
```

##### Action node icons and colors

Set `icon` and/or `color` on a descriptor to make Action nodes of that type easy to tell apart. `icon`
replaces the default play icon (it is sized to 16px). `color` is a single accent applied to the node border
and icon; the background and text keep their theme colors so nodes stay readable in light and dark mode.
Nodes whose type has no descriptor, or whose catalog is still loading, use the default look. Pass the same
catalog to `WorkflowViewer`'s `actionTypes` prop so running workflows look the same.

#### Assignee suggestions

`assigneeSuggestions` offers names, such as the host's users and groups, while an author edits a human-task
node's assignees. It is either an array or a function returning a `Promise` of one:

```ts
type AssigneeSuggestionProvider = AssigneeSuggestion[] | (() => Promise<AssigneeSuggestion[]>);

interface AssigneeSuggestion {
  value: string;    // the string the engine hands back in HumanTaskInfo.assignees
  label?: string;   // shown next to the value
}
```

These are only suggestions: authors can always type another name or an expression, and names are not
validated. If the provider fails, no suggestions are shown. Pass a stable array or function; a new reference
reloads the list.

#### Host-provided validation

In addition to the editor's built-in validation, a host application can contribute its own
validations through the `validate` function on the editor SPI. Problems it returns are merged
with the built-in problems and drive the same Problems panel, per-node error/warning
highlighting, and `onValidationChange` callback.

The callback receives a **semantic snapshot**, not necessarily the full current document. A stable
`spi.validate` runs on semantic revisions; selection, dragging, layout-only edits, and layout-only
undo/redo do not invoke it again. Its coordinates remain those captured at the last semantic revision;
the next semantic edit captures current coordinates. Replacing the callback reference can schedule a
new run, but that run still receives the retained semantic snapshot, not refreshed layout coordinates.

Treat the supplied workflow as read-only and keep validation pure: do not mutate the workflow or editor
state. Position-sensitive work must use the full current document received through `onChange`. Keep that
latest document/reference in the host rather than using a saved semantic-validator input as current state.
Selection-only changes do not alter that document and do not emit `onChange`.

The validator may run synchronously or return a `Promise`, so it can perform server-backed
checks. The editor debounces calls while the user types and ignores stale (out-of-order)
results, so only the most recent run is ever shown. If the validator throws or rejects, its
problems are cleared and a warning is logged; built-in validation is never affected. A result that is not an
array, and array entries that are not problems, are likewise ignored with a warning. An entry needs a text
`message`, a `code` that is text or a number if it has one, and only data that can be copied (no functions).

```ts
import { type EditorSpi, type ValidationProblem } from '@apitomy/flow-ui';

const spi: EditorSpi = {
  validate: async (workflow): Promise<ValidationProblem[]> => {
    const problems: ValidationProblem[] = [];
    // ...host-specific rules, optionally awaiting backend calls...
    return problems;
  },
};
```

Host problems use the same shape as built-in ones (`severity`, `code`, `message`, and optional
`nodeId` / `edgeId`). Namespace your `code` values (for example, prefix them with `HOST_`) to
keep them distinguishable from the built-in codes.

Pass a stable `validate` reference — wrap it in `useCallback` (or define it outside the component)
— so the editor doesn't rebuild its debounced validator and restart the debounce on every render.

## Styling

The editor requires these CSS imports in your application:

```typescript
import '@patternfly/patternfly/patternfly.css';
import '@xyflow/react/dist/style.css';
import '@apitomy/flow-ui/style.css';
```

The editor fills its container — ensure the parent element has explicit dimensions (e.g. `height: 100%`).

## Verification

[Browser verification](../developer-guide/documentation-checks.md#browser-verification) exercises actual
ReactFlow interactions, focus-owned shortcuts, delayed imports, async SPI responses, and the built npm
package. These checks cover Chromium; they are not a full accessibility or cross-browser certification.
