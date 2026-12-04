import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Pencil, Trash2, X } from 'lucide-react';
import { api, ApiError, type Batch, type VariantCard } from './api';
import { messages } from './i18n';

type Words = typeof messages.pl;

export function DetailsDialog({ card, t, onClose, onChanged, onDeleted }: {
  card: VariantCard; t: Words; onClose: () => void; onChanged: () => void; onDeleted: (id: string) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [photoBusy, setPhotoBusy] = useState(false);
  const [zoom, setZoom] = useState(false);
  useEffect(() => { ref.current?.showModal(); }, []);
  useEffect(() => { api<Batch[]>(`collection/${card.figure_id}/batches`).then(setBatches).catch(() => setError(t.error)); }, [card.figure_id, t.error]);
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
  return <dialog ref={ref} className="collection-detail-drawer" onCancel={event => { if (zoom) { event.preventDefault(); setZoom(false); } else onClose(); }} aria-label={`${t.details}: ${card.name}`}>
    <div className="dialog-heading"><div><span className="eyebrow">FIGDEX / {t.collection}</span><h2>{card.name}</h2></div><button className="icon-button" onClick={onClose} aria-label={t.close}><X size={20} /></button></div>
    <button className="collection-detail-image" type="button" disabled={!card.image_url} onClick={() => setZoom(true)} aria-label={`${t.enlargePhoto}: ${card.name}`}>{card.image_url ? <img src={card.image_url} alt={card.name} referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!card.image_url}>{t.noImage}</span></button>
    <p className="hint">{t.details} · {card.theme || t.noTheme}</p>
    {!card.catalogued && <form className="photo-upload" onSubmit={event => void uploadPhoto(event)}><label>{t.ownPhoto}<input name="photo" type="file" accept="image/jpeg,image/png,image/webp" required /></label><button className="secondary" disabled={photoBusy}>{photoBusy ? t.saving : t.savePhoto}</button></form>}
    {batches.map(batch => <div className="batch-panel" key={batch.id}>
      <div className="batch-heading"><strong>{t[batch.origin]} · ×{batch.quantity}</strong>{batch.condition === 'damaged' && <span>{t.damaged}</span>}</div>
      {selected === batch.id ? <form onSubmit={event => void save(event, batch)}><fieldset>
        <div className="form-row"><label>{t.origin}<select name="origin" defaultValue={batch.origin}><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" defaultValue={batch.quantity} required /></label></div>
        <label className="checkbox-row"><input name="damaged" type="checkbox" defaultChecked={batch.condition === 'damaged'} />{t.damaged}</label>
        <label>{t.scope}<select name="scope" defaultValue="batch"><option value="batch">{t.wholeBatch}</option><option value="one">{t.oneCopy}</option></select></label><label>{t.notes}<textarea name="notes" defaultValue={batch.notes ?? ''} maxLength={4000} /></label>
      </fieldset><div className="dialog-actions"><button type="button" className="secondary" onClick={() => setSelected(null)}>{t.cancel}</button><button className="primary">{t.save}</button></div></form> : <div className="batch-actions"><button className="secondary" onClick={() => setSelected(batch.id)}><Pencil size={14} />{t.edit}</button><button className="secondary danger" onClick={() => void remove(batch)}><Trash2 size={14} />{t.delete}</button></div>}
    </div>)}
    {error && <p className="error" role="alert">{error}</p>}
    {zoom && card.image_url && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={`${t.enlargePhoto}: ${card.name}`} onClick={() => setZoom(false)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(false)}>{t.close}</button><img src={card.image_url} alt={card.name} /><strong>{card.name}</strong></div></div>}
  </dialog>;
}
