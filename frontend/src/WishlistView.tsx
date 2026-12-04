import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from './api';
import { messages } from './i18n';

type Entry = { id: string; figure_id: string; name: string; desired_origin: 'lego'|'replica'|'third_party'|null; quantity_remaining: number; priority: number; target_price_minor: number|null; notes: string|null; version: number; image_url: string|null };
type Words = typeof messages.pl;
const moneyMinor = (value: FormDataEntryValue | undefined) => value === undefined || value === '' ? null : Math.round(Number(value) * 100);
const moneyText = (minor: number) => `${(minor / 100).toFixed(2)} PLN`;

export function WishlistView({ t, revision, onChanged, onTransferred }: { t: Words; revision: number; onChanged: () => void; onTransferred: (undoId: string) => void }) {
  const pl = t === messages.pl;
  const [entries, setEntries] = useState<Entry[]>([]);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string|null>(null);
  const [editing, setEditing] = useState<string|null>(null);
  const createKey = useRef(crypto.randomUUID());
  const createDetails = useRef<HTMLDetailsElement>(null);
  const transferKey = useRef(crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [detailId, setDetailId] = useState<string|null>(null);
  const [zoom, setZoom] = useState(false);
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<'priority'|'name'|'quantity'>('priority');
  const refresh = () => api<Entry[]>('wishlist').then(setEntries).catch(() => setError(t.error));
  useEffect(() => { void refresh(); }, [revision]);
  useEffect(() => {
    if (!detailId && !zoom) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { if (zoom) setZoom(false); else setDetailId(null); }
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [detailId, zoom]);
  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (busy) return;
    const form = event.currentTarget;
    setBusy(true); setError('');
    const data = Object.fromEntries(new FormData(form));
    try {
      await api('wishlist', { method: 'POST', headers: { 'Idempotency-Key': createKey.current }, body: JSON.stringify({
        name: data.name, desired_origin: data.origin || null, quantity_remaining: Number(data.quantity), priority: Number(data.priority), target_price_minor: moneyMinor(data.target_price), notes: data.notes || null,
      }) });
      createKey.current = crypto.randomUUID();
      form.reset();
      if (createDetails.current) createDetails.current.open = false;
      await refresh();
    } catch { setError(t.saveError); } finally { setBusy(false); }
  }
  async function transfer(event: FormEvent<HTMLFormElement>, entry: Entry) {
    event.preventDefault(); if (busy) return;
    const data = Object.fromEntries(new FormData(event.currentTarget));
    let confirm_origin_change = false;
    if (entry.desired_origin && entry.desired_origin !== data.origin) {
      if (!window.confirm(t.wishlistConfirmOrigin)) return;
      confirm_origin_change = true;
    }
    setBusy(true); setError('');
    try {
      const result = await api<{ undo_id: string | null }>(`wishlist/${entry.id}/transfer`, { method: 'POST', headers: { 'Idempotency-Key': transferKey.current }, body: JSON.stringify({
        version: entry.version, quantity: Number(data.quantity), origin: data.origin,
        condition: data.condition, completeness: data.completeness || null, purchase_price_minor: moneyMinor(data.purchase_price), confirm_origin_change,
      }) });
      transferKey.current = crypto.randomUUID();
      setSelected(null); await refresh(); onChanged();
      if (result.undo_id) onTransferred(result.undo_id);
    } catch { setError(t.saveError); } finally { setBusy(false); }
  }
  async function remove(entry: Entry) {
    if (!window.confirm(t.wishlistDeleteConfirm)) return;
    setError('');
    try {
      await api(`wishlist/${entry.id}?version=${entry.version}`, { method: 'DELETE' });
      setDetailId(null); await refresh();
    } catch { setError(t.saveError); }
  }
  async function edit(event: FormEvent<HTMLFormElement>, entry: Entry) {
    event.preventDefault(); if (busy) return;
    const data = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true); setError('');
    try {
      await api(`wishlist/${entry.id}`, { method: 'PATCH', body: JSON.stringify({
        version: entry.version, quantity_remaining: Number(data.quantity), priority: Number(data.priority),
        desired_origin: data.origin || null, target_price_minor: moneyMinor(data.target_price), notes: data.notes || null,
      }) });
      setEditing(null); await refresh();
    } catch { setError(t.saveError); } finally { setBusy(false); }
  }
  const visible = entries.filter(entry => entry.name.toLocaleLowerCase().includes(query.toLocaleLowerCase())).sort((a, b) => {
    if (sort === 'name') return a.name.localeCompare(b.name);
    if (sort === 'quantity') return b.quantity_remaining - a.quantity_remaining || a.name.localeCompare(b.name);
    return a.priority - b.priority || a.name.localeCompare(b.name);
  });
  const detail = entries.find(entry => entry.id === detailId);
  const priorityName = (value: number) => value === 1 ? t.wishlistHigh : value === 2 ? t.wishlistNormal : t.wishlistLow;

  return <section className="wishlist-view">
    <div className="wishlist-toolbar"><strong>{entries.length} {pl ? 'pozycji' : 'items'}</strong><input type="search" aria-label={pl ? 'Filtruj wishlistę' : 'Filter wishlist'} placeholder={pl ? 'Szukaj na wishliście' : 'Search wishlist'} value={query} onChange={event => setQuery(event.target.value)} /><label>{pl ? 'Sortuj' : 'Sort'}<select value={sort} onChange={event => setSort(event.target.value as 'priority'|'name'|'quantity')}><option value="priority">{t.wishlistPriority}</option><option value="name">{t.name}</option><option value="quantity">{t.quantity}</option></select></label></div>
    <details className="wishlist-create" ref={createDetails}><summary>{pl ? 'Dodaj ręcznie do wishlisty' : 'Add manually to wishlist'}</summary><form className="wishlist-add" onSubmit={event => void add(event)}><div className="form-row"><label>{t.name}<input name="name" required maxLength={200} /></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue="1" required /></label></div><div className="form-row"><label>{t.wishlistDesired}<select name="origin"><option value="">{t.wishlistAny}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.wishlistPriority}<select name="priority" defaultValue="2"><option value="1">{t.wishlistHigh}</option><option value="2">{t.wishlistNormal}</option><option value="3">{t.wishlistLow}</option></select></label></div><div className="form-row"><label>{t.wishlistTargetPrice}<input name="target_price" type="number" min="0" step="0.01" placeholder="PLN" /></label><label>{t.notes}<input name="notes" maxLength={4000} /></label></div><button className="primary" disabled={busy}>{t.wishlistAdd}</button></form></details>
    {visible.length > 0 && <div className="wishlist-gallery">{visible.map(entry => <article className="wishlist-card" key={entry.id}><button className="wishlist-card-open" onClick={() => { setDetailId(entry.id); setSelected(null); setEditing(null); }} aria-label={`${t.details}: ${entry.name}`}><div className="wishlist-card-image">{entry.image_url ? <img src={entry.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!entry.image_url}>{t.noImage}</span></div><div className="wishlist-card-body"><span>{priorityName(entry.priority)} · {entry.desired_origin ? t[entry.desired_origin] : t.wishlistAny}</span><strong>{entry.name}</strong><small>{t.wishlistRemaining}: {entry.quantity_remaining}{entry.target_price_minor !== null ? ` · ${moneyText(entry.target_price_minor)}` : ''}</small></div></button></article>)}</div>}
    {visible.length === 0 && <div className="empty-state"><p>{entries.length ? (pl ? 'Nie znaleziono pozycji.' : 'No matching items.') : t.wishlistEmpty}</p></div>}
    {error && <p className="error" role="alert">{error}</p>}
    {detail && <div className="figure-panel-backdrop" onClick={() => setDetailId(null)}><aside className="figure-panel" role="dialog" aria-modal="true" aria-label={`${t.details}: ${detail.name}`} onClick={event => event.stopPropagation()}><div className="figure-panel-header"><span>FIGDEX / {t.wishlist}</span><button className="icon-button" onClick={() => setDetailId(null)} aria-label={t.close}>×</button></div><button className="figure-panel-image" disabled={!detail.image_url} onClick={() => setZoom(true)} aria-label={`${t.enlargePhoto}: ${detail.name}`}>{detail.image_url ? <img src={detail.image_url} alt={detail.name} referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!detail.image_url}>{t.noImage}</span></button><div className="figure-panel-content"><h2>{detail.name}</h2><p className="figure-panel-status">{t.wishlistRemaining}: {detail.quantity_remaining} · {detail.desired_origin ? t[detail.desired_origin] : t.wishlistAny} · {priorityName(detail.priority)}{detail.target_price_minor !== null ? ` · ${moneyText(detail.target_price_minor)}` : ''}</p>{detail.notes && <p>{detail.notes}</p>}<div className="figure-panel-actions"><button className="secondary" onClick={() => { setEditing(editing === detail.id ? null : detail.id); setSelected(null); }}>{t.edit}</button><button className="primary" onClick={() => { setSelected(selected === detail.id ? null : detail.id); setEditing(null); }}>{t.wishlistTransfer}</button><button className="secondary danger" onClick={() => void remove(detail)}>{t.delete}</button></div>
      {editing === detail.id && <form className="wishlist-transfer" onSubmit={event => void edit(event, detail)}><div className="form-row"><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue={detail.quantity_remaining} required /></label><label>{t.wishlistPriority}<select name="priority" defaultValue={detail.priority}><option value="1">{t.wishlistHigh}</option><option value="2">{t.wishlistNormal}</option><option value="3">{t.wishlistLow}</option></select></label></div><div className="form-row"><label>{t.wishlistDesired}<select name="origin" defaultValue={detail.desired_origin || ''}><option value="">{t.wishlistAny}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.wishlistTargetPrice}<input name="target_price" type="number" min="0" step="0.01" defaultValue={detail.target_price_minor === null ? '' : (detail.target_price_minor / 100).toFixed(2)} placeholder="PLN" /></label></div><label>{t.notes}<input name="notes" maxLength={4000} defaultValue={detail.notes || ''} /></label><button className="primary" disabled={busy}>{t.edit}</button></form>}
      {selected === detail.id && <form className="wishlist-transfer" onSubmit={event => void transfer(event, detail)}><div className="form-row"><label>{t.quantity}<input name="quantity" type="number" min="1" max={detail.quantity_remaining} defaultValue="1" required /></label><label>{t.origin}<select name="origin" defaultValue={detail.desired_origin || 'lego'}><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label></div><div className="form-row"><label>{t.condition}<select name="condition" defaultValue="used"><option value="new">{t.new}</option><option value="used">{t.used}</option><option value="damaged">{t.damaged}</option></select></label><label>{t.completeness}<select name="completeness"><option value="">{t.unknown}</option><option value="complete">{t.complete}</option><option value="incomplete">{t.incomplete}</option></select></label></div><label>{t.wishlistPurchasePrice}<input name="purchase_price" type="number" min="0" step="0.01" placeholder="PLN" /></label><button className="primary" disabled={busy}>{t.wishlistTransfer}</button></form>}
    </div></aside></div>}
    {zoom && detail?.image_url && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={`${t.enlargePhoto}: ${detail.name}`} onClick={() => setZoom(false)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(false)}>{t.close}</button><img src={detail.image_url} alt={detail.name} /><strong>{detail.name}</strong></div></div>}
  </section>;
}
