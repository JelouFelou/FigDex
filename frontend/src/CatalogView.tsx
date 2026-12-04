import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { messages } from './i18n';
import { X } from 'lucide-react';
import { parseCatalogInput } from './catalogInput';

type Figure = { provider: string; external_id: string; name: string; image_url: string | null };
type Page = { items: Figure[]; total: number; next_page: number | null };
export type CatalogRequest = { query: string; serial: number } | null;

type Status = Record<string, { quantity: number; wishlist: boolean }>;
type SetVariant = { number: string; name: string | null; year: number | null; num_parts: number | null; image_url: string | null };

export function CatalogView({ t, request, revision, onChanged }: { t: typeof messages.pl; request: CatalogRequest; revision: number; onChanged: () => void }) {
  const [page, setPage] = useState(1);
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
  const [selected, setSelected] = useState<{ figure: Figure; kind: 'collection' | 'wishlist' } | null>(null);
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);
  const saveKey = useRef(crypto.randomUUID());
  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!request) return;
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
  }, [request, page, retry, selectedSet, t.catalogKeyMissing, t.catalogRateLimited, t.catalogError]);

  useEffect(() => {
    if (!detail) return;
    const abort = new AbortController();
    api<Status>(`catalog/status?ids=${encodeURIComponent(detail.external_id)}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setStatus(value); })
      .catch(() => { if (!abort.signal.aborted) setStatus({}); });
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

  function choose(figure: Figure, kind: 'collection' | 'wishlist') {
    saveKey.current = crypto.randomUUID();
    setSaveError(''); setSelected({ figure, kind });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || saving) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    const payload = selected.kind === 'collection' ? {
      origin: values.origin, condition: values.condition, quantity: Number(values.quantity),
      completeness: values.completeness || null,
    } : {
      desired_origin: values.desired_origin || null, quantity_remaining: Number(values.quantity),
    };
    setSaving(true); setSaveError('');
    try {
      await api(`catalog/figures/${selected.figure.external_id}/${selected.kind}`, {
        method: 'POST', headers: { 'Idempotency-Key': saveKey.current }, body: JSON.stringify(payload),
      });
      setSelected(null); onChanged();
    } catch { setSaveError(t.saveError); } finally { setSaving(false); }
  }

  return <section className="catalog-view">
    <p className="hint">{t.catalogNotice}</p>
    {!request && <p className="hint">{t.catalogSearchHint}</p>}
    {busy && <p role="status" className="hint">{t.loading}</p>}
    {error && <p role="alert" className="error">{error} <button className="secondary" onClick={() => setRetry(value => value + 1)}>{t.retry}</button></p>}
    {setVariants && <><p className="hint">{setVariants.length ? (t === messages.pl ? 'Wybierz wydanie zestawu, aby zobaczyć jego figurki.' : 'Choose a set edition to see its figures.') : t.noResults}</p><div className="set-candidate-grid catalog-set-variants">{setVariants.map(variant => <button className="set-candidate" key={variant.number} onClick={() => { setSelectedSet(variant.number); setPage(1); }}><div className="catalog-set-variant-image">{variant.image_url ? <img src={variant.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" /> : <span>{t.noImage}</span>}</div><strong>{variant.name ?? variant.number}</strong><span>{variant.number}{variant.year ? ` · ${variant.year}` : ''}</span></button>)}</div></>}
    {results && request && <>
      <p className="hint">{results.total} {t.catalogResults} · Rebrickable</p>
      <div className="catalog-gallery">{results.items.map(item => <article className="catalog-card" key={item.external_id}>
        <button className="catalog-image" onClick={() => setDetail(item)} aria-label={`${t.details}: ${item.name}`}>
          {item.image_url ? <img src={item.image_url} alt={item.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}
          <span hidden={!!item.image_url}>{t.noImage}</span>
        </button>
        <div className="catalog-card-body"><button className="catalog-card-title" onClick={() => setDetail(item)}>{item.name}</button><span>{item.external_id}</span>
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
        <div className="figure-panel-actions"><button className="primary" onClick={() => choose(detail, 'collection')}>{t.add}</button><button className="secondary" onClick={() => choose(detail, 'wishlist')}>{t.wishlistAdd}</button></div>
        <button className="secondary" disabled={!detail.image_url || (compare.length >= 3 && !compare.some(value => value.external_id === detail.external_id))} onClick={() => setCompare(previous => previous.some(value => value.external_id === detail.external_id) ? previous.filter(value => value.external_id !== detail.external_id) : [...previous, detail])}>{compare.some(value => value.external_id === detail.external_id) ? t.removeComparison : t.compare}</button>
      </div>
    </aside></div>}
    {zoom && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={`${t.enlargePhoto}: ${zoom.name}`} onClick={() => setZoom(null)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(null)}>{t.close}</button><img src={zoom.image_url ?? ''} alt={zoom.name} /><strong>{zoom.name}</strong><span>{zoom.external_id} · Rebrickable</span></div></div>}
    {selected && <div className="catalog-modal" role="dialog" aria-modal="true" aria-label={`${t.add}: ${selected.figure.name}`}><form onSubmit={event => void save(event)}>
      <h2>{selected.figure.name}</h2><p>{selected.figure.external_id}</p>
      {status[selected.figure.external_id] && <p>{t.owned}: {status[selected.figure.external_id].quantity}{status[selected.figure.external_id].wishlist ? ` · ${t.onWishlist}` : ''}</p>}
      <label>{t.origin}<select name={selected.kind === 'collection' ? 'origin' : 'desired_origin'} defaultValue="lego"><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label>
      <label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue="1" required /></label>
      {selected.kind === 'collection' && <><label>{t.condition}<select name="condition" defaultValue="used"><option value="new">{t.new}</option><option value="used">{t.used}</option><option value="damaged">{t.damaged}</option></select></label><label>{t.completeness}<select name="completeness" defaultValue=""><option value="">{t.unknown}</option><option value="complete">{t.complete}</option><option value="incomplete">{t.incomplete}</option></select></label></>}
      {saveError && <p className="error" role="alert">{saveError}</p>}
      <div className="dialog-actions"><button type="button" className="secondary" disabled={saving} onClick={() => setSelected(null)}>{t.cancel}</button><button className="primary" disabled={saving}>{saving ? t.saving : selected.kind === 'collection' ? t.save : t.wishlistAdd}</button></div>
    </form></div>}
  </section>;
}
