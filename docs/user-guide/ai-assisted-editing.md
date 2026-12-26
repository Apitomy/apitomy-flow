# AI-Assisted Editing

`WorkflowEditor` can be driven by an AI agent while the user keeps editing the same workflow. This page
describes the building blocks a host application uses to do that.

## Overview

Flow is AI-agnostic. The agent, the chat UI and any agent status display live in the host (for example
Apitomy Axiom). Flow exposes an edit API whose primitive is the **change set**: a list of operations
computed against a known content revision. The host can either stage a change set for the user to review
(`propose`) or apply it immediately as one undoable step (`apply`).

```ts
const editorRef = useRef<WorkflowEditorHandle>(null);
// ...
<WorkflowEditor ref={editorRef} workflow={seed} onChange={(workflow, meta) => sendToAgent(workflow, meta)} />;
// later, when the agent answers:
const result = editorRef.current!.propose(changeSetFromAgent);
```

## Content revisions

A content revision identifies the *content* of a workflow, ignoring layout:

```text
"sha256:" + hex(SHA-256(JCS(stripLayout(workflow))))
```

- `JCS` is RFC 8785 JSON canonicalization, so key order and number formatting do not matter.
- `stripLayout` removes `position` from every node. Every other field, including the workflow `id`,
  `name`, `description`, `version` and config extension keys, is part of the content.
- Layout-only edits (moving nodes) do not change the revision, and undoing back to identical content
  restores the identical value.

Hosts computing the revision server-side must hash **exactly** the Flow `Workflow` document they send to
the editor, with no host-specific fields added. Otherwise every change set will be rejected as stale.

```ts
import { computeContentRevision } from '@apitomy/flow-ui';

const revision = computeContentRevision(workflow); // "sha256:3f1c..."
```

JSON has no infinite or NaN numbers, so `computeContentRevision` throws a `TypeError` for a workflow that contains
one (`JSON.parse` reads `1e999` as `Infinity`). The editor still opens such a workflow, reports the number as a
problem and gives it a `contentRevision` of its own, which a change set that repairs it can be based on.

In Java, use `io.apitomy.flow.changeset.ContentRevision.of(workflow)`, which accepts either a `Workflow`
model or a Jackson `JsonNode`. The two overloads can disagree: the `Workflow` overload omits null properties,
while a tree from `valueToTree(workflow)` keeps them as `null` and hashes differently. Hash the same JSON
document you send to the editor. In Python, install the `document-tools` extra
(`pip install "apitomy-flow[document-tools]"`) and pass the workflow's JSON form, a `dict`:

```python
--8<-- "engine-python/examples/document_tools_usage.py:revision"
```

All three implementations are verified by `conformance/content-revision.json`.

## Change sets

```ts
interface ChangeSet {
    id: string;
    baseRevision: string;            // the contentRevision the agent based this on
    author: `agent:${string}` | 'host';
    summary: string;
    ops: ChangeOp[];
}
```

| Op | Fields | Effect |
| --- | --- | --- |
| `addNode` | `node` | Adds a node. A node without `position` is placed near its connected neighbours. |
| `updateNode` | `id`, `patch: { name?, config? }`, `unset?` | Updates the name and shallow-merges config. |
| `renameNode` | `id`, `newId` | Renames a node and rewrites `source`/`target` of attached edges. |
| `removeNode` | `id` | Removes a node and every edge attached to it. |
| `addEdge` | `edge` | Adds an edge; both endpoints must exist. |
| `updateEdge` | `id`, `patch`, `unset?` | Shallow-merges edge fields (any field except `id`). |
| `removeEdge` | `id` | Removes an edge. |
| `metadata` | `patch: { name?, description?, version? }` | Updates workflow metadata. |

Ops apply in order and later ops see the effects of earlier ones. Application is atomic: any error leaves
the workflow unchanged.

### Patch semantics

- `updateNode.patch.config` is merged **shallowly** into the existing config. Nested values such as the
  `inputs` and `outputs` mappings are replaced whole.
- `unset` lists top-level config keys (for `updateNode`) or edge fields (for `updateEdge`) to remove, for
  example `timeout` or `condition`. It is applied after `patch`; a key in both is `malformed`.
- `null` in a patch is stored as a value. It does not remove the key; use `unset` for that.
- Required edge fields (`id`, `source`, `target`, `priority`, `isDefault`) cannot be unset; trying is
  `malformed`.

Removing one entry from a nested mapping means resending the whole mapping. To drop input `foo` from an
action node whose inputs are `foo` and `bar`:

