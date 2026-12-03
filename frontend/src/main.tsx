import { StrictMode, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ArrowRight, Box, Boxes, Check, ChevronLeft, ChevronRight,
  CircleHelp, Database, Grid2X2, LayoutDashboard, Library, Plus, Search, Settings,
  ShieldCheck, Sparkles, X, Heart, BookOpen, ListPlus,
} from 'lucide-react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { api, ApiError, type Card, type CollectionPage, type Statistics } from './api';
import { messages, type Language } from './i18n';
import './styles.css';
import { DetailsDialog } from './DetailsDialog';
import { CatalogView, type CatalogRequest } from './CatalogView';
import { WishlistView } from './WishlistView';
import { SetsView } from './SetsView';

type View = 'dashboard' | 'collection' | 'favorites' | 'catalog' | 'wishlist' | 'sets' | 'settings';
type Words = typeof messages.pl;

function FigureMark() {
  return <div className="figure-mark" aria-hidden="true"><i /><b /><span /><em /></div>;
}

function AddDialog({ t, figure, onClose, onSaved }: {
  t: Words; figure: Card | null; onClose: () => void; onSaved: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const key = useRef(crypto.randomUUID());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { dialog.current?.showModal(); }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const data = Object.fromEntries(new FormData(event.currentTarget));
    setSaving(true); setError('');
    try {
      await api('collection', {
        method: 'POST', headers: { 'Idempotency-Key': key.current },
        body: JSON.stringify({
          ...(figure ? { figure_id: figure.figure_id } : { name: data.name, theme: data.theme || null }),
          origin: data.origin, condition: data.condition, quantity: Number(data.quantity),
          completeness: data.completeness || null, notes: data.notes || null,
        }),
      });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError && e.status === 409 ? t.conflict : t.saveError);
      setSaving(false);
    }
  }

  return <dialog ref={dialog} onCancel={event => {
    if (saving) event.preventDefault(); else onClose();
  }} aria-labelledby="dialog-title">
    <form onSubmit={submit}>
      <div className="dialog-heading"><div><span className="eyebrow">FIGDEX / {t.collection}</span>
        <h2 id="dialog-title">{figure ? t.addMore : t.add}</h2></div>
        <button type="button" className="icon-button" onClick={onClose} disabled={saving} aria-label={t.close}><X size={20} /></button>
      </div>
      <p className="hint">{figure ? t.addExistingHint : t.manualHint}</p>
      {figure && <div className="existing-name">{figure.name}</div>}
      <fieldset disabled={saving}>
        {!figure && <><label>{t.name} <small>({t.required})</small><input name="name" required maxLength={200} autoFocus /></label>
          <label>{t.theme} <small>({t.optional})</small><input name="theme" maxLength={120} /></label></>}
        <div className="form-row"><label>{t.origin}<select name="origin" defaultValue={figure?.origin ?? 'lego'}>
          <option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option>
        </select></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" step="1" defaultValue="1" required /></label></div>
        <div className="form-row"><label>{t.condition}<select name="condition" defaultValue="used">
          <option value="new">{t.new}</option><option value="used">{t.used}</option><option value="damaged">{t.damaged}</option>
        </select></label><label>{t.completeness}<select name="completeness" defaultValue="">
          <option value="">{t.unknown}</option><option value="complete">{t.complete}</option><option value="incomplete">{t.incomplete}</option>
        </select></label></div>
        <label>{t.notes} <small>({t.optional})</small><textarea name="notes" maxLength={4000} rows={3} /></label>
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
      <footer className="dialog-actions"><button type="button" className="secondary" onClick={onClose} disabled={saving}>{t.cancel}</button>
        <button className="primary" disabled={saving}>{saving ? t.saving : t.save}<ArrowRight size={16} /></button></footer>
    </form>
  </dialog>;
}

