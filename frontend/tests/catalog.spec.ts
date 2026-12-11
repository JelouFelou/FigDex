import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import path from 'node:path';

test('a theme opens useful year groups before its complete figure gallery', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: true, syncing: false, error: null, figures: 3,
  } }));
  await page.route('**/api/v1/catalog/tree?*', route => route.fulfill({ json: {
    folder: { id: 2, name: 'Dreamzzz', parent_id: null, total: 3, direct_figures: 3,
      owned_original: 0, owned_replica: 0, year_from: 2023, year_to: 2024,
      children: 0, cover_ids: [], cover_url: null, hidden: false },
    breadcrumbs: [{ id: 2, name: 'Dreamzzz' }], children: [], total: 3,
    years: [2023, 2024].map(year => ({ name: String(year), year, total: year === 2023 ? 2 : 1,
      owned_original: 0, owned_replica: 0, cover_ids: [] })),
    characters: [], owned_child_count: 0, hidden_child_count: 0, grouping: 'years',
  } }));
  await page.route('**/api/v1/catalog/browse?*', route => route.fulfill({ json: {
    items: [{ provider: 'rebrickable', external_id: 'fig-1', name: 'Dream figure', image_url: null }],
    total: 1, next_page: null,
  } }));
  await page.goto('/?catalog=1&folder=2');
  await expect(page.locator('.catalog-explorer-tabs button')).toHaveText([
    'Wszystkie figurki', 'Lata',
  ]);
  await expect(page.locator('.catalog-explorer-tabs button').nth(1)).toHaveClass(/active/);
  await expect(page.locator('.catalog-folder-card')).toHaveCount(2);
  await expect(page.locator('.catalog-card')).toHaveCount(0);
  await page.locator('.catalog-folder-card', { hasText: '2023' }).click();
  await expect(page.locator('.catalog-card')).toHaveCount(1);
  await expect(page).toHaveURL(/year=2023/);
  await page.goBack();
  await expect(page.locator('.catalog-folder-card')).toHaveCount(2);
});

test('a leaf without meaningful groups opens its figure gallery directly', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: true, syncing: false, error: null, figures: 1,
  } }));
  await page.route('**/api/v1/catalog/tree?*', route => route.fulfill({ json: {
    folder: { id: 3, name: 'One year', parent_id: null, total: 1, direct_figures: 1,
      owned_original: 0, owned_replica: 0, year_from: 2023, year_to: 2023,
      children: 0, cover_ids: [], cover_url: null, hidden: false },
    breadcrumbs: [{ id: 3, name: 'One year' }], children: [], total: 1,
    years: [{ name: '2023', year: 2023, total: 1, owned_original: 0,
      owned_replica: 0, cover_ids: [] }], characters: [], owned_child_count: 0,
    hidden_child_count: 0, grouping: 'figures',
  } }));
  await page.route('**/api/v1/catalog/browse?*', route => route.fulfill({ json: {
    items: [{ provider: 'rebrickable', external_id: 'fig-1', name: 'Figure', image_url: null }],
    total: 1, next_page: null,
  } }));
  await page.goto('/?catalog=1&folder=3');
  await expect(page.locator('.catalog-explorer-tabs button')).toHaveText(['Wszystkie figurki']);
  await expect(page.locator('.catalog-card')).toHaveCount(1);
});

