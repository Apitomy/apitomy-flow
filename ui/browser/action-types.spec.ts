import type { Locator, Page } from '@playwright/test';
import { test, expect, ready, changes, field } from './test.ts';
import { workflow, configuredWorkflow } from './fixtures.ts';

for (const count of [8, 9]) {
    test(`Action Type catalog with ${count} entries preserves filtering, selection and custom creation`, async ({ page }) => {
        await page.goto(`/?async&actionCount=${count}`);
        const editor = page.getByTestId('one');
        await ready(editor);
        await editor.locator('.react-flow__node[data-id="a"]').click();
        await editor.getByRole('button', { name: 'Resolve action catalog', exact: true }).click();
        const input = editor.getByRole('textbox', { name: 'Type to filter' });
        await expect(input).toHaveAttribute('placeholder', count > 8
            ? 'Filter action types...' : 'Select or type an action type');
        await input.fill('NOTIFICATION');
        await expect(page.getByRole('option', { name: /^Action 0/ })).toBeVisible();
        await expect(page.getByRole('option', { name: /^Action [0-9]/ })).toHaveCount(count > 8 ? 1 : 8);
        await page.getByRole('option', { name: /^Action 0/ }).click();
        await expect(input).toHaveValue('Action 0');
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config.actionType)
            .toBe('action.0');

        await input.fill('host.custom');
        await expect(page.getByRole('option', { name: /^Action [0-9]/ })).toHaveCount(count > 8 ? 0 : 8);
        await page.getByRole('option', { name: 'Use custom type "host.custom"', exact: true }).click();
        await expect(input).toHaveValue('host.custom');
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config.actionType)
            .toBe('host.custom');
        await editor.getByRole('button', { name: 'Clear action type' }).click();
        await expect(input).toHaveValue('');
        await expect(input).toBeFocused();
    });
}

test.describe('choosing the current Action Type', () => {
    const original = configuredWorkflow().nodes.find(node => node.id === 'a')!.config;

    /** Opens the configured action node and returns the locators the scenarios share. */
    async function open(page: Page, url = '/?catalog&configured') {
        await page.goto(url);
        const editor = page.getByTestId('one');
        await ready(editor);
        await editor.locator('.react-flow__node[data-id="a"]').click();
        return { editor, input: editor.getByRole('textbox', { name: 'Type to filter' }) };
    }

    /** No notification or undo step so far, and the next edit still carries the untouched configuration. */
    async function expectUntouched(editor: Locator, config: unknown = original) {
        await expect(editor.getByRole('button', { name: 'Undo', exact: true })).toBeDisabled();
        expect(await changes(editor)).toEqual([]);
        await field(editor, 'Name').fill('Renamed');
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a'))
            .toMatchObject({ name: 'Renamed' });
        expect((await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config).toEqual(config);
    }

    test('by mouse changes nothing', async ({ page }) => {
        const { editor, input } = await open(page);
        await input.click();
        await page.getByRole('option', { name: 'No-op', exact: true }).click();
        await expect(page.getByRole('listbox')).toHaveCount(0);
        await expect(input).toBeFocused();
        await expect(input).toHaveValue('No-op');
        await expectUntouched(editor);
    });

    test('by keyboard changes nothing', async ({ page }) => {
        const { editor, input } = await open(page);
        await input.click();
        await page.keyboard.press('ArrowDown');
        await page.keyboard.press('ArrowDown');
        await expect(page.getByRole('option', { name: 'No-op', exact: true })).toBeFocused();
        await page.keyboard.press('Enter');
        await expect(page.getByRole('listbox')).toHaveCount(0);
        await expect(input).toBeFocused();
        await expectUntouched(editor);
    });

    test('as the custom option of an unresolved type changes nothing', async ({ page }) => {
        const { editor, input } = await open(page, '/?catalog');
        await input.click();
        await input.fill('noop');
        await page.getByRole('option', { name: 'Use custom type "noop"', exact: true }).click();
        await expect(page.getByRole('listbox')).toHaveCount(0);
        await expect(input).toBeFocused();
        await expectUntouched(editor, workflow().nodes.find(node => node.id === 'a')!.config);
    });

    test('a different type still resets, and clearing filter text without a type changes nothing', async ({ page }) => {
        const { editor, input } = await open(page);
        await input.click();
        await page.getByRole('option', { name: 'HTTP', exact: true }).click();
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config)
            .toEqual({ 'x-config': 'keep', actionType: 'http', inputs: {}, outputs: [] });
        const clear = editor.getByRole('button', { name: 'Clear action type' });
        await clear.click();
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config.actionType)
            .toBe('');
        // Values added while no type is set must survive clearing leftover filter text.
        await editor.getByRole('button', { name: '+ Add output', exact: true }).click();
        await expect.poll(async () => (await changes(editor)).at(-1)?.nodes.find(node => node.id === 'a')?.config.outputs)
            .toHaveLength(1);
        const before = await changes(editor);
        await input.fill('partial');
        await clear.click();
        await expect(input).toHaveValue('');
        await expect(input).toBeFocused();
        expect(await changes(editor)).toEqual(before);
    });
});
