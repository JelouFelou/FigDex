import { expect, test } from '@playwright/test';
import path from 'node:path';

test('set figure review requires a decision for an already owned figure', async ({ page }) => {
  await page.route('**/api/v1/sets/figures/import/preview', route => route.fulfill({ json: {
    fingerprint: 'synthetic-preview', ready_sets: 1, unresolved_sets: 0,
    rows: [{ set_number: '12345-1', set_name: 'Synthetic set', external_id: 'fig-900001',
      name: 'Synthetic figure', image_url: null, expected: 2, imported: 0, remaining: 2,
      existing: [{ item_id: 'existing-batch', available: 2 }] }],
  } }));
  await page.goto('/');
  await page.getByRole('button', { name: 'Dodaj', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Importuj zestawy LEGO' }).click();
  await page.getByRole('button', { name: 'Przejrzyj nierozstrzygnięte' }).click();
  await expect(page.locator('.set-review-details')).toHaveAttribute('open', '');
  await expect(page.locator('.set-review-impact')).toContainText('wymagają decyzji: 1');
  await expect(page.getByRole('button', { name: 'Zapisz decyzje' })).toBeDisabled();
  await page.getByRole('combobox', { name: 'Decyzja: Synthetic figure, 12345-1' }).selectOption('link:existing-batch');
  await expect(page.locator('.set-review-impact')).toContainText('Powiązanie istniejących: 2');
  await expect(page.getByRole('button', { name: 'Zapisz decyzje' })).toBeEnabled();
});

test('real API: manual collection, replica grouping, local search and persistent language', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByText('Kolekcja jest pusta')).toBeVisible();
  await page.getByRole('button', { name: 'Dodaj figurkę' }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Nazwa').fill('Jay — test lokalny');
  await dialog.getByLabel('Motyw').fill('Ninjago');
  await dialog.getByLabel('Pochodzenie').selectOption('lego');
  await dialog.getByLabel('Ilość').fill('3');
  await dialog.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await expect(page.locator('.figure-card')).toContainText('×3');

  const collection = await (await request.get('/api/v1/collection?page=1')).json();
  const figureId = collection.items[0].figure_id;
  const replica = await request.post('/api/v1/collection', {
    headers: { 'X-FigDex-Request': '1', 'Idempotency-Key': crypto.randomUUID() },
    data: { figure_id: figureId, origin: 'replica', condition: 'used', quantity: 2 },
  });
  expect(replica.ok()).toBeTruthy();
  await page.reload();
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await expect(page.locator('.figure-card')).toContainText('Replika');
  await expect(page.locator('.figure-card')).toContainText('×5');
  await page.locator('.figure-open').click();
  await expect(page.locator('.figure-detail-dialog .batch-panel')).toHaveCount(2);
  await page.locator('.figure-detail-dialog .detail-topline .icon-button').click();

  await page.locator('.collection-advanced summary').click();
  await page.getByRole('combobox', { name: 'Motyw kolekcji' }).selectOption('Ninjago');
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await page.locator('.collection-advanced').getByRole('button', { name: 'Wyczyść' }).click();
  await page.locator('.collection-advanced summary').click();
  await page.getByRole('combobox', { name: 'Pochodzenie' }).selectOption('replica');
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await page.getByRole('combobox', { name: 'Pochodzenie' }).selectOption('');
  await page.getByRole('combobox', { name: 'Rozmiar kafelków' }).selectOption('large');
  await expect(page.locator('.card-scroller')).toHaveClass(/size-large/);

  await page.getByRole('searchbox', { name: 'Filtruj kolekcję' }).fill('zane');
  await expect(page.getByText('Nie znaleziono figurek')).toBeVisible();
  await page.getByRole('searchbox', { name: 'Filtruj kolekcję' }).fill('jay');
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await page.locator('.library-sidebar').getByRole('button', { name: 'Ustawienia' }).click();
  await page.getByLabel('Język interfejsu').selectOption('en');
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Collection' })).toBeVisible();
  await expect(page.locator('.card-scroller')).toHaveClass(/size-large/);
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  expect(errors).toEqual([]);
});

test('connection failure offers a working retry and no fabricated empty state', async ({ page }) => {
  await page.route('**/api/v1/statistics', route => route.abort());
  await page.goto('/');
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.locator('.empty-state')).not.toBeVisible();
  await page.unroute('**/api/v1/statistics');
  await page.getByRole('button', { name: /Try again|Spróbuj ponownie/ }).click();
  await expect(page.getByRole('alert')).not.toBeVisible();
  await expect(page.locator('.collection-section')).toBeVisible();
  await expect(page.locator('.loading')).not.toBeVisible();
});

test('settings load failure is visible and retry restores the language control', async ({ page }) => {
  await page.route('**/api/v1/settings', route => route.abort());
  await page.goto('/');
  await expect(page.getByRole('alert')).toBeVisible();
  await page.locator('.library-sidebar').getByRole('button', { name: /Settings|Ustawienia/ }).click();
  await expect(page.getByLabel(/Język interfejsu|Interface language/)).toBeDisabled();
  await page.unroute('**/api/v1/settings');
  await page.getByRole('button', { name: /Try again|Spróbuj ponownie/ }).click();
  await expect(page.getByLabel(/Język interfejsu|Interface language/)).toBeEnabled();
  await expect(page.getByRole('alert')).not.toBeVisible();
});

