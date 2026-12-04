import { StrictMode, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ArrowRight, Box, Boxes, Check, ChevronLeft, ChevronRight,
  Database, Plus, Search, Settings, X, Heart, BookOpen, ListPlus,
} from 'lucide-react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { api, ApiError, type Card, type CollectionPage, type Statistics } from './api';
import { messages, type Language } from './i18n';
import './styles.css';
import { DetailsDialog } from './DetailsDialog';
import { CatalogView, type CatalogRequest } from './CatalogView';
import { WishlistView } from './WishlistView';
import { SetsView } from './SetsView';

type View = 'collection' | 'catalog' | 'wishlist' | 'sets' | 'settings';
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

type CardSize = 'small' | 'standard' | 'large';
const cardSizes: Record<CardSize, { width: number; height: number }> = {
  small: { width: 184, height: 276 }, standard: { width: 220, height: 312 }, large: { width: 275, height: 356 },
};

function CardGrid({ cards, size, t, onAdd, onDetails, onFavorite }: { cards: Card[]; size: CardSize; t: Words; onAdd: (card: Card) => void; onDetails: (card: Card) => void; onFavorite: (card: Card) => void }) {
  const scroller = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState(4);
  const { width, height } = cardSizes[size];
  useEffect(() => {
    if (!scroller.current) return;
    const observer = new ResizeObserver(entries => {
      setColumns(Math.max(1, Math.floor((entries[0].contentRect.width + 16) / width)));
    });
    observer.observe(scroller.current);
    return () => observer.disconnect();
  }, [width]);
  const virtual = useVirtualizer({
    count: Math.ceil(cards.length / columns), getScrollElement: () => scroller.current,
    estimateSize: () => height, overscan: 2,
  });
  useEffect(() => { virtual.measure(); }, [size]);
  return <div className={`card-scroller size-${size}`} ref={scroller} style={{ height: `min(${Math.ceil(cards.length / columns) * height}px, 670px, 65vh)` }}>
    <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
      {virtual.getVirtualItems().map(row => <div className="figure-row" key={row.index} style={{
        gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, transform: `translateY(${row.start}px)`,
      }}>
        {cards.slice(row.index * columns, (row.index + 1) * columns).map(card => <article className="figure-card" key={`${card.figure_id}:${card.origin}`}>
          <div className={`figure-image ${card.origin}`}><span className="quantity">×{card.quantity}</span><button className={`favorite-button ${card.favorite ? 'selected' : ''}`} onClick={() => onFavorite(card)} aria-label={`${t.favorites}: ${card.name} (${t[card.origin]})`} aria-pressed={card.favorite}><Heart size={17} fill={card.favorite ? 'currentColor' : 'none'} /></button>{card.image_url ? <img src={card.image_url} alt={card.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}<span hidden={!!card.image_url} className="image-fallback"><FigureMark /><span className="image-label">{t.noImage}</span></span>{card.image_is_reference && <span className="reference-badge">{t.referencePhoto}</span>}</div>
          <div className="figure-details"><div className="card-meta"><span className={`origin ${card.origin}`}>{t[card.origin]}</span>
            <button className="icon-button" aria-label={`${t.addMore}: ${card.name}`} onClick={() => onAdd(card)}><Plus size={18} /></button></div>
            <h3 title={card.name}><button className="figure-open" onClick={() => onDetails(card)}>{card.name}</button></h3><p>{card.theme || t.noTheme}</p><div className="price">— <span>{t.noPrice}</span></div>
          </div>
        </article>)}
      </div>)}
    </div>
  </div>;
}

function App() {
  const [view, setView] = useState<View>('collection');
  const [language, setLanguage] = useState<Language>('pl');
  const [stats, setStats] = useState<Statistics | null>(null);
  const [collection, setCollection] = useState<CollectionPage | null>(null);
  const [query, setQuery] = useState('');
  const [originFilter, setOriginFilter] = useState('');
  const [themeFilter, setThemeFilter] = useState('');
  const [conditionFilter, setConditionFilter] = useState('');
  const [completenessFilter, setCompletenessFilter] = useState('');
  const [themes, setThemes] = useState<string[]>([]);
  const [favoriteFilter, setFavoriteFilter] = useState(false);
  const [sort, setSort] = useState<'name' | 'quantity' | 'newest'>('name');
  const [cardSize, setCardSize] = useState<CardSize>(() => {
    const saved = localStorage.getItem('figdex-card-size');
    return saved === 'small' || saved === 'large' ? saved : 'standard';
  });
  const [headerQuery, setHeaderQuery] = useState('');
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const searchInput = useRef<HTMLInputElement>(null);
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
  const noCollectionMatches = !!(
    query || originFilter || themeFilter || conditionFilter || completenessFilter
    || favoriteFilter || (stats?.copies ?? 0) > 0
  );

  useEffect(() => {
    const abort = new AbortController();
    setLoading(true); setError(false);
    // Debounce local search and abort stale responses as the user types.
    const timer = setTimeout(() => {
      Promise.all([
        api<Statistics>('statistics', { signal: abort.signal }),
        api<CollectionPage>(`collection?q=${encodeURIComponent(view === 'collection' ? query : '')}&page=${view === 'collection' ? page : 1}&page_size=48&sort=${sort}&favorites_only=${favoriteFilter}${originFilter ? `&origin=${originFilter}` : ''}${themeFilter ? `&theme=${encodeURIComponent(themeFilter)}` : ''}${conditionFilter ? `&condition=${conditionFilter}` : ''}${completenessFilter ? `&completeness=${completenessFilter}` : ''}`, { signal: abort.signal }),
      ]).then(([nextStats, nextCollection]) => {
        if (!abort.signal.aborted) { setStats(nextStats); setCollection(nextCollection); }
      }).catch(() => { if (!abort.signal.aborted) setError(true); })
        .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    }, query ? 300 : 0);
    return () => { abort.abort(); clearTimeout(timer); };
  }, [query, originFilter, themeFilter, conditionFilter, completenessFilter, favoriteFilter, sort, page, revision, view]);

  useEffect(() => {
    if (view !== 'collection') return;
    const abort = new AbortController();
    api<{ themes: string[] }>('collection/filters', { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setThemes(value.themes); })
      .catch(() => { if (!abort.signal.aborted) setThemes([]); });
    return () => abort.abort();
  }, [view, revision]);

  useEffect(() => {
    function focusSearch(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault(); searchInput.current?.focus();
      }
    }
    window.addEventListener('keydown', focusSearch);
    return () => window.removeEventListener('keydown', focusSearch);
  }, []);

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
    if (searched.length < 2) return;
    setCatalogRequest(previous => ({ query: searched, serial: (previous?.serial ?? 0) + 1 }));
    setView('catalog');
  }

  const nav = [
    { key: 'collection' as const, icon: Boxes },
    { key: 'catalog' as const, icon: BookOpen },
    { key: 'wishlist' as const, icon: ListPlus },
  ];

  return <>
    <a className="skip-link" href="#content">{t.skip}</a>
    <div className="workspace"><header className="topbar">
      <a className="brand" href="#" onClick={event => { event.preventDefault(); setView('collection'); }}><span>Fig<span>Dex</span></span></a>
      <nav className="primary-nav" aria-label={t.workspace}>{nav.map(({ key }) => <button key={key} className={view === key ? 'nav-item active' : 'nav-item'} aria-current={view === key ? 'page' : undefined} onClick={() => setView(key)}>{t[key]}</button>)}</nav>
      <form className="global-search" role="search" onSubmit={submitGlobalSearch}>
        <Search size={17} aria-hidden="true" /><input ref={searchInput} type="search" aria-label={t.search} placeholder={t.catalogQuery} value={headerQuery} onChange={event => setHeaderQuery(event.target.value)} maxLength={100} />
        <kbd>Ctrl K</kbd><button type="submit" aria-label={t.catalogSearch}>{t.catalogSearch}</button>
      </form>
      <div className="topbar-actions"><div className="add-menu-wrap"><button className="topbar-add" aria-expanded={addMenuOpen} aria-haspopup="menu" onClick={() => setAddMenuOpen(value => !value)}><Plus size={17} />{language === 'pl' ? 'Dodaj' : 'Add'}</button>
        {addMenuOpen && <div className="add-menu" role="menu"><button role="menuitem" onClick={() => { setAddMenuOpen(false); setView('catalog'); searchInput.current?.focus(); }}><Search size={16} />{language === 'pl' ? 'Znajdź figurkę' : 'Find a figure'}</button><button role="menuitem" onClick={() => { setAddMenuOpen(false); setDialog({ figure: null }); }}><Plus size={16} />{language === 'pl' ? 'Dodaj ręcznie' : 'Add manually'}</button><button role="menuitem" onClick={() => { setAddMenuOpen(false); setView('sets'); }}><Box size={16} />{language === 'pl' ? 'Importuj zestawy LEGO' : 'Import LEGO sets'}</button></div>}</div>
        <button className="settings-link" aria-label={t.settings} title={t.settings} aria-current={view === 'settings' ? 'page' : undefined} onClick={() => setView('settings')}><Settings size={19} /></button></div>
    </header>
      <main id="content">
        <div className="page-heading"><div>
          <h1>{t[view]}</h1>{view === 'collection' && <p>{stats ? `${new Intl.NumberFormat(language).format(stats.copies)} ${language === 'pl' ? 'egzemplarzy' : 'copies'}` : '—'}</p>}</div>
        </div>
        {(error || settingsError) && <div className="error error-banner" role="alert">{t.error}<button className="secondary" onClick={() => setRevision(r => r + 1)}>{t.retry}</button></div>}
        <div hidden={view !== 'catalog'}><CatalogView key={catalogRequest?.serial ?? 0} t={t} request={catalogRequest} revision={revision} onChanged={() => setRevision(r => r + 1)} /></div>
        {view === 'catalog' ? null : view === 'wishlist' ? <WishlistView t={t} revision={revision} onChanged={() => setRevision(r => r + 1)} onTransferred={setTransferUndoId} /> : view === 'sets' ? <SetsView language={language} onOpenCatalog={number => { setCatalogRequest(previous => ({ query: number, serial: (previous?.serial ?? 0) + 1 })); setView('catalog'); }} /> : view === 'settings' ? <div className="settings-stack"><section className="settings-card"><div className="settings-icon"><Settings size={22} /></div><div><h2>{t.language}</h2><p>{t.languageDescription}</p></div><select aria-label={t.language} value={language} disabled={languageSaving || !settingsReady} onChange={event => void changeLanguage(event.target.value as Language)}><option value="pl">Polski</option><option value="en">English</option></select></section>
          <section className="settings-card"><div className="settings-icon"><Database size={22} /></div><div><h2>{t.integrations}</h2><p>{t.integrationsText}</p><div className="provider-status"><span>Rebrickable</span><small>{integrations ? integrations.rebrickable.configured ? t.keyConfigured : t.keyMissing : t.pending}</small></div><p>{t.rebrickableSetup}</p><div className="provider-status"><span>BrickLink</span><small>{t.pending}</small></div></div></section>
          <section className="settings-card"><div className="settings-icon"><Box size={22} /></div><div><h2>{t.sets}</h2><p>{language === 'pl' ? 'Lista zestawów i stan pobierania ich figurek.' : 'Owned sets and figure retrieval status.'}</p></div><button className="secondary" onClick={() => setView('sets')}>{language === 'pl' ? 'Otwórz' : 'Open'}</button></section>
        </div> : <section className="collection-section">
          <div className="collection-toolbar"><h2>{language === 'pl' ? 'Twoje figurki' : 'Your figures'}<span>{collection?.total ?? '—'}</span></h2>
            <label className="search-box"><Search size={16} /><input type="search" aria-label={language === 'pl' ? 'Filtruj kolekcję' : 'Filter collection'} placeholder={language === 'pl' ? 'Filtruj kolekcję…' : 'Filter collection…'} value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} /></label>
            <div className="collection-controls"><select aria-label={language === 'pl' ? 'Pochodzenie' : 'Origin'} value={originFilter} onChange={event => { setOriginFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Wszystkie' : 'All origins'}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select>
              <button className={`favorite-filter ${favoriteFilter ? 'active' : ''}`} aria-pressed={favoriteFilter} onClick={() => { setFavoriteFilter(value => !value); setPage(1); }} title={t.favorites}><Heart size={16} fill={favoriteFilter ? 'currentColor' : 'none'} /><span>{t.favorites}</span></button>
              <select aria-label={language === 'pl' ? 'Sortowanie' : 'Sort'} value={sort} onChange={event => { setSort(event.target.value as typeof sort); setPage(1); }}><option value="name">{language === 'pl' ? 'Nazwa' : 'Name'}</option><option value="quantity">{language === 'pl' ? 'Ilość' : 'Quantity'}</option><option value="newest">{language === 'pl' ? 'Najnowsze' : 'Newest'}</option></select>
              <select aria-label={language === 'pl' ? 'Rozmiar kafelków' : 'Card size'} value={cardSize} onChange={event => { const next = event.target.value as CardSize; setCardSize(next); localStorage.setItem('figdex-card-size', next); }}><option value="small">{language === 'pl' ? 'Małe' : 'Small'}</option><option value="standard">{language === 'pl' ? 'Standardowe' : 'Standard'}</option><option value="large">{language === 'pl' ? 'Duże' : 'Large'}</option></select></div>
            <details className="collection-advanced"><summary>{language === 'pl' ? 'Więcej filtrów' : 'More filters'}</summary><div>
              <label>{language === 'pl' ? 'Motyw' : 'Theme'}<select aria-label={language === 'pl' ? 'Motyw kolekcji' : 'Collection theme'} value={themeFilter} onChange={event => { setThemeFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Wszystkie motywy' : 'All themes'}</option>{themes.map(theme => <option value={theme} key={theme}>{theme}</option>)}</select></label>
              <label>{language === 'pl' ? 'Stan' : 'Condition'}<select aria-label={language === 'pl' ? 'Stan kolekcji' : 'Collection condition'} value={conditionFilter} onChange={event => { setConditionFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Każdy stan' : 'Any condition'}</option><option value="new">{t.new}</option><option value="used">{t.used}</option><option value="damaged">{t.damaged}</option></select></label>
              <label>{language === 'pl' ? 'Kompletność' : 'Completeness'}<select aria-label={language === 'pl' ? 'Kompletność kolekcji' : 'Collection completeness'} value={completenessFilter} onChange={event => { setCompletenessFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Każda' : 'Any'}</option><option value="complete">{t.complete}</option><option value="incomplete">{t.incomplete}</option><option value="unknown">{t.unknown}</option></select></label>
              <button className="secondary" onClick={() => { setThemeFilter(''); setConditionFilter(''); setCompletenessFilter(''); setPage(1); }}>{language === 'pl' ? 'Wyczyść' : 'Clear'}</button>
            </div></details>
          </div>
          {loading ? <div className="loading" role="status">{t.loading}<div className="loading-line" /></div> : collection && !error && (collection.items.length > 0 ? <>
            <CardGrid cards={collection.items} size={cardSize} t={t} onAdd={figure => setDialog({ figure })} onDetails={setDetails} onFavorite={card => void toggleFavorite(card)} />
            {collection.total > collection.page_size && <div className="pagination"><span>{t.page} {page} / {Math.ceil(collection.total / collection.page_size)}</span><button className="secondary" disabled={page === 1} onClick={() => setPage(p => p - 1)}><ChevronLeft size={16} />{t.previous}</button><button className="secondary" disabled={page * collection.page_size >= collection.total} onClick={() => setPage(p => p + 1)}>{t.next}<ChevronRight size={16} /></button></div>}
          </> : <div className="empty-state"><div className="empty-art"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><FigureMark /><span className="tiny-plus">+</span></div>
            <span className="eyebrow">FIGDEX</span><h2>{noCollectionMatches ? t.noResults : t.emptyTitle}</h2><p>{noCollectionMatches ? t.noResultsText : t.emptyText}</p>
            {!noCollectionMatches && <button className="secondary" onClick={() => setDialog({ figure: null })}><Plus size={17} />{t.add}</button>}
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
