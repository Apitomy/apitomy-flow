import { test, expect, changes, ready } from './test.ts';

const node = (editor: import('@playwright/test').Locator, id: string) => editor.locator(`.react-flow__node[data-id="${id}"]`);

test('a staged proposal previews, accepts as one undo step and selects the change', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose change' }).click();
    const bar = editor.getByRole('region', { name: 'Proposed changes' });
    await expect(bar).toContainText('Add a wait before End');
    await expect(bar).toContainText('+1 node');
    await expect(node(editor, 'w')).toHaveClass(/flow-proposal--added/);
    await node(editor, 'w').click();
    await expect(bar.getByRole('group', { name: 'Proposed change to w' })).toContainText('PT1M');
    await bar.getByRole('button', { name: 'Accept' }).click();
    await expect(bar).toBeHidden();
    await expect(node(editor, 'w')).toHaveClass(/\bselected\b/);
    await expect(node(editor, 'w')).not.toHaveClass(/flow-applied/);
    await expect(editor.getByTestId('proposal-resolutions')).toHaveText('["cs-1:accepted"]');
    await editor.getByRole('button', { name: 'Undo', exact: true }).click();
    await expect(node(editor, 'w')).toHaveCount(0);
});

test('a user edit makes a staged proposal stale and it can only be dismissed', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose change' }).click();
    await node(editor, 'a').click();
    await page.keyboard.press('Delete');
    const bar = editor.getByRole('region', { name: 'Proposed changes' });
    await expect(bar).toContainText('Out of date');
    await expect(bar.getByRole('button', { name: 'Accept' })).toHaveCount(0);
    await expect(editor.getByTestId('proposal-resolutions')).toHaveText('["cs-1:stale"]');
    await bar.getByRole('button', { name: 'Dismiss' }).click();
    await expect(bar).toBeHidden();
});

test('a node dragged while a proposal is staged moves on the canvas and stays there after Accept', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose change' }).click();
    const bar = editor.getByRole('region', { name: 'Proposed changes' });
    await expect(bar).toBeVisible();
    const action = node(editor, 'a');
    const before = (await action.boundingBox())!;
    await page.mouse.move(before.x + before.width / 2, before.y + before.height / 2);
    await page.mouse.down();
    await page.mouse.move(before.x + before.width / 2 + 40, before.y + before.height / 2 + 60, { steps: 10 });
    // The canvas follows the pointer while the drag is still in progress.
    await expect.poll(async () => (await action.boundingBox())!.y - before.y).toBeGreaterThan(40);
    await page.mouse.up();
    await expect.poll(async () => (await changes(editor)).length).toBe(1);
    const moved = (await changes(editor))[0].nodes.find(item => item.id === 'a')!.position;
    await expect(bar).not.toContainText('Out of date');
    await bar.getByRole('button', { name: 'Accept' }).click();
    await expect.poll(async () => (await changes(editor)).length).toBe(2);
    const accepted = (await changes(editor))[1];
    expect(accepted.nodes.map(item => item.id)).toContain('w');
    expect(accepted.nodes.find(item => item.id === 'a')!.position).toEqual(moved);
});

test('a node that a staged proposal renames can be dragged and clicked', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose rename' }).click();
    const bar = editor.getByRole('region', { name: 'Proposed changes' });
    await expect(node(editor, 'renamed')).toHaveClass(/flow-proposal--added/);
    const box = (await node(editor, 'a').boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 40, y + 60, { steps: 10 });
    await page.mouse.up();
    await expect.poll(async () => (await changes(editor)).length).toBe(1);
    const moved = (await changes(editor))[0].nodes.find(item => item.id === 'a')!.position;
    await page.mouse.click(x + 40, y + 60);
    await expect(bar.getByRole('group', { name: 'Proposed change to a' })).toContainText('renamed');
    await bar.getByRole('button', { name: 'Accept' }).click();
    await expect.poll(async () => (await changes(editor)).length).toBe(2);
    expect((await changes(editor))[1].nodes.find(item => item.id === 'renamed')!.position).toEqual(moved);
});

test('rejecting removes the ghosts and stale change sets are refused with a code', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose stale change' }).click();
    await expect(editor.getByTestId('handle-results')).toContainText('\\"code\\":\\"stale\\"');
    await editor.getByRole('button', { name: 'Propose change' }).click();
    await editor.getByRole('region', { name: 'Proposed changes' }).getByRole('button', { name: 'Reject' }).click();
    await expect(node(editor, 'w')).toHaveCount(0);
    await expect(editor.getByTestId('proposal-resolutions')).toHaveText('["cs-1:rejected"]');
});

test('an applied change set is selected and clicking the canvas clears it', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Apply change' }).click();
    await expect(node(editor, 'w')).toHaveClass(/\bselected\b/);
    await expect(node(editor, 'w')).not.toHaveClass(/flow-applied/);
    await editor.locator('.react-flow__pane').click({ position: { x: 10, y: 10 } });
    await expect(node(editor, 'w')).not.toHaveClass(/\bselected\b/);
});

test('the review bar never covers the canvas toolbar', async ({ page }) => {
    await page.goto('/?ai');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.getByRole('button', { name: 'Propose change' }).click();
    const bar = editor.getByRole('region', { name: 'Proposed changes' });
    await expect(bar).toBeVisible();
    // Playwright's click() fails if another element would receive the click, proving the toolbar is reachable.
    await editor.getByRole('button', { name: 'Tidy up' }).click();
    const undo = editor.getByRole('button', { name: 'Undo', exact: true });
    await expect(undo).toBeEnabled();
    await undo.click();
    await expect(bar).toBeVisible();
});
