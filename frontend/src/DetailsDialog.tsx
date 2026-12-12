import { useEffect, useState, type FormEvent } from 'react';
import { Pencil, Trash2, Heart } from 'lucide-react';
import { api, ApiError, type Batch, type VariantCard } from './api';
import { messages } from './i18n';
import { FigureDialog } from './FigureDialog';
import { CatalogFacts } from './CatalogFacts';
import { CollectionQuickAdd } from './CollectionQuickAdd';

type Words = typeof messages.pl;

export function DetailsDialog({ card, cards, onSelect, t, onClose, onChanged, onDeleted }: {
  card: VariantCard; t: Words; onClose: () => void; onChanged: () => void; onDeleted: (id: string) => void;
  cards: VariantCard[]; onSelect: (card: VariantCard) => void;
}) {
  const [batches, setBatches] = useState<Batch[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [photoBusy, setPhotoBusy] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [tab, setTab] = useState('copies');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [favorite, setFavorite] = useState(card.favorite);
  useEffect(() => {
    setBatches([]); setSelected(null); setError(''); setFavorite(card.favorite);
    const abort = new AbortController();
    api<Batch[]>(`collection/${card.figure_id}/batches`, { signal: abort.signal }).then(setBatches).catch(() => { if (!abort.signal.aborted) setError(t.error); });
    return () => abort.abort();
  }, [card.figure_id, t.error]);
  async function toggleFavorite() {
    try { await api(`favorites/${card.figure_id}`, { method: favorite ? 'DELETE' : 'PUT' }); setFavorite(value => !value); onChanged(); }
    catch { setError(t.saveError); }
  }
  const externalId = card.image_url?.match(/\/catalog\/index\/images\/(fig-\d+)/)?.[1];
  async function updateCopies(batch: Batch, patch: { quantity?: number; condition?: string }) {
    if (saving) return;
    setSaving(true); setError('');
    try {
      await api(`batches/${batch.id}`, { method: 'PATCH', body: JSON.stringify({ version: batch.version, scope: 'batch', origin: batch.origin, quantity: batch.quantity, condition: batch.condition, completeness: batch.completeness, notes: batch.notes, purchase_price_minor: batch.purchase_price_minor, ...patch }) });
      setBatches(await api<Batch[]>(`collection/${card.figure_id}/batches`)); onChanged();
    } catch (e) { setError(e instanceof ApiError && e.status === 409 ? t.changed : t.saveError); } finally { setSaving(false); }
  }
  async function updateNote(batch: Batch, notes: string) {
    if (notes === (batch.notes ?? '')) return;
    setSaving(true); setSaved(false); setError('');
    try {
      await api(`batches/${batch.id}`, { method: 'PATCH', body: JSON.stringify({ version: batch.version, scope: 'batch', origin: batch.origin, quantity: batch.quantity, condition: batch.condition, completeness: batch.completeness, notes: notes || null, purchase_price_minor: batch.purchase_price_minor }) });
      setBatches(await api<Batch[]>(`collection/${card.figure_id}/batches`)); onChanged(); setSaved(true);
    } catch (e) { setError(e instanceof ApiError && e.status === 409 ? t.changed : t.saveError); } finally { setSaving(false); }
  }
  async function save(event: FormEvent<HTMLFormElement>, batch: Batch) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    try {
      await api(`batches/${batch.id}`, { method: 'PATCH', body: JSON.stringify({
        version: batch.version, scope: data.scope, origin: data.origin,
        condition: data.damaged ? 'damaged' : batch.condition === 'damaged' ? 'used' : batch.condition,
        completeness: batch.completeness, quantity: Number(data.quantity), notes: data.notes || null,
        purchase_price_minor: batch.purchase_price_minor,
      }) });
      onChanged(); setSelected(null);
      setBatches(await api<Batch[]>(`collection/${card.figure_id}/batches`));
    } catch (e) { setError(e instanceof ApiError && e.status === 409 ? t.changed : t.saveError); }
  }
  async function remove(batch: Batch) {
    if (!window.confirm(t.deleteConfirm)) return;
    try {
      const result = await api<{ undo_id: string }>(`batches/${batch.id}/delete`, {
        method: 'POST', body: JSON.stringify({ version: batch.version, scope: 'batch' }),
      });
      onDeleted(result.undo_id); onClose();
    } catch (e) { setError(e instanceof ApiError && e.status === 409 ? t.changed : t.saveError); }
  }
  async function uploadPhoto(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get('photo');
    if (!(file instanceof File) || file.size === 0 || photoBusy) return;
    if (file.size > 10 * 1024 * 1024) { setError(t.photoInvalid); return; }
    setPhotoBusy(true); setError('');
    try {
      const response = await fetch(`/api/v1/collection/${card.figure_id}/${card.origin}/photo`, {
        method: 'PUT', headers: { 'X-FigDex-Request': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file,
      });
      if (!response.ok) throw new Error('upload_failed');
      onChanged(); onClose();
    } catch { setError(t.photoError); } finally { setPhotoBusy(false); }
  }
  return <FigureDialog figure={{ id: card.figure_id, name: card.name, image_url: card.image_url }} figures={cards.map(item => ({ id: item.figure_id, name: item.name, image_url: item.image_url }))} label={t.details} closeLabel={t.close} onClose={() => { if (zoom) setZoom(false); else if (!saving) onClose(); }} onSelect={id => { if (!saving) { const next = cards.find(item => item.figure_id === id); if (next) onSelect(next); } }} onZoom={() => setZoom(true)}>
    <p className="hint">{card.theme || t.noTheme}</p><h2>{card.name}</h2>
    <button className={`detail-favorite${favorite ? ' active' : ''}`} aria-pressed={favorite} onClick={() => void toggleFavorite()}><Heart size={17} fill={favorite ? 'currentColor' : 'none'} />{t.favorites}</button>
    <p className="figure-panel-status">✓ {t.owned}: {batches.reduce((sum, batch) => sum + batch.quantity, 0)}</p>
    <CollectionQuickAdd key={card.figure_id} card={card} t={t} detail onChanged={() => { onChanged(); void api<Batch[]>(`collection/${card.figure_id}/batches`).then(setBatches).catch(() => setError(t.error)); }} />
    <div className="detail-tabs"><button className={tab === 'copies' ? 'active' : ''} onClick={() => setTab('copies')}>{t.quantity}</button><button className={tab === 'notes' ? 'active' : ''} onClick={() => setTab('notes')}>{t === messages.pl ? 'Notatki' : 'Notes'}</button>{externalId && <><button className={tab === 'details' ? 'active' : ''} onClick={() => setTab('details')}>{t.details}</button><button className={tab === 'sets' ? 'active' : ''} onClick={() => setTab('sets')}>{t === messages.pl ? 'Zestawy' : 'Sets'}</button></>}</div>
    {externalId && (tab === 'details' || tab === 'sets') && <CatalogFacts externalId={externalId} pl={t === messages.pl} sets={tab === 'sets'} />}
    {!card.catalogued && <form className="photo-upload" onSubmit={event => void uploadPhoto(event)}><label>{t.ownPhoto}<input name="photo" type="file" accept="image/jpeg,image/png,image/webp" required /></label><button className="secondary" disabled={photoBusy}>{photoBusy ? t.saving : t.savePhoto}</button></form>}
    {tab === 'notes' && batches.map(batch => <label key={batch.id} className="batch-panel">{t[batch.origin]} ×{batch.quantity}<textarea className="detail-note" key={`${batch.id}:${batch.version}`} defaultValue={batch.notes ?? ''} maxLength={4000} disabled={saving} onBlur={event => void updateNote(batch, event.target.value)} aria-label={`${t.notes}: ${t[batch.origin]}`} /></label>)}
    {tab === 'notes' && <p className="detail-note-status" role="status">{saving ? t.saving : saved ? t.saved : t === messages.pl ? 'Notatki zapisują się po opuszczeniu pola.' : 'Notes save when you leave the field.'}</p>}
    {tab === 'copies' && batches.map(batch => <div className="batch-panel" key={batch.id}>
      <div className="batch-heading"><strong>{t[batch.origin]} · ×{batch.quantity}</strong>{batch.condition === 'damaged' && <span>{t.damaged}</span>}</div>
      {selected !== batch.id && <div className="copy-inline-controls"><label>{t.quantity}<input key={`${batch.id}:${batch.version}`} aria-label={`${t.quantity}: ${t[batch.origin]}`} type="number" min="1" max="10000" defaultValue={batch.quantity} disabled={saving} onBlur={event => { if (event.currentTarget.checkValidity() && Number(event.target.value) !== batch.quantity) void updateCopies(batch, { quantity: Number(event.target.value) }); }} /></label><label className="checkbox-row"><input type="checkbox" checked={batch.condition === 'damaged'} disabled={saving} onChange={event => void updateCopies(batch, { condition: event.target.checked ? 'damaged' : 'used' })} />{t.damaged}</label></div>}
      {selected === batch.id ? <form onSubmit={event => void save(event, batch)}><fieldset>
        <div className="form-row"><label>{t.origin}<select name="origin" defaultValue={batch.origin}><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue={batch.quantity} required /></label></div>
        <label className="checkbox-row"><input name="damaged" type="checkbox" defaultChecked={batch.condition === 'damaged'} />{t.damaged}</label>
        <label>{t.scope}<select name="scope" defaultValue="batch"><option value="batch">{t.wholeBatch}</option><option value="one">{t.oneCopy}</option></select></label><label>{t.notes}<textarea name="notes" defaultValue={batch.notes ?? ''} maxLength={4000} /></label>
      </fieldset><div className="dialog-actions"><button type="button" className="secondary" onClick={() => setSelected(null)}>{t.cancel}</button><button className="primary">{t.save}</button></div></form> : <div className="batch-actions"><button className="secondary" onClick={() => setSelected(batch.id)}><Pencil size={14} />{t.edit}</button><button className="secondary danger" onClick={() => void remove(batch)}><Trash2 size={14} />{t.delete}</button></div>}
    </div>)}
    {error && <p className="error" role="alert">{error}</p>}
    {zoom && card.image_url && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={`${t.enlargePhoto}: ${card.name}`} onClick={() => setZoom(false)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(false)}>{t.close}</button><img src={card.image_url} alt={card.name} /><strong>{card.name}</strong></div></div>}
  </FigureDialog>;
}
