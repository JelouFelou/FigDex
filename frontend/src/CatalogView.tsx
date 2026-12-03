import { useState, type FormEvent } from 'react';
import { Search } from 'lucide-react';
import { api, ApiError } from './api';
import { messages } from './i18n';

type Figure = { provider: string; external_id: string; name: string; image_url: string|null };
type Page = { items: Figure[]; total: number; next_page: number|null };

export function CatalogView({ t }: { t: typeof messages.pl }) {
  const [query, setQuery] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [page, setPage] = useState(1);
  const [results, setResults] = useState<Page | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function search(q: string, nextPage = 1) {
    setBusy(true); setError('');
    try {
      const isSet = /^\d+-\d+$/.test(q);
      const path = isSet
        ? `catalog/sets/${q}/figures?page=${nextPage}`
        : `catalog/search?q=${encodeURIComponent(q)}&page=${nextPage}`;
      const response = await api<Page>(path);
      setResults(response); setSubmitted(q); setPage(nextPage);
    } catch (e) {
      setResults(null);
      setError(e instanceof ApiError && e.code === 'catalog_key_missing' ? t.catalogKeyMissing
        : e instanceof ApiError && e.code === 'rate_limited' ? t.catalogRateLimited
        : t.catalogError);
    } finally { setBusy(false); }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    const q = query.trim();
    if (q.length >= 2) void search(q);
  }
  return <section className="catalog-view">
    <p className="hint">{t.catalogNotice}</p>
    <form className="catalog-search" onSubmit={submit}><label>{t.catalogQuery}<input value={query} onChange={event => setQuery(event.target.value)} minLength={2} maxLength={100} placeholder="Jay / fig-... / 70614-1" /></label><button className="primary" disabled={busy || query.trim().length < 2}><Search size={16} />{t.catalogSearch}</button></form>
    {busy && <p role="status" className="hint">{t.loading}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {results && <><p className="hint">{results.total} {t.catalogResults} · Rebrickable</p><div className="catalog-list">{results.items.map(item => <article key={item.external_id}><strong>{item.name}</strong><span>{item.external_id}</span><small>Rebrickable</small></article>)}</div>{results.items.length === 0 && <p className="hint">{t.noResults}</p>}<div className="pagination"><button className="secondary" disabled={busy || page === 1} onClick={() => void search(submitted, page - 1)}>{t.previous}</button><span>{t.page} {page}</span><button className="secondary" disabled={busy || !results.next_page} onClick={() => void search(submitted, page + 1)}>{t.next}</button></div></>}
  </section>;
}
