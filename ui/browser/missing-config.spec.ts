import type { Locator, Page } from '@playwright/test';
import { test, expect, changes, field } from './test.ts';
import { bareWorkflow } from './fixtures.ts';

const TYPES = ['start', 'action', 'human-task', 'receive-event', 'wait', 'end'];

/** Selects every node and checks that the properties panel shows it. */
async function inspectAll(editor: Locator): Promise<void> {
    await expect(editor.locator('.react-flow__node')).toHaveCount(TYPES.length);
    for (const type of TYPES) {
        await editor.locator(`.react-flow__node[data-id="${type}"]`).click();
        await expect(field(editor, 'Node ID')).toHaveValue(type);
        await expect(field(editor, 'Name')).toHaveValue('');
    }
}

async function open(page: Page, query: string): Promise<Locator> {
    await page.goto(query);
    return page.getByTestId('one');
}

for (const kind of ['missing', 'null'] as const) {
    test(`editor shows, edits and simulates every node type with ${kind} config and name`, async ({ page }) => {
        const editor = await open(page, `/?bare=${kind}&catalog&echo`);
        await inspectAll(editor);
        // Showing and selecting nodes is not an edit.
        expect(await changes(editor)).toEqual([]);
        await expect(editor.getByRole('button', { name: 'Undo', exact: true })).toBeDisabled();

        await editor.locator('.react-flow__node[data-id="wait"]').click();
        await editor.locator('.properties-panel__field').filter({ hasText: 'Duration' }).locator('input').fill('PT1M');
        const expected = bareWorkflow(kind);
        Object.assign(expected.nodes[4], { config: { duration: 'PT1M' } });
        // Only the edited node gains a config; the others stay exactly as authored.
        await expect.poll(async () => (await changes(editor)).at(-1)).toEqual(expected);

        await editor.getByRole('switch', { name: /Simulate routing/ }).click({ force: true });
        const panel = editor.locator('.simulation-panel');
        await panel.locator('.simulation-panel__primary').first().click();
        await panel.getByRole('button', { name: 'Run', exact: true }).click();
        await expect(editor.locator('.react-flow__node[data-id="action"]')).toHaveClass(/flow-sim-node-blocked/);
        await expect(panel).toContainText('Blocked');
    });

    test(`handle.replace() accepts ${kind} config and name`, async ({ page }) => {
        const editor = await open(page, `/?replace=${kind}&catalog`);
        await expect(editor.locator('.react-flow__node')).toHaveCount(4);
        await page.getByRole('button', { name: 'Replace through handle' }).click();
        await inspectAll(editor);
        expect(await changes(editor)).toEqual([bareWorkflow(kind)]);
    });

    test(`viewers show every node type with ${kind} config and name`, async ({ page }) => {
        await page.goto(`/?viewers&bare=${kind}`);
        const viewer = page.getByTestId('viewer');
        const diff = page.getByTestId('diff');
        await expect(viewer.locator('.react-flow__node')).toHaveCount(TYPES.length);
        for (const mode of ['State', 'Definition']) {
            for (const type of TYPES) {
                await viewer.locator(`.react-flow__node[data-id="${type}"]`).click();
                await viewer.getByRole('button', { name: mode, exact: true }).click();
                await expect(viewer.locator('.workflow-viewer__context-header')).toContainText(type);
            }
        }
        // Positions are absent, so auto-layout must still spread the nodes out.
        const lefts = await viewer.locator('.react-flow__node').evaluateAll(nodes =>
            nodes.map(node => Math.round(node.getBoundingClientRect().left)));
        expect(new Set(lefts).size).toBe(TYPES.length);
        // Omitted, null and empty configs mean the same thing.
        await expect(diff.locator('.workflow-diff-viewer__summary')).toContainText('~0');
        await diff.locator('.react-flow__node[data-id="human-task"]').click();
        await expect(diff.locator('.workflow-diff-viewer__detail')).toContainText('No field-level changes.');
        await page.getByRole('button', { name: 'Update viewers' }).click();
        await expect(diff.locator('.workflow-diff-viewer__summary')).toContainText('~1');
    });
}
