import { expect, test } from '@playwright/test';
import path from 'node:path';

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
  await expect(page.locator('.metric').filter({ hasText: 'Egzemplarze' }).first().locator('strong')).toHaveText('5');
  await expect(page.locator('.metric').filter({ hasText: 'Unikalne warianty' }).locator('strong')).toHaveText('1');
  await page.screenshot({ path: path.resolve('../.cache/preview-collection.png'), fullPage: true });

  await page.getByRole('navigation').getByRole('button', { name: 'Kolekcja' }).click();
  await page.getByRole('search').getByRole('searchbox').fill('zane');
  await page.getByRole('search').getByRole('button').click();
  await expect(page.getByText('Nie znaleziono figurek')).toBeVisible();
  await page.getByRole('search').getByRole('searchbox').fill('jay');
  await page.getByRole('search').getByRole('button').click();
  await expect(page.locator('.figure-card')).toHaveCount(2);
  await page.getByRole('button', { name: 'Dodaj figurkę' }).first().click();
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();

  await page.getByRole('navigation').getByRole('button', { name: 'Ustawienia' }).click();
  await page.getByLabel('Język interfejsu').selectOption('en');
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Your collection' })).toBeVisible();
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
  await page.getByRole('navigation').getByRole('button', { name: /Settings|Ustawienia/ }).click();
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
  await page.getByRole('button', { name: 'Dodaj figurkę' }).first().click();
  const add = page.getByRole('dialog');
  await add.getByLabel('Nazwa').fill('Test partii');
  await add.getByLabel('Ilość').fill('3');
  await add.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await page.locator('.figure-card').filter({ hasText: 'Test partii' }).getByRole('button', { name: 'Partie i szczegóły' }).click();
  let details = page.getByRole('dialog');
  await details.getByRole('button', { name: 'Edytuj' }).click();
  await details.getByLabel('Zakres zmiany').selectOption('one');
  await details.getByLabel('Stan').selectOption('damaged');
  await details.getByRole('button', { name: 'Zapisz w kolekcji' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
  await page.locator('.figure-card').filter({ hasText: 'Test partii' }).getByRole('button', { name: 'Partie i szczegóły' }).click();
  details = page.getByRole('dialog');
  await expect(details.locator('.batch-panel')).toHaveCount(2);
  page.once('dialog', confirm => confirm.accept());
  await details.locator('.batch-panel').filter({ hasText: 'Uszkodzona' }).getByRole('button', { name: 'Usuń' }).click();
  await expect(page.getByRole('button', { name: 'Cofnij' })).toBeVisible();
  await page.getByRole('button', { name: 'Cofnij' }).click();
  await expect(page.locator('.figure-card').filter({ hasText: 'Test partii' })).toContainText('×3');
});

test('favorites are separate for original and replica and persist', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  const original = page.locator('.figure-card').filter({ hasText: 'Jay — test lokalny' }).filter({ hasText: 'LEGO' });
  await original.getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(original.getByRole('button', { name: /Ulubione: Jay/ })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('navigation').getByRole('button', { name: 'Ulubione' }).click();
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await page.reload();
  await page.getByRole('navigation').getByRole('button', { name: 'Ulubione' }).click();
  await expect(page.locator('.figure-card')).toHaveCount(1);
  await page.locator('.figure-card').getByRole('button', { name: /Ulubione: Jay/ }).click();
  await expect(page.locator('.figure-card')).toHaveCount(0);
});

test('catalog without a key explains configuration and keeps the collection unchanged', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  const before = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  await page.goto('/');
  await page.getByLabel('Zakres wyszukiwania').selectOption('catalog');
  await page.getByRole('search').getByRole('searchbox').fill('Jay');
  await page.getByRole('search').getByRole('button').click();
  await expect(page.getByRole('alert')).toContainText('Brak klucza Rebrickable');
  const after = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(after).toEqual(before);
  await page.getByRole('navigation').getByRole('button', { name: 'Katalog' }).click();
  await expect(page.getByRole('search').getByRole('searchbox')).toBeVisible();
  await page.getByRole('navigation').getByRole('button', { name: 'Ustawienia' }).click();
  await expect(page.locator('.provider-status').first()).toContainText('Brak klucza');
  await expect(page.locator('.settings-stack').getByText(/FIGDEX_REBRICKABLE_API_KEY/)).toBeVisible();
});

test('wishlist partial and full transfer updates collection atomically', async ({ page, request }) => {
  await request.put('http://127.0.0.1:5174/api/v1/settings', {
    headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' },
  });
  await page.goto('/');
  await page.getByRole('navigation').getByRole('button', { name: 'Wishlist' }).click();
  await page.getByLabel('Nazwa').fill('Figurka z wishlisty');
  await page.locator('.wishlist-add').getByLabel('Ilość').fill('3');
  await page.getByRole('button', { name: 'Dodaj do wishlisty' }).click();
  await expect(page.locator('.wishlist-entry')).toContainText('Pozostało: 3');
  await page.locator('.wishlist-entry').getByRole('button', { name: 'Edytuj' }).first().click();
  await page.locator('.wishlist-transfer').getByLabel('Priorytet').selectOption('1');
  await page.locator('.wishlist-transfer').getByLabel('Cena docelowa za sztukę').fill('15.00');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Edytuj' }).click();
  await expect(page.locator('.wishlist-entry')).toContainText('Wysoki');
  await expect(page.locator('.wishlist-entry')).toContainText('15.00 PLN');
  const before = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  await page.locator('.wishlist-entry').getByRole('button', { name: 'Zdobyłem' }).first().click();
  await page.locator('.wishlist-transfer').getByLabel('Cena zakupu za sztukę').fill('12.00');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.locator('.wishlist-entry')).toContainText('Pozostało: 2');
  await page.getByRole('status').getByRole('button', { name: 'Cofnij' }).click();
  await expect(page.locator('.wishlist-entry')).toContainText('Pozostało: 3');
  await page.locator('.wishlist-entry').getByRole('button', { name: 'Zdobyłem' }).first().click();
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.locator('.wishlist-entry')).toContainText('Pozostało: 2');
  const middle = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(middle.copies).toBe(before.copies + 1);
  await page.locator('.wishlist-entry').getByRole('button', { name: 'Zdobyłem' }).first().click();
  await page.locator('.wishlist-transfer').getByLabel('Ilość').fill('2');
  await page.locator('.wishlist-transfer').getByRole('button', { name: 'Zdobyłem' }).click();
  await expect(page.getByText('Twoja wishlista jest pusta')).toBeVisible();
  const after = await (await request.get('http://127.0.0.1:5174/api/v1/statistics')).json();
  expect(after.copies).toBe(before.copies + 3);
});
