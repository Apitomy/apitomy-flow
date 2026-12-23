import { test, expect, ready, changes } from './test.ts';

test('assignees accept suggested and free-text names and expressions', async ({ page }) => {
    await page.goto('/?catalog');
    const editor = page.getByTestId('one');
    await ready(editor);
    await editor.locator('.react-flow__node[data-id="h"]').click();
    const stored = async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'h')?.config.assignees;
    const add = editor.getByRole('button', { name: '+ Add assignee' });
    const entry = (n: number) => editor.getByLabel(`Assignee ${n}`, { exact: true });

    await add.click();
    await entry(1).fill("o'brien");
    await expect.poll(stored).toEqual(["'o\\'brien'"]);
    await expect(entry(1)).toHaveValue("o'brien");
    await expect(editor.locator('datalist option[value="alice"]')).toHaveCount(1);

    // An expression that starts as a literal must not flip back to a name while it is typed.
    await add.click();
    await editor.getByLabel('Assignee 2 kind').selectOption('expression');
    await entry(2).pressSequentially("'team-' += context.team");
    await expect.poll(stored).toEqual(["'o\\'brien'", "'team-' += context.team"]);

    // Removing a row keeps the remaining row's kind and text.
    await editor.getByTitle('Remove assignee').first().click();
    await expect.poll(stored).toEqual(["'team-' += context.team"]);
    await expect(editor.getByLabel('Assignee 1 kind')).toHaveValue('expression');

    await editor.getByTitle('Remove assignee').click();
    await expect.poll(stored).toBeUndefined();
});

test('the viewer shows assignees on a parked human task and in its details', async ({ page }) => {
    await page.goto('/?viewers');
    const task = page.getByTestId('viewer').locator('.react-flow__node[data-id="h"]');
    await expect(task).toContainText('alice, bob');
    await task.click();
    const row = page.getByTestId('viewer').locator('.workflow-viewer__context-entry').filter({ hasText: 'Assignees' });
    await expect(row).toContainText('alice, bob');
});
