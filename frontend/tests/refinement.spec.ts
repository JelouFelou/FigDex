import { expect, test } from '@playwright/test';

const folder = (id: number, name: string) => ({ id, name, total: 4, owned_original: 2, owned_replica: 0, parent_id: null, cover_ids: [], cover_url: null, children: 0, grouping: 'figures', completion_goal: true });
const character = (name: string) => ({ name, character: name, total: 2, owned_original: 0, owned_replica: 0, cover_ids: [] });

test('catalog shows the complete selected theme scope without decoration or global characters', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: { ready: true, figures: 40 } }));
  await page.route('**/api/v1/catalog/tree?*', route => {
    const all = new URL(route.request().url()).searchParams.get('all_themes') === 'true';
    return route.fulfill({ json: { folder: null, children: Array.from({ length: all ? 9 : 7 }, (_, id) => folder(id + 1, `Theme ${id + 1}`)), characters: [character('Jay'), character('Kai')], years: [], breadcrumbs: [], grouping: 'folders', total: 40, owned_child_count: 7, hidden_child_count: 0 } });
  });
  await page.goto('/?catalog=1');
  await expect(page.locator('.catalog-folder-card')).toHaveCount(7);
  await expect(page.locator('.catalog-explorer-heading h2')).toHaveText('Katalog');
  await expect(page.locator('.figure-mark,.empty-art,.character-section')).toHaveCount(0);
  await expect(page.locator('.catalog-explorer-tabs').getByRole('button', { name: 'Postacie' })).toHaveCount(0);
  const scope = page.getByRole('group', { name: 'Zakres motywów' });
  await scope.getByRole('button', { name: 'Wszystkie motywy', exact: true }).click();
  await expect(page.locator('.catalog-folder-card')).toHaveCount(9);
  await expect(scope.getByRole('button', { name: 'Wszystkie motywy', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('searchbox', { name: 'Filtruj motywy i serie' }).fill('Theme 9');
  await expect(page.locator('.catalog-folder-card')).toHaveCount(1);
  await page.getByRole('searchbox', { name: 'Filtruj motywy i serie' }).fill('');
  await scope.getByRole('button', { name: 'Moje motywy', exact: true }).click();
  await expect(page.locator('.catalog-folder-card')).toHaveCount(7);
});

test('sidebar selects the exact year or all-figures location and clears it in collection', async ({ page }) => {
  await page.route('**/api/v1/catalog/index/status', route => route.fulfill({ json: { ready: true, figures: 4 } }));
  await page.route('**/api/v1/catalog/tree?*', route => {
    const inside = new URL(route.request().url()).searchParams.has('folder_id');
    return route.fulfill({ json: {
      folder: inside ? folder(435, 'Ninjago') : null, children: inside ? [] : [folder(435, 'Ninjago')],
      characters: inside ? [character('Jay'), character('Kai')] : [],
      years: inside ? [2015, 2016].map(year => ({ name: String(year), year, total: 2, owned_original: 0, owned_replica: 0, cover_ids: [] })) : [],
      breadcrumbs: inside ? [{ id: 435, name: 'Ninjago' }] : [], grouping: inside ? 'years' : 'folders', total: 4, owned_child_count: 1, hidden_child_count: 0,
    } });
  });
  await page.route('**/api/v1/catalog/browse?*', route => route.fulfill({ json: { items: [], total: 0, next_page: null } }));
  await page.goto('/?catalog=1');
  await page.getByRole('button', { name: 'Rozwiń: Ninjago', exact: true }).click();
  const branch = page.locator('#theme-branch-435');
  await branch.getByRole('button', { name: /^2015/ }).click();
  await expect(branch.getByRole('button', { name: /^2015/ })).toHaveAttribute('aria-current', 'page');
  await branch.getByRole('button', { name: /^2016/ }).click();
  await expect(branch.locator('[aria-current=page]')).toHaveCount(1);
  await expect(branch.getByRole('button', { name: /^2016/ })).toHaveAttribute('aria-current', 'page');
  await branch.getByRole('button', { name: 'Wszystkie figurki', exact: true }).click();
  await expect(branch.getByRole('button', { name: 'Wszystkie figurki', exact: true })).toHaveAttribute('aria-current', 'page');
  await page.locator('.primary-nav').getByRole('button', { name: /Kolekcja/ }).click();
  await expect(branch.locator('[aria-current=page]')).toHaveCount(0);
});
