import { useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { api, type VariantCard } from './api';
import { messages } from './i18n';

export function CollectionQuickAdd({ card, t, onChanged, detail = false }: { card: VariantCard; t: typeof messages.pl; onChanged: () => void; detail?: boolean }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<{ id: string; wished: boolean; origin: string } | null>(null);
  const [error, setError] = useState('');
  const [bookmark, setBookmark] = useState<boolean | null>(null);
  const externalId = card.image_url?.match(/\/catalog\/index\/images\/(fig-\d+)/)?.[1];
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);
  async function add(origin: string) {
    setBusy(true); setError('');
    try {
      const current = externalId ? await api<Record<string, { wishlist: boolean }>>(`catalog/status?ids=${externalId}`) : null;
      const result = await api<{ item_id: string }>('collection', { method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify({ figure_id: card.figure_id, origin, quantity: 1, condition: 'used', completeness: null }) });
      setCreated({ id: result.item_id, wished: !!(externalId && current?.[externalId]?.wishlist), origin }); setOpen(false); onChanged();
    } catch { setError(t.saveError); } finally { setBusy(false); }
  }
  async function undo() {
    setBusy(true);
    try {
      await api(`batches/${created?.id}/delete`, { method: 'POST', body: JSON.stringify({ version: 1, scope: 'batch' }) });
      if (created?.wished && created.origin === 'lego' && externalId) await api(`catalog/bookmarks/${externalId}`, { method: 'PUT' });
      setCreated(null); onChanged();
    }
    catch { setError(t.saveError); } finally { setBusy(false); }
  }
  async function wish() {
    if (!externalId) return;
    setBusy(true);
    try { await api(`catalog/bookmarks/${externalId}`, { method: bookmark ? 'DELETE' : 'PUT' }); setBookmark(!bookmark); setOpen(false); onChanged(); }
    catch { setError(t.saveError); } finally { setBusy(false); }
  }
  return <div ref={ref} className={detail ? 'detail-add-wrap' : 'collection-quick-wrap'}><button className={detail ? 'primary' : 'catalog-quick-add'} onClick={() => {
    setOpen(value => !value);
    if (externalId && !open) void api<Record<string, { wishlist: boolean }>>(`catalog/status?ids=${externalId}`).then(value => setBookmark(value[externalId].wishlist)).catch(() => undefined);
  }} aria-label={`${t.add}: ${card.name}`} aria-expanded={open}><Plus size={18} />{detail && t.addMore}</button>{open && <div className="catalog-quick-menu"><button disabled={busy} onClick={() => void add('lego')}>{t.lego} +1</button><button disabled={busy} onClick={() => void add('replica')}>{t.replica} +1</button>{externalId && <button disabled={busy || bookmark === null} onClick={() => void wish()}>{bookmark ? (t === messages.pl ? 'Usuń z wishlisty' : 'Remove bookmark') : t.wishlistAdd}</button>}</div>}{created && <div className="quick-add-confirmation" role="status">+1 <button disabled={busy} onClick={() => void undo()}>{t === messages.pl ? 'Cofnij' : 'Undo'}</button></div>}{error && <p className="error" role="alert">{error}</p>}</div>;
}
