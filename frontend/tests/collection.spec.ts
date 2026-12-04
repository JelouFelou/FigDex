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
  await page.getByRole('button', { name: 'Przejrzyj figurki' }).click();
  await expect(page.locator('.set-review-details')).toHaveAttribute('open', '');
  await expect(page.locator('.set-review-impact')).toContainText('wymagają decyzji: 1');
  await expect(page.getByRole('button', { name: 'Zapisz decyzje' })).toBeDisabled();
  await page.getByRole('combobox', { name: 'Decyzja: Synthetic figure, 12345-1' }).selectOption('link:existing-batch');
  await expect(page.locator('.set-review-impact')).toContainText('Powiązanie istniejących: 2');
  await expect(page.getByRole('button', { name: 'Zapisz decyzje' })).toBeEnabled();
});

test('real API: manual collection, replica grouping, local search and persistent language', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByText('Tu zaczyna się Twoja kolekcja')).toBeVisible();
  await page.screenshot({ path: path.resolve('../.cache/preview-empty.png'), fullPage: true });
  await page.getByRole('button', { name: 'Dodaj figurkę' }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Nazwa').fill('Jay — test lokalny');
  await dialog.getByLabel('Motyw').fill('Ninjago');
  await dialog.getByLabel('Ilość').fill('3');
  await dialog.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await expect(page.locator('.figure-card')).toContainText('×3');
  await page.getByRole('button', { name: 'Dodaj egzemplarze: Jay — test lokalny' }).click();
  await dialog.getByLabel('Pochodzenie').selectOption('replica');
  await dialog.getByLabel('Ilość').fill('2');
  await dialog.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await expect(page.locator('.page-heading')).toContainText('5 egzemplarzy');
  await page.locator('.figure-open').first().click();
  await expect(page.locator('.collection-detail-drawer')).toBeVisible();
  await expect(page.locator('.collection-detail-drawer .batch-panel')).toHaveCount(2);
  await page.locator('.collection-detail-drawer .dialog-heading .icon-button').click();
  await expect(page.locator('.collection-detail-drawer')).not.toBeVisible();
  await page.locator('.collection-advanced summary').click();
  await page.getByRole('combobox', { name: 'Motyw kolekcji' }).selectOption('Ninjago');
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await page.getByRole('combobox', { name: 'Stan kolekcji' }).selectOption('new');
  await expect(page.getByText('Nie znaleziono figurek')).toBeVisible();
  await page.getByRole('combobox', { name: 'Stan kolekcji' }).selectOption('used');
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await page.locator('.collection-advanced').getByRole('button', { name: 'Wyczyść' }).click();
  await page.locator('.collection-advanced summary').click();
  await page.getByRole('combobox', { name: 'Pochodzenie' }).selectOption('replica');
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await expect(page.locator('.figure-card')).toContainText('Replika');
  await page.getByRole('combobox', { name: 'Pochodzenie' }).selectOption('');
  await page.getByRole('combobox', { name: 'Rozmiar kafelków' }).selectOption('large');
  await expect(page.locator('.card-scroller')).toHaveClass(/size-large/);
  await page.screenshot({ path: path.resolve('../.cache/preview-collection.png'), fullPage: true });

  await page.getByRole('navigation').getByRole('button', { name: 'Kolekcja' }).click();
  await page.getByRole('searchbox', { name: 'Filtruj kolekcję' }).fill('zane');
  await expect(page.getByText('Nie znaleziono figurek')).toBeVisible();
  await page.getByRole('searchbox', { name: 'Filtruj kolekcję' }).fill('jay');
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await page.getByRole('button', { name: 'Dodaj', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Dodaj ręcznie' }).click();
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();

  await page.getByRole('button', { name: 'Ustawienia' }).click();
  await page.getByLabel('Język interfejsu').selectOption('en');
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Collection' })).toBeVisible();
  await expect(page.locator('.card-scroller')).toHaveClass(/size-large/);
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await expect(page.locator('.figure-card').first()).toContainText('Jay — test lokalny');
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
  await page.getByRole('button', { name: /Settings|Ustawienia/ }).click();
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
  await page.locator('.figure-card').filter({ hasText: 'Test partii' }).getByRole('button', { name: 'Test partii', exact: true }).click();
  let details = page.getByRole('dialog');
  await details.getByRole('button', { name: 'Edytuj' }).click();
  await details.getByLabel('Zakres zmiany').selectOption('one');
  await details.getByLabel('Stan').selectOption('damaged');
  await details.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
  await page.locator('.figure-card').filter({ hasText: 'Test partii' }).getByRole('button', { name: 'Test partii', exact: true }).click();
  details = page.getByRole('dialog');
  await expect(details.locator('.batch-panel')).toHaveCount(2);
  page.once('dialog', confirm => confirm.accept());
  await details.locator('.batch-panel').filter({ hasText: 'Uszkodzona' }).getByRole('button', { name: 'Usuń' }).click();
  await expect(page.getByRole('button', { name: 'Cofnij' })).toBeVisible();
  await page.getByRole('button', { name: 'Cofnij' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
});

test('favorites remain per origin and sort first in the collection', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  const original = page.locator('.figure-card').filter({ hasText: 'Jay — test lokalny' }).filter({ hasText: 'LEGO' });
  await original.getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(original.getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.figure-card').first()).toContainText('Jay — test lokalny');
  await page.reload();
  await expect(page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'true');
  await page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(page.locator('.figure-card').first().getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'false');
});

test('catalog without a key explains configuration and keeps the collection unchanged', async ({ page, request }) => {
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
  await page.getByRole('button', { name: 'Ustawienia' }).click();
  await expect(page.locator('.provider-status').first()).toContainText('Brak klucza');
  await expect(page.locator('.settings-stack').getByText(/FIGDEX_REBRICKABLE_API_KEY/)).toBeVisible();
});

test('catalog accepts set numbers and Rebrickable figure links', async ({ page }) => {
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
  await expect(page.locator('.catalog-card')).toContainText('fig-900001');
});

test('wishlist partial and full transfer updates collection atomically', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  await page.getByRole('navigation').getByRole('button', { name: 'Wishlist' }).click();
  await page.locator('.wishlist-create summary').click();
  await page.locator('.wishlist-add').getByLabel('Nazwa').fill('Figurka z wishlisty');
  await page.locator('.wishlist-add').getByLabel('Ilość').fill('3');
  await page.getByRole('button', { name: 'Dodaj do wishlisty' }).click();
  await expect(page.locator('.wishlist-card')).toContainText('Pozostało: 3');
  await page.screenshot({ path: path.resolve('../.cache/preview-wishlist.png'), fullPage: false });
  await page.locator('.wishlist-card-open').click();
  await expect(page.locator('.wishlist-view .figure-panel')).toBeVisible();
  await page.locator('.wishlist-view .figure-panel-actions').getByRole('button', { name: 'Edytuj' }).click();
  await page.locator('.wishlist-transfer').getByLabel('Priorytet').selectOption('1');
  await page.locator('.wishlist-transfer').getByLabel('Cena docelowa za sztukę').fill('15.00');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Edytuj' }).click();
  await expect(page.locator('.wishlist-card')).toContainText('Wysoki');
  await expect(page.locator('.wishlist-card')).toContainText('15.00 PLN');
  const before = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  await page.locator('.wishlist-view .figure-panel-actions').getByRole('button', { name: 'Zdobyłem' }).click();
  await page.locator('.wishlist-transfer').getByLabel('Cena zakupu za sztukę').fill('12.00');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.locator('.wishlist-card')).toContainText('Pozostało: 2');
  await page.getByRole('status').getByRole('button', { name: 'Cofnij' }).click();
  await expect(page.locator('.wishlist-card')).toContainText('Pozostało: 3');
  await page.locator('.wishlist-view .figure-panel-actions').getByRole('button', { name: 'Zdobyłem' }).click();
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.locator('.wishlist-card')).toContainText('Pozostało: 2');
  const middle = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(middle.copies).toBe(before.copies + 1);
  await page.locator('.wishlist-view .figure-panel-actions').getByRole('button', { name: 'Zdobyłem' }).click();
  await page.locator('.wishlist-transfer').getByLabel('Ilość').fill('2');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.getByText('Twoja wishlista jest pusta')).toBeVisible();
  const after = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(after.copies).toBe(before.copies + 3);
});
