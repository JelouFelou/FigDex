export type CatalogInput =
  | { kind: 'figure' | 'set' | 'set_base' | 'search'; value: string }
  | { kind: 'unsupported'; value: string };

export function parseCatalogInput(raw: string): CatalogInput {
  const value = raw.trim();
  if (/^fig-\d+$/i.test(value)) return { kind: 'figure', value: value.toLowerCase() };
  if (/^\d{2,10}-[1-9]\d{0,3}$/.test(value)) return { kind: 'set', value };
  if (/^\d{2,10}$/.test(value)) return { kind: 'set_base', value };
  if (/^https?:\/\//i.test(value)) {
    try {
      const url = new URL(value);
      if (url.protocol !== 'https:' || !['rebrickable.com', 'www.rebrickable.com'].includes(url.hostname)
        || url.username || url.password) return { kind: 'unsupported', value };
      const figure = url.pathname.match(/^\/minifigs\/(fig-\d+)(?:\/|$)/i);
      if (figure) return { kind: 'figure', value: figure[1].toLowerCase() };
      const set = url.pathname.match(/^\/sets\/(\d{2,10}-[1-9]\d{0,3})(?:\/|$)/);
      if (set) return { kind: 'set', value: set[1] };
      return { kind: 'unsupported', value };
    } catch { return { kind: 'unsupported', value }; }
  }
  return { kind: 'search', value };
}
