import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { messages } from './i18n';
import { Bookmark, Plus, X } from 'lucide-react';
import { parseCatalogInput } from './catalogInput';
import { CatalogExplorer } from './CatalogExplorer';
import { FigureDialog } from './FigureDialog';
import { CatalogFacts } from './CatalogFacts';

type Figure = { provider: string; external_id: string; name: string; image_url: string | null };
type Page = { items: Figure[]; total: number; next_page: number | null };
export type CatalogRequest = { query: string; serial: number } | null;

type FigureStatus = { quantity: number; lego: number; replica: number; third_party: number; damaged: number; wishlist: boolean };
type Status = Record<string, FigureStatus>;
type SetVariant = { number: string; name: string | null; year: number | null; num_parts: number | null; image_url: string | null };

export function CatalogView({ t, request, wishlistOnly, revision, onChanged }: { t: typeof messages.pl; request: CatalogRequest; wishlistOnly: boolean; revision: number; onChanged: () => void }) {
  const [page, setPage] = useState(1);
  const [indexReady, setIndexReady] = useState<boolean | null>(null);
  const [browseActive, setBrowseActive] = useState(false);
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
  const [classificationOpen, setClassificationOpen] = useState(false);
  const [detailTab, setDetailTab] = useState('details');
  const [folderOptions, setFolderOptions] = useState<{ id: number; label: string }[]>([]);
  const [classification, setClassification] = useState<{ override: { theme_id?: number; character?: string }; folders: { id: number; name: string }[][]; character: string | null } | null>(null);
  const [classificationError, setClassificationError] = useState('');
  const [compare, setCompare] = useState<Figure[]>([]);
  const [status, setStatus] = useState<Status>({});
  const [quickMenu, setQuickMenu] = useState<string | null>(null);
  const [quickBusy, setQuickBusy] = useState(false);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selection, setSelection] = useState<Record<string, Figure>>({});
  const bulkKeys = useRef<Record<string, string>>({});
  const [bulkAdded, setBulkAdded] = useState<{ id: string; figure: Figure; origin: 'lego' | 'replica'; wished: boolean }[]>([]);
  const [bulkMessage, setBulkMessage] = useState('');
  const [bulkError, setBulkError] = useState('');
  const [lastQuickAdd, setLastQuickAdd] = useState<{ itemId: string; figure: Figure; origin: 'lego' | 'replica'; previousWishlist: boolean } | null>(null);
  const [selected, setSelected] = useState<Figure | null>(null);
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);
  const saveKey = useRef(crypto.randomUUID());
  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    const refresh = () => api<{ ready: boolean; syncing: boolean; error: string | null }>('catalog/index/status', { signal: abort.signal })
      .then(value => {
        if (abort.signal.aborted) return;
        setIndexReady(value.ready);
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
    if (!detail) return;
    const abort = new AbortController();
    setClassification(null);
    Promise.all([
      api<{ items: { id: number; label: string }[] }>('catalog/folders/options', { signal: abort.signal }),
      api<{ override: { theme_id?: number; character?: string }; folders: { id: number; name: string }[][]; character: string | null }>(`catalog/figures/${detail.external_id}/classification`, { signal: abort.signal }),
    ]).then(([folders, value]) => { if (!abort.signal.aborted) { setFolderOptions(folders.items); setClassification(value); } })
      .catch(() => { if (!abort.signal.aborted) setClassificationError(t.catalogError); });
    return () => abort.abort();
  }, [detail, classificationOpen, revision, t.catalogError]);

  async function saveClassification(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail) return;
    const values = new FormData(event.currentTarget);
    const theme = String(values.get('theme') ?? '');
    setClassificationError('');
    try {
      await api(`catalog/figures/${detail.external_id}/classification`, {
        method: 'PATCH', body: JSON.stringify({ theme_id: theme ? Number(theme) : null, character: String(values.get('character') ?? '').trim() || null }),
      });
      setClassificationOpen(false); onChanged();
    } catch { setClassificationError(t.saveError); }
  }

  useEffect(() => {
    if (!detail && !zoom) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape' && !detail) setZoom(null);
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [detail, zoom]);

  function choose(figure: Figure) {
    saveKey.current = crypto.randomUUID();
    setSaveError(''); setSelected(figure); setDetail(null);
  }

  async function toggleBookmark(figure: Figure) {
    const wasMarked = !!status[figure.external_id]?.wishlist;
    try {
      await api(`catalog/bookmarks/${figure.external_id}`, { method: wasMarked ? 'DELETE' : 'PUT' });
      setStatus(previous => ({ ...previous, [figure.external_id]: {
        ...(previous[figure.external_id] ?? { quantity: 0, lego: 0, replica: 0, third_party: 0, damaged: 0 }), wishlist: !wasMarked,
      } }));
      onChanged();
    } catch { setError(t.saveError); }
  }

  async function quickAdd(figure: Figure, origin: 'lego' | 'replica') {
    if (quickBusy) return;
    setQuickBusy(true); setError('');
    try {
      const currentStatus = await api<Status>(`catalog/status?ids=${figure.external_id}`);
      const previousWishlist = !!currentStatus[figure.external_id]?.wishlist;
      const created = await api<{ item_id: string }>(`catalog/figures/${figure.external_id}/collection`, {
        method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({ origin, condition: 'used', quantity: 1 }),
      });
      setLastQuickAdd({ itemId: created.item_id, figure, origin, previousWishlist });
      setStatus(previous => {
        const old = previous[figure.external_id] ?? { quantity: 0, lego: 0, replica: 0, third_party: 0, damaged: 0, wishlist: false };
        return { ...previous, [figure.external_id]: { ...old, quantity: old.quantity + 1,
          [origin]: old[origin] + 1, wishlist: origin === 'lego' ? false : old.wishlist } };
      });
      setQuickMenu(null); onChanged();
    } catch { setError(t.saveError); } finally { setQuickBusy(false); }
  }

  async function addSelection(origin: 'lego' | 'replica') {
    if (quickBusy) return;
    setQuickBusy(true); setBulkError(''); setBulkMessage('');
    let completed = 0;
    try {
      for (const figure of Object.values(selection)) {
        const key = `${figure.external_id}:${origin}`;
        const currentStatus = await api<Status>(`catalog/status?ids=${figure.external_id}`);
        const result = await api<{ item_id: string }>(`catalog/figures/${figure.external_id}/collection`, { method: 'POST', headers: { 'Idempotency-Key': bulkKeys.current[key] ??= crypto.randomUUID() }, body: JSON.stringify({ origin, condition: 'used', quantity: 1 }) });
        setBulkAdded(items => [...items, { id: result.item_id, figure, origin, wished: !!currentStatus[figure.external_id]?.wishlist }]);
        setSelection(items => { const next = { ...items }; delete next[figure.external_id]; return next; });
        delete bulkKeys.current[key]; completed++;
      }
    } catch { setBulkError(t === messages.pl ? 'Nie udało się dodać pozostałych figurek. Pozostają zaznaczone; możesz ponowić operację.' : 'The remaining figures could not be added. They remain selected for retry.'); }
    finally { setQuickBusy(false); setBulkMessage(`${t === messages.pl ? 'Dodano' : 'Added'}: ${completed}`); onChanged(); }
  }

  async function undoSelection() {
    if (quickBusy) return;
    setQuickBusy(true); setError('');
    try {
      for (const item of bulkAdded) {
        await api(`batches/${item.id}/delete`, { method: 'POST', body: JSON.stringify({ version: 1, scope: 'batch' }) });
        setBulkAdded(items => items.filter(value => value.id !== item.id));
        if (item.wished && item.origin === 'lego') await api(`catalog/bookmarks/${item.figure.external_id}`, { method: 'PUT' });
      }
      setBulkMessage('');
    } catch { setError(t.saveError); } finally { setQuickBusy(false); onChanged(); }
  }

  async function undoQuickAdd() {
    if (!lastQuickAdd || quickBusy) return;
    setQuickBusy(true); setError('');
    try {
      await api(`batches/${lastQuickAdd.itemId}/delete`, {
        method: 'POST', body: JSON.stringify({ version: 1, scope: 'batch' }),
      });
      if (lastQuickAdd.previousWishlist && lastQuickAdd.origin === 'lego') {
        await api(`catalog/bookmarks/${lastQuickAdd.figure.external_id}`, { method: 'PUT' });
      }
      setStatus(previous => {
        const old = previous[lastQuickAdd.figure.external_id];
        if (!old) return previous;
        return { ...previous, [lastQuickAdd.figure.external_id]: {
          ...old, quantity: Math.max(0, old.quantity - 1),
          [lastQuickAdd.origin]: Math.max(0, old[lastQuickAdd.origin] - 1),
          wishlist: lastQuickAdd.previousWishlist || old.wishlist,
        } };
      });
      setLastQuickAdd(null); onChanged();
    } catch { setError(t.saveError); } finally { setQuickBusy(false); }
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
    {bulkError && <p className="error" role="alert">{bulkError}</p>}
    {bulkMessage && <div className="bulk-notice" role="status">{bulkMessage}{bulkAdded.length > 0 && <button className="secondary" disabled={quickBusy} onClick={() => void undoSelection()}>{t === messages.pl ? 'Cofnij dodawanie zbiorcze' : 'Undo bulk add'}</button>}</div>}
    {lastQuickAdd && <div className="catalog-undo" role="status"><span>{t.add}: {lastQuickAdd.figure.name}</span><button className="secondary" disabled={quickBusy} onClick={() => void undoQuickAdd()}>{t === messages.pl ? 'Cofnij' : 'Undo'}</button></div>}
    {!request && !wishlistOnly && indexReady && <CatalogExplorer t={t} revision={revision} page={page} setPage={setPage} onResults={setResults} onBusy={setBusy} onError={setError} onBrowseActive={setBrowseActive} onChanged={onChanged} />}
    {!request && !indexReady && <div className="catalog-unavailable" role="status"><h2>{t === messages.pl ? 'Katalog czeka na dane' : 'Catalog data is not ready'}</h2><p>{t === messages.pl ? 'Lokalny indeks nie został jeszcze zbudowany. Wyszukiwanie na żądanie pozostaje dostępne w nagłówku.' : 'The local index has not been built yet. Search on demand is still available in the header.'}</p></div>}
    {!request && indexReady && wishlistOnly && <div className="catalog-context"><strong>{t.wishlist}</strong><input type="search" value={contextQuery} onChange={event => { setContextQuery(event.target.value); setPage(1); }} placeholder={t === messages.pl ? 'Szukaj w wishliście…' : 'Search bookmarks…'} aria-label={t === messages.pl ? 'Szukaj w wishliście' : 'Search bookmarks'} /></div>}
    {busy && <p role="status" className="hint">{t.loading}</p>}
    {error && <p role="alert" className="error">{error} <button className="secondary" onClick={() => setRetry(value => value + 1)}>{t.retry}</button></p>}
    {setVariants && <><p className="hint">{setVariants.length ? (t === messages.pl ? 'Wybierz wydanie zestawu, aby zobaczyć jego figurki.' : 'Choose a set edition to see its figures.') : t.noResults}</p><div className="set-candidate-grid catalog-set-variants">{setVariants.map(variant => <button className="set-candidate" key={variant.number} onClick={() => { setSelectedSet(variant.number); setPage(1); }}><div className="catalog-set-variant-image">{variant.image_url ? <img src={variant.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" /> : <span>{t.noImage}</span>}</div><strong>{variant.name ?? variant.number}</strong><span>{variant.number}{variant.year ? ` · ${variant.year}` : ''}</span></button>)}</div></>}
    {results && (request || wishlistOnly || (indexReady && browseActive)) && <>
      <div className="gallery-tools"><p className="gallery-result-count">{results.total} {t.catalogResults}</p><button className="secondary" aria-pressed={selectionMode} onClick={() => setSelectionMode(value => !value)}>{t === messages.pl ? 'Zaznacz wiele' : 'Select multiple'}</button>{selectionMode && <><button className="secondary" onClick={() => setSelection(Object.fromEntries(results.items.map(item => [item.external_id, item])))}>{t === messages.pl ? 'Zaznacz stronę' : 'Select page'}</button><span>{Object.keys(selection).length}</span><button className="secondary" disabled={quickBusy || !Object.keys(selection).length} onClick={() => void addSelection('lego')}>{t.lego} +1</button><button className="secondary" disabled={quickBusy || !Object.keys(selection).length} onClick={() => void addSelection('replica')}>{t.replica} +1</button><button className="secondary" disabled={quickBusy} onClick={() => setSelection({})}>{t === messages.pl ? 'Wyczyść' : 'Clear'}</button></>}</div>
      <div className="catalog-gallery">{results.items.map(item => <article className={`catalog-card ${status[item.external_id]?.quantity ? (status[item.external_id].damaged === status[item.external_id].quantity ? 'all-damaged' : status[item.external_id].damaged ? 'mixed-condition' : 'owned') : 'unowned'}`} key={item.external_id}>
        <label className={selectionMode ? 'figure-select visible' : 'figure-select'}><input type="checkbox" checked={!!selection[item.external_id]} aria-label={`Zaznacz: ${item.name}`} onChange={event => setSelection(previous => { const next = { ...previous }; if (event.target.checked) next[item.external_id] = item; else delete next[item.external_id]; return next; })} /></label><span className="ownership-corner">{status[item.external_id]?.quantity ? '✓ ×' + status[item.external_id].quantity : ''}{status[item.external_id]?.damaged ? ' ⚠' : ''}</span><button className="catalog-quick-add" onClick={() => setQuickMenu(quickMenu === item.external_id ? null : item.external_id)} aria-label={`${t.add}: ${item.name}`} aria-expanded={quickMenu === item.external_id}><Plus size={18} /></button>
        {quickMenu === item.external_id && <div className="catalog-quick-menu"><button disabled={quickBusy} onClick={() => void quickAdd(item, 'lego')}>{t.lego} +1</button><button disabled={quickBusy} onClick={() => void quickAdd(item, 'replica')}>{t.replica} +1</button><button disabled={quickBusy} onClick={() => { void toggleBookmark(item); setQuickMenu(null); }}>{status[item.external_id]?.wishlist ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}</button></div>}
        {!!status[item.external_id]?.replica && !status[item.external_id]?.lego && <span className="catalog-replica-badge">{t.replica}</span>}
        <button className={`catalog-bookmark ${status[item.external_id]?.wishlist ? 'active' : ''}`} onClick={() => void toggleBookmark(item)} aria-label={`${status[item.external_id]?.wishlist ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}: ${item.name}`} aria-pressed={!!status[item.external_id]?.wishlist}><Bookmark size={18} fill={status[item.external_id]?.wishlist ? 'currentColor' : 'none'} /></button>
        <button className="catalog-image" onClick={() => setDetail(item)} aria-label={`${t.details}: ${item.name}`}>
          {item.image_url ? <img src={item.image_url} alt={item.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}
          <span hidden={!!item.image_url}>{t.noImage}</span>
        </button>
        <div className="catalog-card-body"><button className="catalog-card-title" onClick={() => setDetail(item)}>{item.name}</button>
          {status[item.external_id] && <small className="catalog-card-status">{status[item.external_id].quantity > 0 ? `${t.owned}: ${status[item.external_id].quantity} (LEGO ${status[item.external_id].lego}, ${t.replica} ${status[item.external_id].replica})` : ''}{status[item.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</small>}
        </div>
      </article>)}</div>
      {compare.length > 0 && <div className="comparison"><div><strong>{t.compare} ({compare.length}/3)</strong><button className="secondary" onClick={() => setCompare([])}>{t.clearComparison}</button></div><div className="comparison-grid">{compare.map(item => <button key={item.external_id} onClick={() => setZoom(item)}><img src={item.image_url ?? ''} alt="" loading="lazy" /><strong>{item.name}</strong><span>{item.external_id}</span></button>)}</div></div>}
      {results.items.length === 0 && <p className="hint">{t.noResults}</p>}
      <div className="pagination"><button className="secondary" disabled={busy || page === 1} onClick={() => setPage(value => value - 1)}>{t.previous}</button>
        <span>{t.page} {page}</span><button className="secondary" disabled={busy || !results.next_page} onClick={() => setPage(value => value + 1)}>{t.next}</button></div>
    </>}
    {detail && <FigureDialog figure={{ id: detail.external_id, name: detail.name, image_url: detail.image_url }} figures={(results?.items ?? []).map(item => ({ id: item.external_id, name: item.name, image_url: item.image_url }))} label={t.details} closeLabel={t.close} onClose={() => { setDetail(null); setClassificationOpen(false); }} onSelect={id => { setDetail(results?.items.find(item => item.external_id === id) ?? null); setClassificationOpen(false); }} onZoom={() => setZoom(detail)}>
      <div className="figure-panel-content"><p className="eyebrow">{classification?.folders?.[0]?.map(folder => folder.name).join(' / ') ?? (t === messages.pl ? 'Figurka katalogowa' : 'Catalog figure')}</p><h2>{detail.name}</h2>
        {status[detail.external_id] && <p className="figure-panel-status">{t.owned}: {status[detail.external_id].quantity}{status[detail.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</p>}
        <div className="figure-panel-actions"><div className="detail-add-wrap"><button className="primary" onClick={() => setQuickMenu(quickMenu === detail.external_id ? null : detail.external_id)}><Plus size={19} />{t.add}</button>{quickMenu === detail.external_id && <div className="catalog-quick-menu"><button disabled={quickBusy} onClick={() => void quickAdd(detail, 'lego')}>{t.lego} +1</button><button disabled={quickBusy} onClick={() => void quickAdd(detail, 'replica')}>{t.replica} +1</button><button onClick={() => { void toggleBookmark(detail); setQuickMenu(null); }}>{t.wishlistAdd}</button></div>}</div><button className="secondary" onClick={() => void toggleBookmark(detail)}><Bookmark size={16} fill={status[detail.external_id]?.wishlist ? 'currentColor' : 'none'} />{status[detail.external_id]?.wishlist ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}</button></div>
        <button className="secondary" onClick={() => choose(detail)}>{t === messages.pl ? 'Dodaj wiele egzemplarzy…' : 'Add multiple copies…'}</button><button className="secondary" disabled={!detail.image_url || (compare.length >= 3 && !compare.some(value => value.external_id === detail.external_id))} onClick={() => setCompare(previous => previous.some(value => value.external_id === detail.external_id) ? previous.filter(value => value.external_id !== detail.external_id) : [...previous, detail])}>{compare.some(value => value.external_id === detail.external_id) ? t.removeComparison : t.compare}</button>
        <div className="detail-tabs"><button className={detailTab === 'details' ? 'active' : ''} onClick={() => setDetailTab('details')}>{t.details}</button><button className={detailTab === 'sets' ? 'active' : ''} onClick={() => setDetailTab('sets')}>{t === messages.pl ? 'Zestawy' : 'Sets'}</button><button className={detailTab === 'classification' ? 'active' : ''} onClick={() => setDetailTab('classification')}>{t === messages.pl ? 'Klasyfikacja' : 'Classification'}</button></div>
        {detailTab === 'details' && <div className="detail-facts"><span>Rebrickable</span><strong>{detail.external_id}</strong>{classification?.character && <><span>{t === messages.pl ? 'Postać' : 'Character'}</span><strong>{classification.character}</strong></>}{classification?.folders.map(path => <p key={path.map(item => item.id).join('-')}>{path.map(item => item.name).join(' / ')}</p>)}</div>}
        {(detailTab === 'details' || detailTab === 'sets') && <CatalogFacts externalId={detail.external_id} pl={t === messages.pl} sets={detailTab === 'sets'} />}
        {detailTab === 'classification' && <button className="secondary" onClick={() => { setClassificationOpen(value => !value); setClassificationError(''); }}>{t === messages.pl ? 'Klasyfikacja' : 'Classification'}</button>}
        {detailTab === 'classification' && classificationOpen && classification && <form className="catalog-classification" onSubmit={event => void saveClassification(event)}>
          <label>{t === messages.pl ? 'Folder katalogowy' : 'Catalog folder'}<select name="theme" defaultValue={classification.override.theme_id ?? ''}><option value="">{t === messages.pl ? 'Klasyfikacja źródłowa' : 'Source classification'}</option>{folderOptions.map(option => <option value={option.id} key={option.id}>{option.label}</option>)}</select></label>
          <label>{t === messages.pl ? 'Postać' : 'Character'}<input name="character" defaultValue={classification.override.character ?? ''} maxLength={120} placeholder={t === messages.pl ? 'Bez własnej etykiety' : 'No custom label'} /></label>
          {classification.folders.length > 0 && <small>{t === messages.pl ? 'Obecne foldery' : 'Current folders'}: {classification.folders.map(path => path.map(part => part.name).join(' / ')).join(', ')}</small>}
          {classificationError && <p className="error" role="alert">{classificationError}</p>}
          <button className="secondary" type="submit">{t.save}</button>
        </form>}
      </div>
    </FigureDialog>}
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
