import { test, expect, changes, ready, completeGraphs } from './test.ts';

test('a human-task timeout shows a port whose drawn edge is exported with isTimeout', async ({ page }) => {
    await page.goto('/');
    const editor = page.getByTestId('one');
    await ready(editor);
    const task = editor.locator('.react-flow__node[data-id="h"]');
    const port = task.locator('.react-flow__handle[data-handleid="timeout"]');
    await task.click();
    await expect(port).toHaveCount(0);

    const timeout = editor.getByLabel('Timeout (ISO 8601, optional)');
    await timeout.fill('PT4H');
    await expect(port).toBeVisible();
    await expect(task).toContainText('PT4H');
    await expect(editor.locator('.properties-panel')).toContainText('when nobody completes the task in time');

    await port.dragTo(editor.locator('.react-flow__node[data-id="a"] .react-flow__handle.target'));
    const edge = editor.getByRole('group', { name: 'Edge from h to a', exact: true });
    await expect(editor.locator('.react-flow__edge')).toHaveCount(4);
    await expect(edge.locator('.react-flow__edge-path')).toHaveCSS('stroke-dasharray', '6px, 4px');
    await expect(editor.locator('.edge-condition-badge.is-timeout')).toContainText('timeout');

    const exported = (await changes(editor)).at(-1)!;
    expect(exported.nodes.find(node => node.id === 'h')?.config).toMatchObject({ timeout: 'PT4H' });
    expect(exported.edges.filter(item => item.source === 'h')).toEqual([
        { id: 'he', source: 'h', target: 'e', priority: 0, isDefault: false },
        { id: expect.any(String), source: 'h', target: 'a', priority: 0, isDefault: false, isTimeout: true },
    ]);
    completeGraphs(await changes(editor));

    await editor.locator('.edge-condition-badge.is-timeout').click();
    await expect(editor.locator('.properties-panel__header')).toHaveText('Timeout Edge');
});

test('clearing a timeout keeps its edge selectable and deletable', async ({ page }) => {
    await page.goto('/');
    const editor = page.getByTestId('one');
    await ready(editor);
    const task = editor.locator('.react-flow__node[data-id="h"]');
    await task.click();
    const timeout = editor.getByLabel('Timeout (ISO 8601, optional)');
    await timeout.fill('PT4H');
    await task.locator('.react-flow__handle[data-handleid="timeout"]')
        .dragTo(editor.locator('.react-flow__node[data-id="a"] .react-flow__handle.target'));
    await expect(editor.locator('.react-flow__edge')).toHaveCount(4);
    await task.click();
    await timeout.fill('');
    const edge = editor.getByRole('group', { name: 'Edge from h to a', exact: true });
    await expect(task).not.toContainText('PT4H');
    await expect(edge.locator('.react-flow__edge-path')).toBeVisible();
    await edge.focus();
    await page.keyboard.press('Enter');
    await page.keyboard.press('Delete');
    await expect(editor.locator('.react-flow__edge')).toHaveCount(3);
    await expect(task.locator('.react-flow__handle[data-handleid="timeout"]')).toHaveCount(0);
});

test('the timeout label focuses its own editor when two editors show the same node', async ({ page }) => {
    await page.goto('/?two');
    for (const id of ['one', 'two']) {
        const editor = page.getByTestId(id);
        await ready(editor);
        await editor.locator('.react-flow__node[data-id="h"]').click();
    }
    for (const id of ['one', 'two']) {
        const panel = page.getByTestId(id).locator('.properties-panel');
        await panel.getByText('Timeout (ISO 8601, optional)').click();
        await expect(panel.locator('input[placeholder^="e.g. PT1H"]')).toBeFocused();
    }
});