```ts
const dropFoo: ChangeSet = {
    id: 'cs-42', author: 'agent:assistant', summary: 'Stop passing foo to the action',
    baseRevision: editorRef.current!.getSnapshot().contentRevision,
    ops: [{ op: 'updateNode', id: 'notify', patch: { config: { inputs: { bar: 'context.bar' } } } }],
};
// unset: ['inputs'] would remove *all* inputs instead.
```

### Errors

Failures are returned, never thrown, as `{ code, opIndex?, reason }`. The exceptions: the pure
`applyChangeSet` functions throw if a change set contains a value that cannot be structured-cloned, such as
a function; the editor handle catches this and returns `malformed`. Without a known revision,
`applyChangeSetChecked` also throws for a workflow that has no [content revision](#content-revisions).
`reason` is human-readable; `code` is stable and suitable for mapping to agent prompt hints.

| Code | Meaning |
| --- | --- |
| `target-missing` | The op references a node or edge that does not exist. |
| `duplicate-id` | An added or renamed element's id already exists. |
| `edge-endpoint-missing` | An edge's `source` or `target` does not exist. |
| `malformed` | The op is structurally invalid, for example a key in both `patch` and `unset`. The editor handle also returns it, without `opIndex`, for a change set that introduces a wrongly shaped value; see [The editor handle](#the-editor-handle). |
| `read-only` | The editor is read-only (editor handle only). |
| `stale` | `baseRevision` does not match the current content revision. Has no `opIndex`. |

The pure functions are exported for use outside the editor:

```ts
import { applyChangeSet, applyChangeSetChecked } from '@apitomy/flow-ui';

const result = applyChangeSetChecked(workflow, changeSet); // also checks baseRevision
if (!result.ok) console.warn(result.error.code, result.error.opIndex, result.error.reason);
```

In Java, `io.apitomy.flow.changeset.ChangeSets.apply(workflow, changeSet)` and
`ChangeSets.applyChecked(workflow, changeSet)` take Jackson `JsonNode`s and return a sealed
`ChangeSetResult` (`Applied(workflow)` or `Rejected(error)`) with the same semantics and error codes. Both
implementations are verified by `conformance/changesets.json`. Java does not place positionless nodes.

Python's `apitomy_flow.document_tools` provides `apply_changeset` and `apply_changeset_checked` with the same
semantics and error codes. They take and return plain JSON dictionaries; a `ChangeSetResult` has either a
`document` or an `error`. Like Java, Python does not place positionless nodes.

```python
--8<-- "engine-python/examples/document_tools_usage.py:changeset"
```

## The editor handle

Pass a `ref` to `WorkflowEditor` to obtain a `WorkflowEditorHandle`. None of its methods throw.
Inputs must be structured-cloneable plain JSON data; a change set that cannot be cloned is rejected as
`malformed`.

| Method | Result |
| --- | --- |
| `propose(cs)` | `{ status: 'staged' }` or `{ status: 'rejected', error }`. Exits simulation first. On a read-only editor it returns `'staged'` but shows no review bar. |
| `apply(cs)` | `{ status: 'applied' }` or `{ status: 'rejected', error }`. Exits simulation first. |
| `withdraw(id)` | Removes the staged proposal if its id matches. |
| `replace(workflow, origin?)` | Replaces the whole document as one undo step. Exits simulation first. `origin` defaults to `'host'`. Wrongly shaped values are kept and listed as problems. |
| `clearHighlights()` | **Deprecated.** Clears the canvas selection. Applied changes are now selected rather than highlighted. Works when read-only. |
| `getSnapshot()` | `{ workflow, contentRevision, selection, problems }` (a detached copy). |
| `select(target, options?)` | Selects `{ nodeId }` or `{ edgeId }` and highlights it on the canvas; `{ center: true }` also pans to it like clicking a Problems row (default `false`). `null` or an unknown id clears the selection. Given both ids, both are selected and the node is highlighted and centered. Works when read-only. |

`propose` and `apply` reject a change set that introduces a [shape error](validation.md) as `malformed`, with a
`reason` such as `Node "review": config.timeout must be a string`. Shape errors the document already has do not
count, so a change set can still repair or edit such a document. Warnings and semantic errors never cause a
rejection. The pure `applyChangeSet` functions and the Java and Python engines do not make this check.

`apply` produces exactly one undo step tagged with `origin = cs.author`. The `workflow` prop remains
seed-only; use `replace` to push a new document from the host.

A change never lands under a running simulation. If the user is simulating when `propose`, `apply` or
`replace` is called (or when they **Accept** a staged proposal), the editor leaves simulation first and the
run is discarded. A rejected change set (for example a `stale` one) leaves the simulation running.

```ts
const handle = editorRef.current!;
const { contentRevision } = handle.getSnapshot();
const result = handle.apply({ ...changeSet, baseRevision: contentRevision });
if (result.status === 'rejected' && result.error.code === 'stale') askAgentToRetry();
```

## Review UX

- **One proposal at a time.** A new `propose` replaces the staged proposal; the old one resolves as
  `'withdrawn'`.
- **Preview.** The canvas shows the proposal on top of the current document: added elements as dashed
  ghosts, modified and removed elements marked. The canvas stays editable, but proposal elements cannot
  be edited. Clicking a changed element shows a read-only before/after view in the review bar.
- **Moving nodes during review.** Dragging, arrow keys and **Tidy up** work as usual, and Accept, Reject and
  staleness keep the result. Accept commits the layout shown on the canvas: existing nodes where the user left
  them, also when the proposal renames them, and added nodes at their proposed place. An added node cannot be
  moved until it is accepted.
- **Review bar.** A floating "Proposed changes" panel at the bottom of the canvas shows the summary, author,
  change counts and a validation delta ("introduces N / fixes M", using built-in validation plus
  `spi.validate`). **Accept** does the same as calling `apply` with the staged change set; **Reject** discards the proposal.
- **Staleness.** Any content edit makes the staged proposal stale, including undo and redo. Layout-only
  edits do not. A stale proposal shows "Out of date" and can only be **Dismiss**ed.
- **Applied changes are selected.** After a change set is applied (via `apply` or Accept), the elements it
  added or modified become the canvas selection, replacing any previous selection, exactly as if the user
  had ctrl-clicked each one. If only one element changed, the properties panel shows it. A change set that
  only removes elements clears the selection. Clear the selection like any other: click empty canvas or
  press Esc. Pressing Delete removes the selected changes, as one undoable step. Undo restores the
  selection from before the apply, and redo selects the applied changes again. With
  `highlightApplied={false}` applying a change set leaves the current selection as it is.
- **Layout of applied changes.** `appliedChangeLayout` controls how change sets are laid out:
  - `'place'` (default): only new nodes are positioned, next to their neighbours, and existing nodes never
    move.
  - `'tidy'`: whenever a change set adds, removes or re-points nodes or edges, the whole graph is
    auto-laid-out, like the toolbar's **Tidy up**. The tidied layout is what the proposal preview shows, and
    Accept or `apply` commits the change and the tidy as one undo step. Renames and config changes never move
    nodes. Nodes the user moves during the review stay where they were put, and the rest get the tidied layout;
    **Tidy up** during the review returns every node to the tidied layout. If the proposal becomes stale, the
    canvas shows the document's own layout again.

  Layout is not content, so either setting leaves `contentRevision` unchanged. Expose it as a user preference
  if your users differ in how much they want an agent to rearrange their graph.

```tsx
<WorkflowEditor ref={editorRef} workflow={seed} highlightApplied={false} appliedChangeLayout="tidy" />
```

A staged proposal that adds a Wait node before End: the new node and edges are dashed ghosts, and the
removed edge is drawn dashed in red.

![Staged proposal with the review bar](images/ai-assisted-editing/after-proposal-staged.png)

Clicking a changed element shows its before/after in the review bar:

![Proposal details in the review bar](images/ai-assisted-editing/after-proposal-details.png)

After Accept, the change is one undo step and the changed elements are selected:

![Applied change selected](images/ai-assisted-editing/after-accepted-highlight.png)

A user content edit makes the proposal stale. Only Dismiss remains, and the overlay is greyed out:

![Stale proposal](images/ai-assisted-editing/after-proposal-stale.png)

## Context actions

Context menus are the place to start AI work from the canvas. `spi.contextActions` is called each time a
menu opens. It receives a `FlowContext` and returns the host items, which are shown below the built-in
Clone/Delete items. Flow never shows a prompt itself: open your own UI from `onSelect`, anchored at
`screenPosition`.

| Surface | Opened by | Target |
|---|---|---|
| Canvas background | Right-click | `{ kind: 'canvas', flowPosition }` |
| Node | Right-click; ContextMenu key or Shift+F10 when focused | `{ kind: 'node', nodeId }` |
| Edge | Right-click; ContextMenu key or Shift+F10 when focused | `{ kind: 'edge', edgeId }` |
| Inside a multi-selection | Right-click on a selected element | `{ kind: 'selection', nodeIds, edgeIds }` |
| Problems panel row | Right-click; the row's "⋯" button | `{ kind: 'problem', problem }` |

```tsx
const spi: EditorSpi = {
  contextActions: (context) => [
    {
      id: 'ask-ai',
      label: context.target.kind === 'problem' ? 'Ask AI to fix this' : 'Ask AI…',
      onSelect: (chosen) => openPrompt({
        anchor: chosen.screenPosition,
        // Use the revision the user was looking at as the change set's base.
        onSubmit: async (text) => editorRef.current?.propose(
          await agent.proposeChange({ text, context: chosen, baseRevision: chosen.contentRevision })),
      }),
    },
  ],
};
```

- **Read-only editors:** built-in items are hidden but host items are shown. Check `context.readOnly` to
  hide your own items as well.
- **Interactivity lock:** when the canvas interactivity lock is on, built-in items are hidden and host items
  are still shown.
- **Simulation:** no menus open while simulating.
- **Problems "⋯" button:** disabled while simulating, and when `contextActions` returns no items for that
  row.
- **Nothing to show:** if neither Flow nor the host has an item, no menu opens.
- **Fresh items:** `contextActions` runs on every opening, so items can depend on the current state, for
  example to hide AI actions while an agent is busy. It is also called, with errors silenced, to decide
  whether a Problems row's "⋯" button is enabled.
- **Errors:** if `contextActions` throws or returns something invalid, Flow logs it and still shows the
  built-in items. If an `onSelect` throws, the error is logged and the menu closes.

![Node menu with host actions](images/context-actions/after-node-menu.png)

![Problems row menu](images/context-actions/after-problem-menu.png)

## Live Action Type catalog

The editor loads `spi.actionTypes` once for the whole editor. To change the catalog, for example after an
agent creates an Action Type, pass a new array or provider function. The editor reloads it without a
remount, and while a provider function loads it keeps the previous list visible. A catalog that loaded empty
shows a free-form Action Type field and marks every referenced Action Type as unresolved.

```tsx
const [catalog, setCatalog] = useState<ActionTypeDescriptor[]>(initialCatalog);
const spi = useMemo<EditorSpi>(() => ({
  actionTypes: catalog,
  openActionType: ({ value, resolved }) => (resolved ? openEditor(value) : openCreateDialog(value)),
}), [catalog]);
// Later, when Axiom reports a new Action Type:
setCatalog(previous => [...previous, created]);
```

- **Unresolved references:** once the catalog has loaded, an action node whose Action Type is not in it shows
  a "?" marker, and the Properties panel says "Not in the catalog yet". Both disappear as soon as the catalog
  includes the value. Built-in validation does not report unknown Action Types; use `spi.validate` if you
  want a problem.
- **Opening your editor:** when `openActionType` is provided, the Properties panel shows **Open** (or
  **Create…** for an unresolved value) next to the Action Type field. This also applies in read-only
  editors. To offer the same from the canvas, add a host item with `contextActions`.

![Unresolved Action Type marked on the canvas and in the panel](images/action-type-catalog/after-unresolved.png)

## Events

- `onChange(workflow, { contentRevision, origin })` — `origin` is `'user'`, `'host'` or `agent:<name>`.
  Accepting a proposal fires `onChange` once, with the agent origin.
- `onProposalResolved(id, outcome)` — `outcome` is `'accepted'`, `'rejected'`, `'stale'` or `'withdrawn'`.
  `'stale'` fires at the moment of invalidation.
- `onSelectionChange({ nodeIds, edgeIds })` — fires only when the selection actually changes; useful for
  opening related host tabs or giving the agent "user is looking at X" context.

```tsx
<WorkflowEditor ref={editorRef} workflow={seed}
    onChange={(workflow, { contentRevision, origin }) => save(workflow, contentRevision, origin)}
    onProposalResolved={(id, outcome) => agent.notify(id, outcome)}
    onSelectionChange={({ nodeIds, edgeIds }) => agent.setFocus(nodeIds, edgeIds)} />
```

## Read-only behaviour

In a read-only editor, `propose` renders the preview without the review bar, which is useful for displaying
a diff. `apply` is refused with the code `read-only`.

```ts
const result = readOnlyRef.current!.apply(changeSet);
// { status: 'rejected', error: { code: 'read-only', reason: '...' } }
```

## Limitations

- **Placement of added nodes.** Added nodes without a position are placed next to their neighbours
  without moving existing nodes. This can produce edges that look like loop-backs; use **Tidy up**, or
  `appliedChangeLayout="tidy"`, to re-layout.
- **Stale overlays.** A stale proposal's overlay is diffed against the current document, so while it is
  shown greyed out the user's own later edits also appear as changes.
- **Snapshot problems.** The `problems` in `getSnapshot()` may lag by one render after a handle dispatch
  (`propose`, `apply`, `replace`).
