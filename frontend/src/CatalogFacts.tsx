import { useEffect, useState } from 'react';
import { api } from './api';
type Facts = { first_year: number | null; num_parts: number; sets: { set_num: string; name: string; year: number; quantity: number }[] };

export function CatalogFacts({ externalId, pl, sets = false }: { externalId: string; pl: boolean; sets?: boolean }) {
  const [facts, setFacts] = useState<Facts | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFacts(null); setFailed(false);
    const abort = new AbortController();
    api<Facts>(`catalog/figures/${externalId}/details`, { signal: abort.signal }).then(setFacts).catch(() => { if (!abort.signal.aborted) setFailed(true); });
    return () => abort.abort();
  }, [externalId]);
  if (failed) return <p className="hint">{pl ? 'Dodatkowe dane katalogowe są chwilowo niedostępne.' : 'Additional catalog details are temporarily unavailable.'}</p>;
  if (!facts) return <p className="hint" role="status">{pl ? 'Ładowanie…' : 'Loading…'}</p>;
  return sets ? <div className="detail-sets">{facts.sets.length ? facts.sets.map(set => <a href={`https://rebrickable.com/sets/${encodeURIComponent(set.set_num)}/`} target="_blank" rel="noreferrer" key={set.set_num}><strong>{set.name}</strong><span>{set.set_num} · {set.year} · ×{set.quantity} ↗</span></a>) : <p className="hint">{pl ? 'Brak powiązanych zestawów w lokalnym katalogu.' : 'No related sets in the local catalog.'}</p>}</div> : <div className="detail-facts"><span>{pl ? 'Pierwsze wystąpienie w zestawie' : 'First appearance in a set'}</span><strong>{facts.first_year ?? '—'}</strong><span>{pl ? 'Elementy' : 'Parts'}</span><strong>{facts.num_parts}</strong></div>;
}
