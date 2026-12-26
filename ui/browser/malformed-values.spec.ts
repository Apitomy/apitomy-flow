import { test, expect, changes, field, ready } from './test.ts';
import { malformedWorkflow, workflow } from './fixtures.ts';

test('the editor shows malformed values and keeps them when a neighbour is edited', async ({ page }) => {
    await page.goto('/?malformed');
    const editor = page.getByTestId('one');
    await ready(editor);
    await expect(editor.locator('.react-flow__node[data-id="h"]')).toContainText('{"duration":"PT1H"}');
    await expect(editor.locator('.edge-condition-badge').filter({ hasText: '{"text":"next"}' })).toBeVisible();
    await expect(editor.locator('.problems-panel')).toContainText('config.timeout must be a string');
    for (const id of ['s', 'h', 'a']) {
        await editor.locator(`.react-flow__node[data-id="${id}"]`).click();
        await expect(field(editor, 'Node ID')).toHaveValue(id);
    }
    expect(await changes(editor)).toEqual([]);

    await editor.locator('.properties-panel__inputs-list input[value="kept"]').fill('renamed');
    const expected = malformedWorkflow();
    Object.assign(expected.nodes[1].config, { outputs: [null, { name: 'renamed' }] });
    await expect.poll(async () => (await changes(editor)).at(-1)).toEqual(expected);
});

test('a change set that introduces a malformed value is rejected', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Apply malformed change' }).click();
    await expect(editor.getByTestId('handle-results')).toContainText('config.timeout must be a string');
    await ready(editor);
    expect(await changes(editor)).toEqual([]);
});

test('a document whose nodes are malformed locks the editor until it is undone', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose change' }).click();
    await expect(editor.locator('.flow-proposal-bar')).toBeVisible();
    await editor.getByRole('button', { name: 'Replace with malformed nodes' }).click();
    await expect(editor.locator('.workflow-editor--readonly')).toBeVisible();
    await expect(editor.locator('.react-flow__node[data-id="h"]')).toBeVisible();
    await editor.getByRole('button', { name: 'Undo', exact: true }).click();
    await expect(editor.locator('.workflow-editor--readonly')).toHaveCount(0);
    await expect.poll(async () => (await changes(editor)).at(-1)).toEqual(workflow());
});

test('the viewers show malformed values', async ({ page }) => {
    await page.goto('/?viewers&malformed');
    for (const id of ['viewer', 'diff']) {
        const viewer = page.getByTestId(id);
        await expect(viewer.locator('.react-flow__node')).toHaveCount(4);
        await expect(viewer.locator('.react-flow__node[data-id="h"]')).toContainText('{"duration":"PT1H"}');
    }
    const viewer = page.getByTestId('viewer');
    await viewer.locator('.react-flow__node[data-id="a"]').click();
    await viewer.getByRole('button', { name: 'Definition', exact: true }).click();
    await expect(viewer.locator('.workflow-viewer__context')).toContainText('kept');
});

test('non-finite numbers and an invalid validator result leave the editor usable', async ({ page }) => {
    const ignored = page.waitForEvent('console', message => message.text().includes('must return an array of problems'));
    await page.goto('/?nonfinite&badValidator');
    const editor = page.getByTestId('one');
    await ready(editor);
    await ignored;
    await expect(editor.locator('.problems-panel')).toContainText('config.x-limit must be a finite number');
    await editor.locator('.react-flow__node[data-id="s"]').click();
    const defaultValue = editor.locator('.properties-panel').getByPlaceholder('{ "key": "value" }', { exact: true });
    await defaultValue.fill('{"a":1e999}');
    await expect(defaultValue).toHaveValue('{"a":1e999}');
    await expect.poll(async () => (await changes(editor)).at(-1)?.nodes[0].config)
        .toEqual({ inputs: [{ name: 'payload', type: 'object', defaultValue: '{"a":1e999}' }] });
});

test('the viewers show a workflow with a non-finite number', async ({ page }) => {
    await page.goto('/?viewers&nonfinite');
    for (const id of ['viewer', 'diff']) {
        await expect(page.getByTestId(id).locator('.react-flow__node')).toHaveCount(4);
    }
});
