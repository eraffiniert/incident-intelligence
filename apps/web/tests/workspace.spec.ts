import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

async function openDemo(page: Page) {
  await page.goto('/');
  await page.getByRole('button', { name: 'Launch demo' }).click();
  await expect(page.getByRole('heading', { name: 'Checkout degradation', level: 1 })).toBeVisible();
}

function workspaceNav(page: Page) {
  return page.getByRole('navigation', { name: 'Workspace navigation' });
}

test('replays checkout evidence, retains old analyses and opens cited originals', async ({ page }) => {
  await openDemo(page);
  const workspace = page.url();
  await expect(page.getByText('Step 1 of 6 · 2 observations released')).toBeVisible();
  await page.getByRole('button', { name: 'Run analysis' }).click();
  await expect(page.getByRole('heading', { name: 'Connection pool saturation' })).toBeVisible();
  await expect(page.getByText('Low confidence').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Tool trace' })).toBeVisible();
  const firstRun = page.url();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Connection pool saturation' })).toBeVisible();
  await page.goto(workspace);
  for (const [step, observations] of [[2, 4], [3, 6], [4, 8]]) {
    await page.getByRole('button', { name: 'Release next evidence' }).click();
    await expect(page.getByText('Step ' + step + ' of 6 · ' + observations + ' observations released')).toBeVisible();
  }
  await page.getByRole('button', { name: 'Run analysis' }).click();
  await expect(page.getByText('High confidence')).toBeVisible();
  const hypothesis = page.getByRole('article').filter({ hasText: 'Connection pool saturation' });
  const citation = hypothesis.getByRole('button', { name: 'E-007', exact: true });
  await citation.click();
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByText('max_connections: 50 -> 5', { exact: false })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(drawer).toBeHidden();
  await expect(citation).toBeFocused();
  await page.goto(firstRun);
  await expect(page.getByText('Outdated snapshot', { exact: true })).toBeVisible();
  await expect(page.getByText('Low confidence').first()).toBeVisible();
});

test('records an incident, original evidence and operator transition', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'New incident' }).click();
  let editor = page.getByRole('dialog');
  await editor.getByLabel('Incident title').fill('Synthetic inventory report');
  await editor.getByLabel('Service').fill('inventory-api');
  await editor.getByLabel('Severity').selectOption('SEV3');
  await editor.getByRole('button', { name: 'Create incident' }).click();
  await expect(page.getByRole('heading', { name: 'Synthetic inventory report' })).toBeVisible();

  await workspaceNav(page).getByRole('link', { name: 'Evidence' }).click();
  await page.getByRole('button', { name: 'Add evidence' }).click();
  editor = page.getByRole('dialog');
  await editor.getByLabel('Summary').fill('Synthetic inventory log');
  await editor.getByLabel('Source').fill('Synthetic application');
  await editor.getByLabel('Original content').fill('<b id="synthetic-tag">Literal evidence</b>');
  await editor.getByRole('button', { name: 'Save evidence' }).click();
  await page.getByRole('button', { name: 'E-M001 Synthetic inventory log' }).click();
  await expect(page.getByRole('dialog').getByText('<b id="synthetic-tag">Literal evidence</b>')).toBeVisible();
  await expect(page.locator('#synthetic-tag')).toHaveCount(0);
  await page.getByRole('button', { name: 'Close dialog' }).click();

  await page.getByRole('button', { name: 'Update status' }).click();
  editor = page.getByRole('dialog');
  await editor.getByLabel('Reason').fill('Reviewed the initial observation.');
  await editor.getByRole('button', { name: 'Confirm status change' }).click();
  await expect(page.getByText('Triaged', { exact: true })).toBeVisible();
  await workspaceNav(page).getByRole('link', { name: 'Timeline' }).click();
  await expect(page.getByText('Detected → Triaged: Reviewed the initial observation.')).toBeVisible();

  await page.getByRole('link', { name: 'All incidents' }).click();
  await page.getByLabel('Search').fill('inventory');
  await page.getByRole('combobox', { name: 'Status', exact: true }).selectOption('TRIAGED');
  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('SEV3');
  await expect(page.getByRole('link', { name: /Synthetic inventory report/ })).toBeVisible();
  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('SEV4');
  await expect(page.getByText('No matching incidents')).toBeVisible();
  await page.getByRole('button', { name: 'Reset' }).click();
  await expect(page.getByRole('link', { name: /Synthetic inventory report/ })).toBeVisible();
});

test('fits the workspace at phone, tablet and desktop sizes and checks accessibility', async ({ page }, testInfo) => {
  await openDemo(page);
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(page.getByRole('button', { name: 'Run analysis' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.map(({ id, nodes }) => ({ id, targets: nodes.map((node) => node.target) }))).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('workspace.png'), fullPage: true });
});
