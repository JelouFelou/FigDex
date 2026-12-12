import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight, Maximize2, X } from 'lucide-react';

export type DialogFigure = { id: string; name: string; image_url: string | null };
export function FigureDialog({ figure, figures, label, closeLabel, onClose, onSelect, onZoom, children }: {
  figure: DialogFigure; figures: DialogFigure[]; label: string; closeLabel: string;
  onClose: () => void; onSelect: (id: string) => void; onZoom: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [zoom, setZoom] = useState(false);
  const index = figures.findIndex(item => item.id === figure.id);
  const select = (offset: number) => { const next = figures[index + offset]; if (next) onSelect(next.id); };
  useEffect(() => {
    ref.current?.showModal();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previous; };
  }, []);
  return <dialog ref={ref} className="figure-detail-dialog" aria-label={`${label}: ${figure.name}`} onCancel={event => { event.preventDefault(); if (zoom) setZoom(false); else onClose(); }} onClick={event => { if (event.target === ref.current) { const rect = ref.current.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) onClose(); } }}>
    <header className="detail-topline"><span>{label}</span><div><button className="secondary" disabled={index <= 0} onClick={() => select(-1)} aria-label="Poprzednia / Previous"><ChevronLeft size={17} /></button><button className="secondary" disabled={index < 0 || index >= figures.length - 1} onClick={() => select(1)} aria-label="Następna / Next"><ChevronRight size={17} /></button><button className="icon-button" onClick={onClose} aria-label={closeLabel}><X size={21} /></button></div></header>
    <div className="detail-columns"><div className="detail-visual"><button className="detail-main-image" disabled={!figure.image_url} onClick={() => setZoom(true)} aria-label={figure.name}>{figure.image_url ? <img key={figure.id} src={figure.image_url} alt={figure.name} onError={event => { event.currentTarget.hidden = true; }} /> : <span>—</span>}<Maximize2 size={20} /></button><div className="detail-filmstrip">{figures.slice(Math.max(0, index - 2), Math.max(0, index - 2) + 5).map(item => <button className={item.id === figure.id ? 'selected' : ''} key={item.id} onClick={() => onSelect(item.id)} aria-label={item.name} aria-pressed={item.id === figure.id}>{item.image_url ? <img src={item.image_url} alt="" /> : <span>{item.name}</span>}</button>)}</div></div><div className="detail-information">{children}</div></div>
    {zoom && <div className="photo-lightbox" role="dialog" aria-modal="true" aria-label={figure.name} onClick={() => setZoom(false)}><div onClick={event => event.stopPropagation()}><button className="secondary" onClick={() => setZoom(false)}>{closeLabel}</button><img src={figure.image_url ?? ''} alt={figure.name} /></div></div>}
  </dialog>;
}
