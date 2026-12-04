import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { messages } from './i18n';
import { Bookmark, X } from 'lucide-react';
import { parseCatalogInput } from './catalogInput';

type Figure = { provider: string; external_id: string; name: string; image_url: string | null };
type Page = { items: Figure[]; total: number; next_page: number | null };
export type CatalogRequest = { query: string; serial: number } | null;

type Status = Record<string, { quantity: number; wishlist: boolean }>;
type SetVariant = { number: string; name: string | null; year: number | null; num_parts: number | null; image_url: string | null };
type IndexTheme = { id: number; name: string; parent_id: number | null; total: number; owned_original: number; owned_replica: number };

export function CatalogView({ t, request, wishlistOnly, revision, onChanged }: { t: typeof messages.pl; request: CatalogRequest; wishlistOnly: boolean; revision: number; onChanged: () => void }) {
  const [page, setPage] = useState(1);
  const [indexReady, setIndexReady] = useState<boolean | null>(null);
  const [themes, setThemes] = useState<IndexTheme[]>([]);
  const [showAllThemes, setShowAllThemes] = useState(false);
  const [section, setSection] = useState<'themes' | 'figures' | 'characters'>('themes');
  const [theme, setTheme] = useState<IndexTheme | null>(null);
  const [contextQuery, setContextQuery] = useState('');
  const [searchedContext, setSearchedContext] = useState('');
  const [results, setResults] = useState<Page | null>(null);
  const [setVariants, setSetVariants] = useState<SetVariant[] | null>(null);
  const [selectedSet, setSelectedSet] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [zoom, setZoom] = useState<Figure | null>(null);
  const [detail, setDetail] = useState<Figure | null>(null);
  const [compare, setCompare] = useState<Figure[]>([]);
  const [status, setStatus] = useState<Status>({});
  const [selected, setSelected] = useState<Figure | null>(null);
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);
  const saveKey = useRef(crypto.randomUUID());
  const active = useRef<AbortController | null>(null);
  const hasOwnedThemes = themes.some(item => item.owned_original + item.owned_replica > 0);

  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    const refresh = () => api<{ ready: boolean; syncing: boolean; error: string | null }>('catalog/index/status', { signal: abort.signal })
      .then(value => {
        if (abort.signal.aborted) return;
        setIndexReady(value.ready);
        if (value.ready) return api<{ items: IndexTheme[] }>('catalog/index/themes', { signal: abort.signal })
          .then(data => { if (!abort.signal.aborted) setThemes(data.items); });
      })
      .catch(() => { if (!abort.signal.aborted) setIndexReady(false); });
    void refresh();
    timer = window.setInterval(() => { if (indexReady !== true) void refresh(); }, 5000);
    return () => { abort.abort(); window.clearInterval(timer); };
  }, [indexReady]);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchedContext(contextQuery.trim()), 280);
    return () => window.clearTimeout(timer);
  }, [contextQuery]);

  useEffect(() => {
    if (!request || indexReady === null) return;
    active.current?.abort();
    const abort = new AbortController();
    active.current = abort;
    setBusy(true); setError('');
    const parsed = parseCatalogInput(request.query);
    if (parsed.kind === 'unsupported') {
      setResults(null); setSetVariants(null);
      setError(t === messages.pl ? 'Ten link katalogowy nie jest obsługiwany.' : 'This catalog link is not supported.');
      setBusy(false);
      return () => abort.abort();
    }
    if (indexReady) {
      api<Page>(`catalog/index/search?q=${encodeURIComponent(parsed.value)}&page=${page}`, { signal: abort.signal })
        .then(response => { if (!abort.signal.aborted) { setResults(response); setSetVariants(null); } })
        .catch(() => { if (!abort.signal.aborted) setError(t.catalogError); })
        .finally(() => { if (!abort.signal.aborted) setBusy(false); });
      return () => abort.abort();
    }
    if (parsed.kind === 'set_base' && !selectedSet) {
      api<{ items: SetVariant[] }>(`catalog/sets/${parsed.value}/variants`, { signal: abort.signal })
        .then(response => {
          if (abort.signal.aborted) return;
          setResults(null);
          if (response.items.length === 1) setSelectedSet(response.items[0].number);
          else setSetVariants(response.items);
        }).catch(e => {
          if (abort.signal.aborted) return;
          setSetVariants(null);
          setError(e instanceof ApiError && e.code === 'catalog_key_missing' ? t.catalogKeyMissing
            : e instanceof ApiError && e.code === 'rate_limited' ? t.catalogRateLimited
            : t.catalogError);
        }).finally(() => { if (!abort.signal.aborted) setBusy(false); });
      return () => abort.abort();
    }
    const path = parsed.kind === 'set' || selectedSet
      ? `catalog/sets/${selectedSet ?? parsed.value}/figures?page=${page}`
      : parsed.kind === 'figure'
        ? `catalog/figures/${parsed.value}`
        : `catalog/search?q=${encodeURIComponent(parsed.value)}&page=${page}`;
    api<Page>(path, { signal: abort.signal }).then(response => {
      if (!abort.signal.aborted) { setResults(response); setSetVariants(null); }
    }).catch(e => {
      if (abort.signal.aborted) return;
      setResults(null);
      setError(e instanceof ApiError && e.code === 'catalog_key_missing' ? t.catalogKeyMissing
        : e instanceof ApiError && e.code === 'rate_limited' ? t.catalogRateLimited
        : t.catalogError);
    }).finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [request, page, retry, selectedSet, indexReady, t.catalogKeyMissing, t.catalogRateLimited, t.catalogError]);

  useEffect(() => {
    if (request || wishlistOnly || !indexReady || section !== 'figures') return;
    const abort = new AbortController();
    const themePart = theme ? `&theme_id=${theme.id}` : '';
    const path = searchedContext
      ? `catalog/index/search?q=${encodeURIComponent(searchedContext)}&page=${page}${themePart}`
      : `catalog/index/figures?page=${page}${themePart}`;
    setBusy(true); setError('');
    api<Page>(path, { signal: abort.signal })
      .then(response => { if (!abort.signal.aborted) setResults(response); })
      .catch(() => { if (!abort.signal.aborted) setError(t.catalogError); })
      .finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [request, wishlistOnly, indexReady, section, theme, searchedContext, page, retry, t.catalogError]);

  useEffect(() => {
    if (!wishlistOnly || !indexReady) return;
    const abort = new AbortController();
    setBusy(true); setError('');
    api<Page>(`catalog/index/bookmarks?page=${page}&q=${encodeURIComponent(searchedContext)}`, { signal: abort.signal })
      .then(response => { if (!abort.signal.aborted) setResults(response); })
      .catch(() => { if (!abort.signal.aborted) setError(t.catalogError); })
      .finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [wishlistOnly, indexReady, page, searchedContext, revision, retry, t.catalogError]);

  useEffect(() => {
    if (!results?.items.length) return;
    const abort = new AbortController();
    const ids = results.items.map(item => item.external_id).join(',');
    api<Status>(`catalog/status?ids=${encodeURIComponent(ids)}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setStatus(previous => ({ ...previous, ...value })); })
      .catch(() => undefined);
    return () => abort.abort();
  }, [results, revision]);

  useEffect(() => {
    if (!detail) return;
    const abort = new AbortController();
    api<Status>(`catalog/status?ids=${encodeURIComponent(detail.external_id)}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setStatus(previous => ({ ...previous, ...value })); })
      .catch(() => undefined);
    return () => abort.abort();
  }, [detail, revision]);

  useEffect(() => {
    if (!detail && !zoom) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') { setZoom(null); setDetail(null); }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [detail, zoom]);

  function choose(figure: Figure) {
    saveKey.current = crypto.randomUUID();
    setSaveError(''); setSelected(figure);
  }

  async function toggleBookmark(figure: Figure) {
    const wasMarked = !!status[figure.external_id]?.wishlist;
    try {
      await api(`catalog/bookmarks/${figure.external_id}`, { method: wasMarked ? 'DELETE' : 'PUT' });
      setStatus(previous => ({ ...previous, [figure.external_id]: {
        quantity: previous[figure.external_id]?.quantity ?? 0, wishlist: !wasMarked,
      } }));
      onChanged();
    } catch { setError(t.saveError); }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || saving) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    const payload = {
      origin: values.origin, condition: values.damaged ? 'damaged' : 'used',
      quantity: Number(values.quantity), notes: values.notes || null,
    };
    setSaving(true); setSaveError('');
    try {
      await api(`catalog/figures/${selected.external_id}/collection`, {
        method: 'POST', headers: { 'Idempotency-Key': saveKey.current }, body: JSON.stringify(payload),
      });
      setSelected(null); onChanged();
    } catch { setSaveError(t.saveError); } finally { setSaving(false); }
  }

  return <section className="catalog-view">
    {!request && !wishlistOnly && <div className="catalog-sections" role="tablist" aria-label={t.catalog}>
      <button role="tab" aria-selected={section === 'themes'} className={section === 'themes' ? 'active' : ''} onClick={() => { setSection('themes'); setTheme(null); setPage(1); }}>{t === messages.pl ? 'Motywy' : 'Themes'}</button>
      <button role="tab" aria-selected={section === 'figures'} className={section === 'figures' ? 'active' : ''} onClick={() => { setSection('figures'); setPage(1); }}>{t === messages.pl ? 'Figurki' : 'Figures'}</button>
      <button role="tab" aria-selected={section === 'characters'} className={section === 'characters' ? 'active' : ''} onClick={() => { setSection('characters'); setPage(1); }}>{t === messages.pl ? 'Postacie' : 'Characters'}</button>
    </div>}
    {!request && !indexReady && <div className="catalog-unavailable" role="status"><h2>{t === messages.pl ? 'Katalog czeka na dane' : 'Catalog data is not ready'}</h2><p>{t === messages.pl ? 'Lokalny indeks nie został jeszcze zbudowany. Wyszukiwanie na żądanie pozostaje dostępne w nagłówku.' : 'The local index has not been built yet. Search on demand is still available in the header.'}</p></div>}
    {!request && indexReady && !wishlistOnly && section === 'themes' && <div className="theme-scope"><strong>{t === messages.pl ? 'Motywy' : 'Themes'}</strong><button className="secondary" onClick={() => setShowAllThemes(value => !value)}>{showAllThemes || !hasOwnedThemes ? (t === messages.pl ? 'Moje motywy' : 'My themes') : (t === messages.pl ? 'Wszystkie motywy' : 'All themes')}</button></div>}
    {!request && indexReady && !wishlistOnly && section === 'themes' && <div className="theme-grid">{themes.filter(item => item.parent_id === null && item.total > 0 && (showAllThemes || !hasOwnedThemes || item.owned_original + item.owned_replica > 0)).map(item => <button className="theme-card" key={item.id} onClick={() => { setTheme(item); setSection('figures'); setPage(1); }}><span className="theme-card-art" aria-hidden="true">{item.name.slice(0, 1)}</span><strong>{item.name}</strong><small>{item.owned_original + item.owned_replica} / {item.total} {t === messages.pl ? 'wariantów' : 'variants'} · {Math.round(100 * (item.owned_original + item.owned_replica) / item.total)}%</small><span className="theme-progress"><i style={{ width: `${100 * item.owned_original / item.total}%` }} /><em style={{ width: `${100 * item.owned_replica / item.total}%` }} /></span></button>)}</div>}
    {!request && indexReady && !wishlistOnly && section === 'characters' && <div className="catalog-unavailable" role="status"><h2>{t === messages.pl ? 'Klasyfikacja postaci jest w przygotowaniu' : 'Character classification is in progress'}</h2><p>{t === messages.pl ? 'Dane źródłowe nie zawierają jeszcze zweryfikowanego podziału na postacie.' : 'The source data does not yet include verified character mappings.'}</p></div>}
    {!request && indexReady && wishlistOnly && <div className="catalog-context"><strong>{t.wishlist}</strong><input type="search" value={contextQuery} onChange={event => { setContextQuery(event.target.value); setPage(1); }} placeholder={t === messages.pl ? 'Szukaj w wishliście…' : 'Search bookmarks…'} aria-label={t === messages.pl ? 'Szukaj w wishliście' : 'Search bookmarks'} /></div>}
    {!request && indexReady && !wishlistOnly && section === 'figures' && <div className="catalog-context"><div>{theme && <button className="secondary" onClick={() => { setTheme(null); setSection('themes'); setContextQuery(''); }}>{t === messages.pl ? 'Motywy' : 'Themes'} /</button>}<strong>{theme?.name ?? (t === messages.pl ? 'Wszystkie figurki' : 'All figures')}</strong></div><input type="search" value={contextQuery} onChange={event => { setContextQuery(event.target.value); setPage(1); }} placeholder={theme ? (t === messages.pl ? `Szukaj w ${theme.name}…` : `Search in ${theme.name}…`) : (t === messages.pl ? 'Przeszukaj katalog…' : 'Search catalog…')} aria-label={t === messages.pl ? 'Szukaj w katalogu' : 'Search catalog'} /></div>}
    {!request && indexReady && !wishlistOnly && theme && section === 'figures' && themes.some(item => item.parent_id === theme.id && item.total > 0) && <div className="catalog-subthemes">{themes.filter(item => item.parent_id === theme.id && item.total > 0).map(item => <button className="secondary" key={item.id} onClick={() => { setTheme(item); setPage(1); }}>{item.name} · {item.total}</button>)}</div>}
    {busy && <p role="status" className="hint">{t.loading}</p>}
    {error && <p role="alert" className="error">{error} <button className="secondary" onClick={() => setRetry(value => value + 1)}>{t.retry}</button></p>}
    {setVariants && <><p className="hint">{setVariants.length ? (t === messages.pl ? 'Wybierz wydanie zestawu, aby zobaczyć jego figurki.' : 'Choose a set edition to see its figures.') : t.noResults}</p><div className="set-candidate-grid catalog-set-variants">{setVariants.map(variant => <button className="set-candidate" key={variant.number} onClick={() => { setSelectedSet(variant.number); setPage(1); }}><div className="catalog-set-variant-image">{variant.image_url ? <img src={variant.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" /> : <span>{t.noImage}</span>}</div><strong>{variant.name ?? variant.number}</strong><span>{variant.number}{variant.year ? ` · ${variant.year}` : ''}</span></button>)}</div></>}
    {results && (request || wishlistOnly || (indexReady && section === 'figures')) && <>
      <p className="hint">{results.total} {t.catalogResults} · Rebrickable</p>
      <div className="catalog-gallery">{results.items.map(item => <article className="catalog-card" key={item.external_id}>
        <button className={`catalog-bookmark ${status[item.external_id]?.wishlist ? 'active' : ''}`} onClick={() => void toggleBookmark(item)} aria-label={`${status[item.external_id]?.wishlist ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}: ${item.name}`} aria-pressed={!!status[item.external_id]?.wishlist}><Bookmark size={18} fill={status[item.external_id]?.wishlist ? 'currentColor' : 'none'} /></button>
        <button className="catalog-image" onClick={() => setDetail(item)} aria-label={`${t.details}: ${item.name}`}>
          {item.image_url ? <img src={item.image_url} alt={item.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}
          <span hidden={!!item.image_url}>{t.noImage}</span>
        </button>
        <div className="catalog-card-body"><button className="catalog-card-title" onClick={() => setDetail(item)}>{item.name}</button><span>{item.external_id}</span>
          {status[item.external_id] && <small className="catalog-card-status">{status[item.external_id].quantity > 0 ? `${t.owned}: ${status[item.external_id].quantity}` : ''}{status[item.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</small>}
        </div>
      </article>)}</div>
      {compare.length > 0 && <div className="comparison"><div><strong>{t.compare} ({compare.length}/3)</strong><button className="secondary" onClick={() => setCompare([])}>{t.clearComparison}</button></div><div className="comparison-grid">{compare.map(item => <button key={item.external_id} onClick={() => setZoom(item)}><img src={item.image_url ?? ''} alt="" loading="lazy" /><strong>{item.name}</strong><span>{item.external_id}</span></button>)}</div></div>}
      {results.items.length === 0 && <p className="hint">{t.noResults}</p>}
      <div className="pagination"><button className="secondary" disabled={busy || page === 1} onClick={() => setPage(value => value - 1)}>{t.previous}</button>
        <span>{t.page} {page}</span><button className="secondary" disabled={busy || !results.next_page} onClick={() => setPage(value => value + 1)}>{t.next}</button></div>
    </>}
    {detail && <div className="figure-panel-backdrop" onClick={() => setDetail(null)}><aside className="figure-panel" role="dialog" aria-modal="true" aria-label={`${t.details}: ${detail.name}`} onClick={event => event.stopPropagation()}>
      <div className="figure-panel-header"><span>FIGDEX / REBRICKABLE</span><button className="icon-button" onClick={() => setDetail(null)} aria-label={t.close}><X size={20} /></button></div>
      <button className="figure-panel-image" disabled={!detail.image_url} onClick={() => setZoom(detail)} aria-label={`${t.enlargePhoto}: ${detail.name}`}>{detail.image_url ? <img src={detail.image_url} alt={detail.name} onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!detail.image_url}>{t.noImage}</span></button>
      <div className="figure-panel-content"><p className="eyebrow">Rebrickable · {detail.external_id}</p><h2>{detail.name}</h2>
        {status[detail.external_id] && <p className="figure-panel-status">{t.owned}: {status[detail.external_id].quantity}{status[detail.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</p>}
        <div className="figure-panel-actions"><button className="primary" onClick={() => choose(detail)}>{t.add}</button><button className="secondary" onClick={() => void toggleBookmark(detail)}><Bookmark size={16} fill={status[detail.external_id]?.wishlist ? 'currentColor' : 'none'} />{status[detail.external_id]?.wishlist ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}</button></div>
        <button className="secondary" disabled={!detail.image_url || (compare.length >= 3 && !compare.some(value => value.external_id === detail.external_id))} onClick={() => setCompare(previous => previous.some(value => value.external_id === detail.external_id) ? previous.filter(value => value.external_id !== detail.external_id) : [...previous, detail])}>{compare.some(value => value.external_id === detail.external_id) ? t.removeComparison : t.compare}</button>
      </div>
    </aside></div>}
    {zoom && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={`${t.enlargePhoto}: ${zoom.name}`} onClick={() => setZoom(null)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(null)}>{t.close}</button><img src={zoom.image_url ?? ''} alt={zoom.name} /><strong>{zoom.name}</strong><span>{zoom.external_id} · Rebrickable</span></div></div>}
    {selected && <div className="catalog-modal" role="dialog" aria-modal="true" aria-label={`${t.add}: ${selected.name}`}><form onSubmit={event => void save(event)}>
      <h2>{selected.name}</h2><p>{selected.external_id}</p>
      {status[selected.external_id] && <p>{t.owned}: {status[selected.external_id].quantity}{status[selected.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</p>}
      <label>{t.origin}<select name="origin" defaultValue="lego"><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label>
        <label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue="1" required /></label>
        <label className="checkbox-row"><input name="damaged" type="checkbox" />{t.damaged}</label>
        <label>{t.notes}<textarea name="notes" maxLength={4000} /></label>
      {saveError && <p className="error" role="alert">{saveError}</p>}
      <div className="dialog-actions"><button type="button" className="secondary" disabled={saving} onClick={() => setSelected(null)}>{t.cancel}</button><button className="primary" disabled={saving}>{saving ? t.saving : t.save}</button></div>
    </form></div>}
  </section>;
}