function CardGrid({ cards, t, onAdd, onDetails, onFavorite }: { cards: Card[]; t: Words; onAdd: (card: Card) => void; onDetails: (card: Card) => void; onFavorite: (card: Card) => void }) {
  const scroller = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState(4);
  useEffect(() => {
    if (!scroller.current) return;
    const observer = new ResizeObserver(entries => {
      setColumns(Math.max(1, Math.floor((entries[0].contentRect.width + 20) / 220)));
    });
    observer.observe(scroller.current);
    return () => observer.disconnect();
  }, []);
  const virtual = useVirtualizer({
    count: Math.ceil(cards.length / columns), getScrollElement: () => scroller.current,
    estimateSize: () => 314, overscan: 2,
  });
  return <div className="card-scroller" ref={scroller} style={{ height: `min(${Math.ceil(cards.length / columns) * 314}px, 670px, 65vh)` }}>
    <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
      {virtual.getVirtualItems().map(row => <div className="figure-row" key={row.index} style={{
        gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, transform: `translateY(${row.start}px)`,
      }}>
        {cards.slice(row.index * columns, (row.index + 1) * columns).map(card => <article className="figure-card" key={`${card.figure_id}:${card.origin}`}>
          <div className={`figure-image ${card.origin}`}><span className="quantity">×{card.quantity}</span><button className={`favorite-button ${card.favorite ? 'selected' : ''}`} onClick={() => onFavorite(card)} aria-label={`${t.favorites}: ${card.name} (${t[card.origin]})`} aria-pressed={card.favorite}><Heart size={17} fill={card.favorite ? 'currentColor' : 'none'} /></button>{card.image_url ? <img src={card.image_url} alt={card.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!card.image_url} className="image-fallback"><FigureMark /><span className="image-label">{t.noImage}</span></span>{card.image_is_reference && <span className="reference-badge">{t.referencePhoto}</span>}</div>
          <div className="figure-details"><div className="card-meta"><span className={`origin ${card.origin}`}>{t[card.origin]}</span>
            <button className="icon-button" aria-label={`${t.addMore}: ${card.name}`} onClick={() => onAdd(card)}><Plus size={18} /></button></div>
            <h3 title={card.name}>{card.name}</h3><p>{card.theme || t.noTheme}</p><button className="card-details" onClick={() => onDetails(card)}>{t.details}</button><div className="price">— <span>{t.noPrice}</span></div>
          </div>
        </article>)}
      </div>)}
    </div>
  </div>;
}

function App() {
  const [view, setView] = useState<View>('dashboard');
  const [language, setLanguage] = useState<Language>('pl');
  const [stats, setStats] = useState<Statistics | null>(null);
  const [collection, setCollection] = useState<CollectionPage | null>(null);
  const [query, setQuery] = useState('');
  const [headerQuery, setHeaderQuery] = useState('');
  const [searchScope, setSearchScope] = useState<'collection' | 'catalog'>('collection');
  const [catalogRequest, setCatalogRequest] = useState<CatalogRequest>(null);
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState(false);
  const [dialog, setDialog] = useState<{ figure: Card | null } | null>(null);
  const [details, setDetails] = useState<Card | null>(null);
  const [undoId, setUndoId] = useState<string | null>(null);
  const [transferUndoId, setTransferUndoId] = useState<string | null>(null);
  const [transferUndoError, setTransferUndoError] = useState(false);
  const [integrations, setIntegrations] = useState<{ rebrickable: { configured: boolean } } | null>(null);
  const [languageSaving, setLanguageSaving] = useState(false);
  const [settingsReady, setSettingsReady] = useState(false);
  const [settingsError, setSettingsError] = useState(false);
  const t = messages[language];

  useEffect(() => {
    const abort = new AbortController();
    setLoading(true); setError(false);
    // Debounce local search and abort stale responses as the user types.
    const timer = setTimeout(() => {
      Promise.all([
        api<Statistics>('statistics', { signal: abort.signal }),
        api<CollectionPage>(`collection?q=${encodeURIComponent(view === 'collection' || view === 'favorites' ? query : '')}&page=${view === 'collection' || view === 'favorites' ? page : 1}&page_size=48&favorites_only=${view === 'favorites'}`, { signal: abort.signal }),
      ]).then(([nextStats, nextCollection]) => {
        if (!abort.signal.aborted) { setStats(nextStats); setCollection(nextCollection); }
      }).catch(() => { if (!abort.signal.aborted) setError(true); })
        .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    }, query ? 300 : 0);
    return () => { abort.abort(); clearTimeout(timer); };
  }, [query, page, revision, view]);

  useEffect(() => {
    const abort = new AbortController();
    api<{ language: Language }>('settings', { signal: abort.signal }).then(settings => {
      if (!abort.signal.aborted) { setLanguage(settings.language); setSettingsReady(true); setSettingsError(false); }
    }).catch(() => {
      if (!abort.signal.aborted) { setSettingsReady(false); setSettingsError(true); }
    });
    return () => abort.abort();
  }, [revision]);

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = `FigDex — ${t[view]}`;
  }, [language, t, view]);

  useEffect(() => {
    if (view !== 'settings') return;
    const abort = new AbortController();
    api<{ rebrickable: { configured: boolean } }>('integrations', { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setIntegrations(value); })
      .catch(() => { if (!abort.signal.aborted) setIntegrations(null); });
    return () => abort.abort();
  }, [view]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(false), 5000);
    return () => clearTimeout(timer);
  }, [notice]);

  async function changeLanguage(value: Language) {
    setLanguageSaving(true);
    try {
      await api('settings', { method: 'PUT', body: JSON.stringify({ language: value }) });
      setLanguage(value);
      setSettingsError(false);
    } catch { setSettingsError(true); }
    finally { setLanguageSaving(false); }
  }

  async function toggleFavorite(card: Card) {
    try {
      await api(`favorites/${card.figure_id}/${card.origin}`, { method: card.favorite ? 'DELETE' : 'PUT' });
      setRevision(r => r + 1);
    } catch { setError(true); }
  }

  function submitGlobalSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const searched = headerQuery.trim();
    if (searchScope === 'catalog') {
      if (searched.length < 2) return;
      setCatalogRequest(previous => ({ query: searched, serial: (previous?.serial ?? 0) + 1 }));
      setView('catalog');
    } else {
      setQuery(searched);
      setPage(1);
      setView('collection');
    }
  }

  const nav = [
    { key: 'dashboard' as const, icon: LayoutDashboard },
    { key: 'collection' as const, icon: Boxes },
    { key: 'favorites' as const, icon: Heart },
    { key: 'catalog' as const, icon: BookOpen },
    { key: 'wishlist' as const, icon: ListPlus },
    { key: 'sets' as const, icon: Box },
    { key: 'settings' as const, icon: Settings },
  ];
  const metrics = [
    { label: t.copies, value: stats?.copies, icon: Box },
    { label: t.variants, value: stats?.variants, icon: Sparkles },
    { label: t.groups, value: stats?.groups, icon: Grid2X2, hint: t.groupExplanation },
    { label: t.duplicates, value: stats?.duplicates, icon: Library, hint: t.duplicateExplanation },
  ];

  return <>
    <a className="skip-link" href="#content">{t.skip}</a>
    <aside className="sidebar">
      <a className="brand" href="#" onClick={event => { event.preventDefault(); setView('dashboard'); }}><div className="brand-symbol"><Boxes size={25} /></div><span>Fig<span>Dex</span></span></a>
      <p className="brand-caption">{t.appSubtitle}</p>
      <div className="nav-label">{t.workspace}</div>
      <nav aria-label={t.workspace}>{nav.map(({ key, icon: Icon }) => <button key={key} className={view === key ? 'nav-item active' : 'nav-item'} aria-current={view === key ? 'page' : undefined} onClick={() => setView(key)}>
        <Icon size={19} /><span>{t[key]}</span>{key === 'collection' && stats && <small>{stats.groups}</small>}
      </button>)}</nav>
      <div className="sidebar-bottom"><div className="local-note"><ShieldCheck size={17} /><span>{t.local}</span><i /></div>
        <div className="profile"><div className="avatar">C</div><div><strong>Collector</strong><small>{t.privateSpace}</small></div></div></div>
    </aside>
    <div className="workspace"><header className="topbar"><div className="topbar-location"><span>FigDex</span><ChevronRight size={13} /><strong>{t[view]}</strong></div>
      <form className="global-search" role="search" onSubmit={submitGlobalSearch}>
        <select aria-label={t.searchScope} value={searchScope} onChange={event => setSearchScope(event.target.value as 'collection' | 'catalog')}><option value="collection">{t.collection}</option><option value="catalog">{t.catalog}</option></select>
        <Search size={17} aria-hidden="true" /><input type="search" aria-label={t.search} placeholder={searchScope === 'catalog' ? t.catalogQuery : t.searchPlaceholder} value={headerQuery} onChange={event => setHeaderQuery(event.target.value)} maxLength={100} />
        <button type="submit" aria-label={t.catalogSearch}>{t.catalogSearch}</button>
      </form>
      <button className="topbar-add" onClick={() => setDialog({ figure: null })}><Plus size={17} />{t.add}</button>
    </header>
      <main id="content">
        <div className="page-heading"><div><div className="eyebrow">{view === 'dashboard' ? 'COLLECTOR / FIGDEX' : `FIGDEX / ${t[view]}`}</div>
          <h1>{view === 'dashboard' ? t.hello : t[view]}</h1><p>{view === 'dashboard' ? t.intro : view === 'catalog' ? t.catalogIntro : view === 'wishlist' ? t.wishlistIntro : view === 'sets' ? (language === 'pl' ? 'Zarządzaj posiadanymi zestawami LEGO.' : 'Manage your owned LEGO sets.') : view === 'collection' || view === 'favorites' ? t.collectionIntro : t.settingsIntro}</p></div>
        </div>
        {(error || settingsError) && <div className="error error-banner" role="alert">{t.error}<button className="secondary" onClick={() => setRevision(r => r + 1)}>{t.retry}</button></div>}
        <div hidden={view !== 'catalog'}><CatalogView key={catalogRequest?.serial ?? 0} t={t} request={catalogRequest} revision={revision} onChanged={() => setRevision(r => r + 1)} /></div>
        {view === 'dashboard' && <>
          <div className="section-label">{t.overview}<span className="fine-line" /></div>
          <div className="metrics">{metrics.map(({ label, value, icon: Icon, hint }) => <article className="metric" key={label} title={hint}><div><span>{label}</span><Icon size={18} /></div><strong>{value === undefined ? '—' : new Intl.NumberFormat(language).format(value)}</strong>{hint && <CircleHelp className="metric-help" size={13} />}</article>)}</div>
        </>}
        {view === 'catalog' ? null : view === 'wishlist' ? <WishlistView t={t} revision={revision} onChanged={() => setRevision(r => r + 1)} onTransferred={setTransferUndoId} /> : view === 'sets' ? <SetsView language={language} onOpenCatalog={number => { setCatalogRequest(previous => ({ query: number, serial: (previous?.serial ?? 0) + 1 })); setView('catalog'); }} /> : view === 'settings' ? <div className="settings-stack"><section className="settings-card"><div className="settings-icon"><Settings size={22} /></div><div><h2>{t.language}</h2><p>{t.languageDescription}</p></div><select aria-label={t.language} value={language} disabled={languageSaving || !settingsReady} onChange={event => void changeLanguage(event.target.value as Language)}><option value="pl">Polski</option><option value="en">English</option></select></section>
          <section className="settings-card"><div className="settings-icon"><Database size={22} /></div><div><h2>{t.integrations}</h2><p>{t.integrationsText}</p><div className="provider-status"><span>Rebrickable</span><small>{integrations ? integrations.rebrickable.configured ? t.keyConfigured : t.keyMissing : t.pending}</small></div><p>{t.rebrickableSetup}</p><div className="provider-status"><span>BrickLink</span><small>{t.pending}</small></div></div></section>
        </div> : <section className="collection-section">
          <div className="collection-toolbar"><h2>{view === 'dashboard' ? t.latest : t[view]}<span>{collection?.total ?? '—'}</span></h2>
            {view === 'dashboard' && <button className="text-button" onClick={() => setView('collection')}>{t.seeAll}<ArrowRight size={16} /></button>}
          </div>
          {loading ? <div className="loading" role="status">{t.loading}<div className="loading-line" /></div> : collection && !error && (collection.items.length > 0 ? <>
            <CardGrid cards={collection.items} t={t} onAdd={figure => setDialog({ figure })} onDetails={setDetails} onFavorite={card => void toggleFavorite(card)} />
            {view !== 'dashboard' && collection.total > collection.page_size && <div className="pagination"><span>{t.page} {page} / {Math.ceil(collection.total / collection.page_size)}</span><button className="secondary" disabled={page === 1} onClick={() => setPage(p => p - 1)}><ChevronLeft size={16} />{t.previous}</button><button className="secondary" disabled={page * collection.page_size >= collection.total} onClick={() => setPage(p => p + 1)}>{t.next}<ChevronRight size={16} /></button></div>}
          </> : <div className="empty-state"><div className="empty-art"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><FigureMark /><span className="tiny-plus">+</span></div>
            <span className="eyebrow">{query ? 'FIGDEX' : '01 / FIGDEX'}</span><h2>{query ? t.noResults : view === 'favorites' ? t.favoritesEmpty : t.emptyTitle}</h2><p>{query ? t.noResultsText : view === 'favorites' ? t.favoritesEmptyText : t.emptyText}</p>
            {!query && view !== 'favorites' && <button className="secondary" onClick={() => setDialog({ figure: null })}><Plus size={17} />{t.add}</button>}
          </div>)}
        </section>}
      </main>
    </div>
    {dialog && <AddDialog t={t} figure={dialog.figure} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); setNotice(true); setRevision(r => r + 1); }} />}
    {details && <DetailsDialog card={details} t={t} onClose={() => setDetails(null)} onChanged={() => setRevision(r => r + 1)} onDeleted={id => { setUndoId(id); setRevision(r => r + 1); }} />}
    {undoId && <div className="toast" role="status">{t.deleted}<button className="secondary" onClick={() => { void api(`undo/${undoId}`, { method: 'POST' }).then(() => { setUndoId(null); setRevision(r => r + 1); }).catch(() => { setUndoId(null); setRevision(r => r + 1); }); }}>{t.undo}</button></div>}
    {transferUndoId && <div className="toast" role="status">{t.wishlistTransferred}<button className="secondary" onClick={() => { void api(`wishlist/transfers/${transferUndoId}/undo`, { method: 'POST' }).then(() => { setTransferUndoId(null); setTransferUndoError(false); setRevision(r => r + 1); }).catch(() => { setTransferUndoId(null); setTransferUndoError(true); }); }}>{t.undo}</button></div>}
    {transferUndoError && <div className="toast error" role="alert">{t.wishlistUndoUnavailable}<button className="secondary" onClick={() => setTransferUndoError(false)}>{t.close}</button></div>}
    {notice && <div className="toast" role="status"><Check size={18} />{t.saved}</div>}
  </>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