test('quick add keeps the gallery and updates the owned state', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: true, syncing: false, error: null, figures: 1,
  } }));
  await page.route('**/api/v1/catalog/tree?*', route => route.fulfill({ json: {
    folder: { id: 3, name: 'Theme', parent_id: null, total: 1, direct_figures: 1,
      owned_original: 0, owned_replica: 0, year_from: 2023, year_to: 2023,
      children: 0, cover_ids: [], cover_url: null, hidden: false, completion_goal: true },
    breadcrumbs: [{ id: 3, name: 'Theme' }], children: [], total: 1,
    years: [], characters: [], owned_child_count: 0, hidden_child_count: 0,
    grouping: 'figures',
  } }));
  await page.route('**/api/v1/catalog/browse?*', route => route.fulfill({ json: {
    items: [{ provider: 'rebrickable', external_id: 'fig-1', name: 'Figure', image_url: null }],
    total: 1, next_page: null,
  } }));
  let added = 0;
  await page.route('**/api/v1/catalog/status?*', route => route.fulfill({ json: {
    'fig-1': { quantity: added, lego: added, replica: 0, third_party: 0, damaged: 0, wishlist: false },
  } }));
  await page.route('**/api/v1/catalog/figures/fig-1/collection', async route => {
    const body = route.request().postDataJSON();
    expect(body).toMatchObject({ origin: 'lego', condition: 'used', quantity: 1 });
    added += 1;
    await route.fulfill({ status: 201, json: { item_id: 'test', figure_id: 'test' } });
  });
  await page.route('**/api/v1/batches/test/delete', async route => {
    expect(route.request().postDataJSON()).toMatchObject({ version: 1, scope: 'batch' });
    added -= 1;
    await route.fulfill({ json: { undo_id: 'undo-test', expires_at: '2099-01-01' } });
  });
  await page.goto('/?catalog=1&folder=3');
  await page.locator('.catalog-quick-add').click();
  await page.locator('.catalog-quick-menu button').first().click();
  await expect(page.locator('.catalog-card')).toHaveClass(/owned/);
  await expect(page.locator('.catalog-card')).toContainText(/1 \(LEGO 1/);
  await expect(page.locator('.catalog-card')).toHaveCount(1);
  expect(added).toBe(1);
  await page.locator('.catalog-undo button').click();
  await expect(page.locator('.catalog-card')).toHaveClass(/unowned/);
  expect(added).toBe(0);
});

test('real API: a stored set joins collection and catalog without reloading the page', async ({ page, request }) => {
  const root = path.resolve(import.meta.dirname, '../..');
  const dataDir = process.env.FIGDEX_E2E_DATA_DIR;
  if (!dataDir) throw new Error('Isolated E2E data directory is missing');
  await page.goto('/');
  const baseline = (await (await request.get('/api/v1/statistics')).json()).copies as number;
  const imported = await request.post('/api/v1/sets/import/commit', {
    headers: { 'X-FigDex-Request': '1', 'Idempotency-Key': randomUUID() },
    data: { kind: 'list', entries: [{ number: '999001-1', name: 'E2E set',
      quantity: 3, action: 'add' }] },
  });
  expect(imported.ok()).toBeTruthy();
  try {
  const source = path.join(dataDir, 'e2e-catalog');
  mkdirSync(source, { recursive: true });
  const files: Record<string, string> = {
    themes: 'id,name,parent_id\n999001,E2E theme,\n',
    sets: 'set_num,name,year,theme_id\n999001-1,E2E set,2026,999001\n',
    minifigs: 'fig_num,name,num_parts,img_url\nfig-999001,E2E figure,4,\n',
    inventories: 'id,version,set_num\n999001,1,999001-1\n',
    inventory_minifigs: 'inventory_id,fig_num,quantity\n999001,fig-999001,1\n',
  };
  for (const [name, content] of Object.entries(files)) {
    writeFileSync(path.join(source, `${name}.csv`), content);
  }
  const python = path.join(root, 'backend', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const built = spawnSync(python, ['-m', 'app.catalog_index', source], {
    cwd: path.join(root, 'backend'), encoding: 'utf8',
    env: { ...process.env, FIGDEX_DATA_DIR: dataDir },
  });
  expect(built.status, built.stderr).toBe(0);
  await expect.poll(async () => (await (await request.get('/api/v1/statistics')).json()).copies,
    { timeout: 25000 }).toBe(baseline + 3);
  await expect(page.locator('.figure-card', { hasText: 'E2E figure' })).toContainText('×3',
    { timeout: 15000 });
  await page.locator('.primary-nav .nav-item').filter({ hasText: /Katalog|Catalog/ }).click();
  await expect(page.locator('.catalog-folder-card', { hasText: 'E2E theme' })).toBeVisible();
  } finally {
    const state = await (await request.get('/api/v1/sets/figures/reconcile/status')).json();
    if (state.last?.undo_id && !state.last.undone) {
      await request.post(`/api/v1/sets/figures/import/${state.last.undo_id}/undo`, {
        headers: { 'X-FigDex-Request': '1' },
      });
    }
    const owned = await (await request.get('/api/v1/sets?q=999001')).json();
    for (const item of owned.items) {
      await request.delete(`/api/v1/sets/${item.id}?version=${item.version}`, {
        headers: { 'X-FigDex-Request': '1' },
      });
    }
  }
});
