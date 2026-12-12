import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';

test.beforeEach(async ({ request }) => {
  await request.put('/api/v1/settings', { headers: { 'X-FigDex-Request': '1' }, data: { language: 'pl' } });
});

async function catalog(page: import('@playwright/test').Page) {
  const figures = [1, 2, 3].map(id => ({ provider: 'rebrickable', external_id: `fig-${id}`, name: `Jay ${id}`, image_url: null }));
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: { ready: true, figures: 3 } }));
  await page.route('**/api/v1/catalog/tree?*', route => route.fulfill({ json: {
    folder: { id: 1, name: 'Ninjago', total: 3, owned_original: 0, owned_replica: 0, completion_goal: true },
    children: [], years: [], characters: [], breadcrumbs: [{ id: 1, name: 'Ninjago' }], grouping: 'figures', total: 3,
  } }));
  await page.route('**/api/v1/catalog/browse?*', route => route.fulfill({ json: { items: figures, total: 3, next_page: null } }));
  await page.route('**/api/v1/catalog/status?*', route => route.fulfill({ json: {} }));
  await page.route('**/api/v1/catalog/figures/*/classification', route => route.fulfill({ json: { override: {}, folders: [], character: null } }));
  await page.route('**/api/v1/catalog/figures/*/details', route => route.fulfill({ json: { num_parts: 4, first_year: 2015, sets: [{ set_num: '123-1', name: 'Ghosts', year: 2015, quantity: 1 }] } }));
  return figures;
}

test('large figure dialog keeps the gallery, traps focus and browses neighboring figures', async ({ page }) => {
  await catalog(page);
  await page.goto('/?catalog=1&folder=1&mode=figures');
  await page.locator('.catalog-image').first().click();
  const dialog = page.locator('.figure-detail-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('h2')).toHaveText('Jay 1');
  await dialog.getByRole('button', { name: 'Następna / Next', exact: true }).click();
  await expect(dialog.locator('h2')).toHaveText('Jay 2');
  await dialog.getByRole('button', { name: 'Zestawy', exact: true }).click();
  await expect(dialog.getByRole('link', { name: /Ghosts/ })).toHaveAttribute('href', 'https://rebrickable.com/sets/123-1/');
  await page.keyboard.press('Tab');
  expect(await dialog.evaluate(node => node.contains(document.activeElement))).toBeTruthy();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(page).toHaveURL(/folder=1/);
  await expect(page.locator('.catalog-card')).toHaveCount(3);
});

test('bulk add preserves failed selections and retries only the remainder', async ({ page }) => {
  await catalog(page);
  const added: string[] = [];
  let fail = true;
  await page.route('**/api/v1/catalog/figures/*/collection', route => {
    const id = route.request().url().match(/fig-\d+/)![0];
    if (id === 'fig-2' && fail) { fail = false; return route.fulfill({ status: 503, json: { code: 'unavailable' } }); }
    added.push(id);
    return route.fulfill({ status: 201, json: { item_id: id, figure_id: id } });
  });
  await page.goto('/?catalog=1&folder=1&mode=figures');
  await page.getByRole('button', { name: 'Zaznacz wiele', exact: true }).click();
  await page.getByRole('button', { name: 'Zaznacz stronę', exact: true }).click();
  await page.locator('.gallery-tools').getByRole('button', { name: /LEGO/ }).click();
  await expect(page.getByRole('alert')).toContainText('Pozostają zaznaczone');
  await expect(page.locator('.figure-select input:checked')).toHaveCount(2);
  await page.locator('.gallery-tools').getByRole('button', { name: /LEGO/ }).click();
  await expect(page.locator('.figure-select input:checked')).toHaveCount(0);
  expect(added).toEqual(['fig-1', 'fig-2', 'fig-3']);
  await expect(page.getByRole('button', { name: 'Cofnij dodawanie zbiorcze' })).toBeVisible();
});

test('notes save on blur through the real isolated API and survive reopening', async ({ page, request }) => {
  const name = `Notatka ${randomUUID()}`;
  await request.post('/api/v1/collection', { headers: { 'X-FigDex-Request': '1', 'Idempotency-Key': randomUUID() }, data: { name, origin: 'lego', condition: 'used', quantity: 1 } });
  await page.goto('/');
  await page.getByRole('searchbox', { name: 'Filtruj kolekcję' }).fill(name);
  await page.locator('.figure-open').click();
  await page.locator('.detail-tabs').getByRole('button', { name: 'Notatki', exact: true }).click();
  await page.locator('.detail-note').fill('Pamiątka z wystawy');
  await page.locator('.detail-information h2').click();
  await expect(page.locator('.detail-note-status')).toContainText('zapisana');
  await page.keyboard.press('Escape');
  await page.locator('.figure-open').click();
  await page.locator('.detail-tabs').getByRole('button', { name: 'Notatki', exact: true }).click();
  await expect(page.locator('.detail-note')).toHaveValue('Pamiątka z wystawy');
});

test('quick search is visual and choosing a result opens its catalog context', async ({ page }) => {
  await catalog(page);
  await page.route('**/api/v1/catalog/index/search?*', route => route.fulfill({ json: { items: [{ provider: 'rebrickable', external_id: 'fig-1', name: 'Jay 1', image_url: null }], total: 1, next_page: null } }));
  await page.goto('/');
  await page.getByRole('search').getByRole('searchbox').fill('Jay');
  await page.locator('.search-preview').getByRole('button', { name: 'Jay 1', exact: true }).click();
  await expect(page).toHaveURL(/catalog=search&q=fig-1/);
  await expect(page.locator('.catalog-card')).toContainText('Jay 1');
});

test('a late quick-search response stays closed after submitting with Enter', async ({ page }) => {
  await catalog(page);
  await page.route('**/api/v1/catalog/index/search?*', async route => {
    if (route.request().url().includes('page_size=6')) await new Promise(resolve => setTimeout(resolve, 300));
    await route.fulfill({ json: { items: [{ provider: 'rebrickable', external_id: 'fig-1', name: 'Jay 1', image_url: null }], total: 1, next_page: null } });
  });
  await page.goto('/');
  const response = page.waitForResponse(value => value.url().includes('page_size=6'));
  await page.getByRole('search').getByRole('searchbox').fill('Jay');
  await page.getByRole('search').getByRole('searchbox').press('Enter');
  await response;
  await page.waitForTimeout(100);
  await expect(page.locator('.search-preview')).toHaveCount(0);
  await expect(page.locator('.catalog-card')).toContainText('Jay 1');
});
