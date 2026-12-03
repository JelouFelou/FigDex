import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from './api';
import { messages } from './i18n';

type Entry = { id: string; figure_id: string; name: string; desired_origin: 'lego'|'replica'|'third_party'|null; quantity_remaining: number; priority: number; target_price_minor: number|null; notes: string|null; version: number };
type Words = typeof messages.pl;
const moneyMinor = (value: FormDataEntryValue | undefined) => value === undefined || value === '' ? null : Math.round(Number(value) * 100);
const moneyText = (minor: number) => `${(minor / 100).toFixed(2)} PLN`;

export function WishlistView({ t, revision, onChanged, onTransferred }: { t: Words; revision: number; onChanged: () => void; onTransferred: (undoId: string) => void }) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string|null>(null);
  const [editing, setEditing] = useState<string|null>(null);
  const createKey = useRef(crypto.randomUUID());
  const transferKey = useRef(crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const refresh = () => api<Entry[]>('wishlist').then(setEntries).catch(() => setError(t.error));
  useEffect(() => { void refresh(); }, [revision]);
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
      await refresh();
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
  return <section className="catalog-view wishlist-view">
    <form className="wishlist-add" onSubmit={event => void add(event)}><h2>{t.wishlistAdd}</h2><div className="form-row"><label>{t.name}<input name="name" required maxLength={200} /></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue="1" required /></label></div><div className="form-row"><label>{t.wishlistDesired}<select name="origin"><option value="">{t.wishlistAny}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.wishlistPriority}<select name="priority" defaultValue="2"><option value="1">{t.wishlistHigh}</option><option value="2">{t.wishlistNormal}</option><option value="3">{t.wishlistLow}</option></select></label></div><div className="form-row"><label>{t.wishlistTargetPrice}<input name="target_price" type="number" min="0" step="0.01" placeholder="PLN" /></label><label>{t.notes}<input name="notes" maxLength={4000} /></label></div><button className="primary" disabled={busy}>{t.wishlistAdd}</button></form>
    <div className="catalog-list">{entries.map(entry => <article key={entry.id} className="wishlist-entry">
      <div><strong>{entry.name}</strong><p>{t.wishlistRemaining}: {entry.quantity_remaining} · {entry.desired_origin ? t[entry.desired_origin] : t.wishlistAny} · {t.wishlistPriority}: {entry.priority === 1 ? t.wishlistHigh : entry.priority === 2 ? t.wishlistNormal : t.wishlistLow}{entry.target_price_minor !== null ? ` · ${t.wishlistTargetPrice}: ${moneyText(entry.target_price_minor)}` : ''}</p>{entry.notes && <p>{entry.notes}</p>}</div>
      <button className="secondary" onClick={() => { setEditing(editing === entry.id ? null : entry.id); setSelected(null); }}>{t.edit}</button>
      <button className="secondary" onClick={() => { setSelected(selected === entry.id ? null : entry.id); setEditing(null); }}>{t.wishlistTransfer}</button>
      <button className="secondary danger" onClick={() => void remove(entry)}>{t.delete}</button>
      {editing === entry.id && <form className="wishlist-transfer" onSubmit={event => void edit(event, entry)}>
        <div className="form-row"><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue={entry.quantity_remaining} required /></label><label>{t.wishlistPriority}<select name="priority" defaultValue={entry.priority}><option value="1">{t.wishlistHigh}</option><option value="2">{t.wishlistNormal}</option><option value="3">{t.wishlistLow}</option></select></label></div>
        <div className="form-row"><label>{t.wishlistDesired}<select name="origin" defaultValue={entry.desired_origin || ''}><option value="">{t.wishlistAny}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.wishlistTargetPrice}<input name="target_price" type="number" min="0" step="0.01" defaultValue={entry.target_price_minor === null ? '' : (entry.target_price_minor / 100).toFixed(2)} placeholder="PLN" /></label></div>
        <label>{t.notes}<input name="notes" maxLength={4000} defaultValue={entry.notes || ''} /></label><button className="primary" disabled={busy}>{t.edit}</button>
      </form>}
      {selected === entry.id && <form className="wishlist-transfer" onSubmit={event => void transfer(event, entry)}><div className="form-row"><label>{t.quantity}<input name="quantity" type="number" min="1" max={entry.quantity_remaining} defaultValue="1" required /></label><label>{t.origin}<select name="origin" defaultValue={entry.desired_origin || 'lego'}><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label></div><div className="form-row"><label>{t.condition}<select name="condition" defaultValue="used"><option value="new">{t.new}</option><option value="used">{t.used}</option><option value="damaged">{t.damaged}</option></select></label><label>{t.completeness}<select name="completeness"><option value="">{t.unknown}</option><option value="complete">{t.complete}</option><option value="incomplete">{t.incomplete}</option></select></label></div><label>{t.wishlistPurchasePrice}<input name="purchase_price" type="number" min="0" step="0.01" placeholder="PLN" /></label><button className="primary" disabled={busy}>{t.wishlistTransfer}</button></form>}
    </article>)}</div>
    {entries.length === 0 && <p className="hint">{t.wishlistEmpty}</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </section>;
}
