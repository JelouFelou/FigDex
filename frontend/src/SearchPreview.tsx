import { useEffect, useRef, useState } from 'react';
import { api } from './api';

export function SearchPreview({ query, language, onOpen }: { query: string; language: string; onOpen: (query: string) => void }) {
  const [items, setItems] = useState<{ external_id: string; name: string; image_url: string | null }[]>([]);
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Record<string, { quantity: number; wishlist: boolean; replica: number; lego: number; damaged: number }>>({});
  const ref = useRef<HTMLDivElement>(null);
  const dismissed = useRef(false);
  useEffect(() => {
    dismissed.current = false;
    setOpen(false);
    if (query.trim().length < 2) { setItems([]); return; }
    const abort = new AbortController();
    const timer = setTimeout(() => {
      api<{ items: typeof items }>(`catalog/index/search?q=${encodeURIComponent(query.trim())}&page_size=6`, { signal: abort.signal }).then(value => {
        const found = value.items.slice(0, 6); setItems(found); if (!dismissed.current) setOpen(true); setStatus({});
        if (found.length) void api<typeof status>(`catalog/status?ids=${found.map(item => item.external_id).join(',')}`, { signal: abort.signal }).then(setStatus).catch(() => undefined);
      }).catch(() => setItems([]));
    }, 250);
    return () => { abort.abort(); clearTimeout(timer); };
  }, [query]);
  useEffect(() => {
    const close = (event: PointerEvent) => { if (!ref.current?.parentElement?.contains(event.target as Node)) { dismissed.current = true; setOpen(false); } };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape' || event.key === 'Enter') { dismissed.current = true; setOpen(false); } };
    document.addEventListener('pointerdown', close); document.addEventListener('keydown', key);
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', key); };
  }, []);
  if (!open || !items.length) return null;
  return <div ref={ref} className="search-preview" aria-label={language === 'pl' ? 'Szybkie wyniki katalogu' : 'Quick catalog results'}>
    <span>{language === 'pl' ? 'W całym katalogu' : 'Across the catalog'}</span>
    {items.map(item => <button type="button" className={status[item.external_id]?.quantity ? 'owned' : 'unowned'} key={item.external_id} onClick={() => { setOpen(false); onOpen(item.external_id); }}>{item.image_url && <img src={item.image_url} alt="" />}<strong>{item.name}</strong><small>{status[item.external_id]?.quantity ? `✓ ×${status[item.external_id].quantity}` : ''}{status[item.external_id]?.damaged ? ' ⚠' : ''}{status[item.external_id]?.wishlist ? ' ◧ Wishlist' : ''}{status[item.external_id]?.replica && !status[item.external_id]?.lego ? (language === 'pl' ? ' Replika' : ' Replica') : ''}</small></button>)}
    <button type="button" className="search-preview-all" onClick={() => { setOpen(false); onOpen(query); }}>{language === 'pl' ? 'Zobacz wszystkie wyniki' : 'See all results'} →</button>
  </div>;
}