test('edit one copy, delete its batch and undo', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Dodaj', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Dodaj ręcznie' }).click();
  const add = page.getByRole('dialog');
  await add.getByLabel('Nazwa').fill('Test partii');
  await add.getByLabel('Ilość').fill('3');
  await add.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await page.locator('.figure-card').filter({ hasText: 'Test partii' }).locator('.figure-open').click();
  let details = page.getByRole('dialog');
  await details.getByRole('button', { name: 'Edytuj' }).click();
  await details.getByLabel('Zakres zmiany').selectOption('one');
  await details.getByRole('checkbox', { name: 'Uszkodzona' }).check();
  await details.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
  details = page.getByRole('dialog');
  await expect(details.locator('.batch-panel')).toHaveCount(2);
  page.once('dialog', confirm => confirm.accept());
  await details.locator('.batch-panel').filter({ has: page.locator('.batch-heading span', { hasText: 'Uszkodzona' }) }).getByRole('button', { name: 'Usuń' }).click();
  await expect(page.getByRole('button', { name: 'Cofnij' })).toBeVisible();
  await page.getByRole('button', { name: 'Cofnij' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
});

test('favorites persist on a variant and sort first in the collection', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  const original = page.locator('.figure-card').filter({ hasText: 'Jay — test lokalny' });
  await original.getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(original.getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.figure-card').first()).toContainText('Jay — test lokalny');
  await page.reload();
  await expect(page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'true');
  await page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'false');
});

test('catalog without a key explains configuration and keeps the collection unchanged', async ({ page, request }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: false, syncing: false, error: null, figures: 0,
  } }));
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  const before = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  await page.goto('/');
  await page.getByRole('search').getByRole('searchbox').fill('Jay');
  await page.getByRole('search').getByRole('button').click();
  await expect(page.getByRole('alert')).toContainText('Brak klucza Rebrickable');
  const after = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(after).toEqual(before);
  await page.getByRole('navigation').getByRole('button', { name: 'Katalog' }).click();
  await expect(page.getByRole('search').getByRole('searchbox')).toBeVisible();
  await page.locator('.library-sidebar').getByRole('button', { name: 'Ustawienia' }).click();
  await expect(page.locator('.provider-status').first()).toContainText('Brak klucza');
  await expect(page.locator('.settings-stack').getByText(/FIGDEX_REBRICKABLE_API_KEY/)).toBeVisible();
});

test('catalog accepts set numbers and Rebrickable figure links', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: false, syncing: false, error: null, figures: 0,
  } }));
  const figure = { provider: 'rebrickable', external_id: 'fig-900001', name: 'Synthetic figure', image_url: null, quantity: 1 };
  await page.route('**/api/v1/catalog/sets/12345/variants', route => route.fulfill({ json: {
    items: [{ number: '12345-1', name: 'First edition', year: 2020, num_parts: 100, image_url: null },
      { number: '12345-2', name: 'Second edition', year: 2021, num_parts: 120, image_url: null }],
  } }));
  await page.route('**/api/v1/catalog/sets/12345-2/figures?page=1', route => route.fulfill({ json: {
    items: [figure], total: 1, next_page: null,
  } }));
  await page.route('**/api/v1/catalog/figures/fig-900001', route => route.fulfill({ json: {
    items: [figure], total: 1, next_page: null,
  } }));
  await page.goto('/');
  const search = page.getByRole('search');
  await search.getByRole('searchbox').fill('12345');
  await search.getByRole('button').click();
  await expect(page.getByRole('button', { name: /Second edition/ })).toBeVisible();
  await page.getByRole('button', { name: /Second edition/ }).click();
  await expect(page.locator('.catalog-card')).toContainText('Synthetic figure');
  await search.getByRole('searchbox').fill('https://rebrickable.com/minifigs/fig-900001/example/');
  await search.getByRole('button').click();
  await expect(page.locator('.catalog-card')).toContainText('Synthetic figure');
  await expect(page).toHaveURL(/fig-900001/);
});

test('wishlist stays a catalog filter with gallery cards', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: {
    ready: true, syncing: false, error: null, figures: 1,
  } }));
  await page.route('**/api/v1/catalog/index/bookmarks?*', route => route.fulfill({ json: {
    items: [{ provider: 'rebrickable', external_id: 'fig-900001', name: 'Bookmark figure', image_url: null }],
    total: 1, next_page: null,
  } }));
  await page.route('**/api/v1/catalog/status?*', route => route.fulfill({ json: {
    'fig-900001': { quantity: 0, wishlist: true },
  } }));
  await page.goto('/?catalog=wishlist');
  await expect(page.locator('.library-sidebar .primary-nav button').last()).toHaveClass(/active/);
  await expect(page.locator('.catalog-context input')).toBeVisible();
  await expect(page.locator('.catalog-card')).toContainText('Bookmark figure');
  await expect(page.locator('.catalog-bookmark')).toHaveAttribute('aria-pressed', 'true');
});
