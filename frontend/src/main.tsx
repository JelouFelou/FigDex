import { StrictMode, useEffect, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ArrowRight, Box, Boxes, Check, ChevronLeft, ChevronRight,
  Database, Plus, Search, Settings, X, Heart, BookOpen, Bookmark,
} from 'lucide-react';
import { api, ApiError, type Card, type Statistics, type VariantCard, type VariantPage } from './api';
import { messages, type Language } from './i18n';
import './styles.css';
import './library.css';
import { DetailsDialog } from './DetailsDialog';
import { CatalogView, type CatalogRequest } from './CatalogView';
import { SetsView } from './SetsView';
import { SearchPreview } from './SearchPreview';
import { LibraryNavigation } from './LibraryNavigation';
import { CollectionQuickAdd } from './CollectionQuickAdd';

type View = 'collection' | 'catalog' | 'sets' | 'settings';
type Words = typeof messages.pl;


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
          origin: data.origin, condition: data.damaged ? 'damaged' : 'used', quantity: Number(data.quantity),
          completeness: null, notes: data.notes || null,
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
        <div className="form-row"><label>{t.origin}<select name="origin" defaultValue={figure?.origin ?? 'third_party'}>
          <option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option>
        </select></label><label>{t.quantity}<input name="quantity" type="number" min="1" max="10000" step="1" defaultValue="1" required /></label></div>
        <label className="checkbox-row"><input name="damaged" type="checkbox" />{t.damaged}</label>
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

function CardGrid({ cards, size, t, onDetails, onFavorite, onChanged }: { cards: VariantCard[]; size: CardSize; t: Words; onDetails: (card: VariantCard) => void; onFavorite: (card: VariantCard) => void; onChanged: () => void }) {
  return <div className={`card-scroller figure-grid size-${size}`} style={{ '--card-width': `${cardSizes[size].width}px` } as CSSProperties}>
    {cards.map(card => <article className={`figure-card ${card.damaged === card.quantity ? 'all-damaged' : 'owned'}`} key={card.figure_id}>
      <button className="figure-open figure-card-open" onClick={() => onDetails(card)} aria-label={`${t.details}: ${card.name}`}>
        <div className={`figure-image ${card.origin}`}><span className="quantity"><Check size={14} /> ×{card.quantity}</span>{card.damaged > 0 && <span className="collection-damage" title={`${t.damaged}: ${card.damaged}`} aria-label={`${t.damaged}: ${card.damaged}`}>⚠</span>}
          {card.image_url ? <img src={card.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute('hidden'); }} /> : null}
          <span hidden={!!card.image_url} className="image-fallback"><span className="image-label">{t.noImage}</span></span>
        </div>
        <div className="figure-details"><h3 title={card.name}>{card.name}</h3>{card.theme && <p>{card.theme}</p>}
          <div className="variant-origins">{card.lego > 0 && (card.replica > 0 || card.third_party > 0) && <span className="lego">{t.lego} ×{card.lego}</span>}{card.replica > 0 && <span className="replica">{t.replica} ×{card.replica}</span>}{card.third_party > 0 && <span className="third_party">{t.third_party} ×{card.third_party}</span>}</div>
          {card.damaged > 0 && <small>{t.damaged} ×{card.damaged}</small>}
        </div>
      </button>
      <button className={`favorite-button ${card.favorite ? 'selected' : ''}`} onClick={() => onFavorite(card)} aria-label={`${t.favorites}: ${card.name}`} aria-pressed={card.favorite}><Heart size={17} fill={card.favorite ? 'currentColor' : 'none'} /></button>
      <CollectionQuickAdd card={card} t={t} onChanged={onChanged} />
    </article>)}
  </div>;
}

function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('figdex-sidebar-collapsed') === '1');
  const [sidebarAddOpen, setSidebarAddOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [view, setView] = useState<View>(() => new URLSearchParams(location.search).has('catalog') ? 'catalog' : 'collection');
  const [language, setLanguage] = useState<Language>('pl');
  const [stats, setStats] = useState<Statistics | null>(null);
  const [collection, setCollection] = useState<VariantPage | null>(null);
  const [query, setQuery] = useState('');
  const [originFilter, setOriginFilter] = useState('');
  const [themeFilter, setThemeFilter] = useState('');
  const [themes, setThemes] = useState<string[]>([]);
  const [favoriteFilter, setFavoriteFilter] = useState(false);
  const [sort, setSort] = useState<'name' | 'quantity'>('name');
  const [cardSize, setCardSize] = useState<CardSize>(() => {
    const saved = localStorage.getItem('figdex-card-size');
    return saved === 'small' || saved === 'large' ? saved : 'standard';
  });
  const [headerQuery, setHeaderQuery] = useState('');
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const searchInput = useRef<HTMLInputElement>(null);
  const [catalogRequest, setCatalogRequest] = useState<CatalogRequest>(() => {
    const url = new URLSearchParams(location.search);
    return url.get('catalog') === 'search' && url.get('q') ? { query: url.get('q')!, serial: 1 } : null;
  });
  const [catalogWishlist, setCatalogWishlist] = useState(() => new URLSearchParams(location.search).get('catalog') === 'wishlist');
  const [catalogSerial, setCatalogSerial] = useState(0);
  const lastReconcileToken = useRef<string | null>(null);
  const reconcileInitialized = useRef(false);
  const [autoImportNotice, setAutoImportNotice] = useState('');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState(false);
  const [dialog, setDialog] = useState<{ figure: Card | null } | null>(null);
  const [details, setDetails] = useState<VariantCard | null>(null);
  const [undoId, setUndoId] = useState<string | null>(null);
  const [integrations, setIntegrations] = useState<{ rebrickable: { configured: boolean } } | null>(null);
  const [catalogSync, setCatalogSync] = useState<{ ready: boolean; figures: number; syncing: boolean; last_synced: string | null; error: string | null } | null>(null);
  const [catalogSyncQueued, setCatalogSyncQueued] = useState(false);
  const [languageSaving, setLanguageSaving] = useState(false);
  const [settingsReady, setSettingsReady] = useState(false);
  const [settingsError, setSettingsError] = useState(false);
  const t = messages[language];
  const noCollectionMatches = !!(
    query || originFilter || themeFilter
    || favoriteFilter || (stats?.copies ?? 0) > 0
  );

  useEffect(() => {
    const abort = new AbortController();
    setLoading(true); setError(false);
    // Debounce local search and abort stale responses as the user types.
    const timer = setTimeout(() => {
      Promise.all([
        api<Statistics>('statistics', { signal: abort.signal }),
        api<VariantPage>(`collection/variants?q=${encodeURIComponent(view === 'collection' ? query : '')}&page=${view === 'collection' ? page : 1}&page_size=48&sort=${sort}&favorites_only=${favoriteFilter}${originFilter ? `&origin=${originFilter}` : ''}${themeFilter ? `&theme=${encodeURIComponent(themeFilter)}` : ''}`, { signal: abort.signal }),
      ]).then(([nextStats, nextCollection]) => {
        if (!abort.signal.aborted) { setStats(nextStats); setCollection(nextCollection); }
      }).catch(() => { if (!abort.signal.aborted) setError(true); })
        .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    }, query ? 300 : 0);
    return () => { abort.abort(); clearTimeout(timer); };
  }, [query, originFilter, themeFilter, favoriteFilter, sort, page, revision, view]);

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
    const onPop = () => {
      const url = new URLSearchParams(location.search);
      if (!url.has('catalog')) { setView('collection'); return; }
      setView('catalog');
      setCatalogWishlist(url.get('catalog') === 'wishlist');
      setCatalogRequest(url.get('catalog') === 'search' && url.get('q')
        ? { query: url.get('q')!, serial: Date.now() } : null);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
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
    let active = true;
    const refresh = () => api<{ last: { undo_id: string; undone?: boolean; added_copies: number; linked_copies: number; settled_sets: number } | null }>('sets/figures/reconcile/status')
      .then(value => {
        if (!active) return;
        const token = value.last ? `${value.last.undo_id}:${!!value.last.undone}` : null;
        if (!reconcileInitialized.current) {
          reconcileInitialized.current = true;
          lastReconcileToken.current = token;
          return;
        }
        if (!value.last) return;
        if (lastReconcileToken.current === token) return;
        lastReconcileToken.current = token;
        setRevision(current => current + 1);
        setAutoImportNotice(value.last.undone
          ? (language === 'pl' ? 'Cofnięto automatyczny import figurek.' : 'Automatic figure import undone.')
          : (language === 'pl'
            ? `Rozliczono ${value.last.settled_sets} zestawów: dodano ${value.last.added_copies} figurek, powiązano ${value.last.linked_copies}.`
            : `Reconciled ${value.last.settled_sets} sets: added ${value.last.added_copies} figures, linked ${value.last.linked_copies}.`));
      }).catch(() => undefined);
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 6000);
    return () => { active = false; window.clearInterval(timer); };
  }, [language]);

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
    if (view !== 'settings') return;
    let active = true;
    const refresh = () => api<typeof catalogSync>('catalog/index/status')
      .then(value => { if (active) { setCatalogSync(value); if (value && !value.syncing) setCatalogSyncQueued(false); } })
      .catch(() => { if (active) setCatalogSync(null); });
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [view]);

  async function forceCatalogSync() {
    setCatalogSyncQueued(true);
    try { await api('catalog/index/sync', { method: 'POST' }); }
    catch { setCatalogSyncQueued(false); setSettingsError(true); }
  }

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

  async function toggleFavorite(card: VariantCard) {
    try {
      await api(`favorites/${card.figure_id}`, { method: card.favorite ? 'DELETE' : 'PUT' });
      setRevision(r => r + 1);
    } catch { setError(true); }
  }

  function submitGlobalSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const searched = headerQuery.trim();
    if (searched.length < 2) return;
    setCatalogRequest(previous => ({ query: searched, serial: (previous?.serial ?? 0) + 1 }));
    setCatalogWishlist(false);
    setView('catalog');
    history.pushState({ scrollY: 0 }, '', `?catalog=search&q=${encodeURIComponent(searched)}`); window.dispatchEvent(new Event('figdex:navigate'));
  }

  function openCatalog(wishlist = false) {
    history.pushState({ scrollY: 0 }, '', wishlist ? '?catalog=wishlist' : '?catalog=1');
    setCatalogWishlist(wishlist);
    setCatalogRequest(null);
    setCatalogSerial(value => value + 1);
    setView('catalog');
    window.dispatchEvent(new Event('figdex:navigate'));
  }

  function navigateLibrary(url: string) {
    history.pushState({ scrollY: 0 }, '', url);
    setCatalogWishlist(false); setCatalogRequest(null); setCatalogSerial(value => value + 1); setView('catalog');
    window.dispatchEvent(new Event('figdex:navigate'));
    window.scrollTo(0, 0);
    setMobileSidebarOpen(false);
  }

  const nav = [
    { key: 'collection' as const, icon: Boxes },
    { key: 'catalog' as const, icon: BookOpen },
  ];

  return <>
    <a className="skip-link" href="#content">{t.skip}</a>
    <aside className={`library-sidebar${sidebarCollapsed ? ' collapsed' : ''}${mobileSidebarOpen ? ' mobile-open' : ''}`} aria-label={t.workspace}>
      <a className="brand" aria-label="FigDex" href="#" onClick={event => { event.preventDefault(); openCatalog(); }}><span className="brand-wordmark">Fig<span>Dex</span></span><span className="brand-initial" aria-hidden="true">F</span></a>
      <nav className="primary-nav" aria-label={t.workspace}>{nav.map(({ key, icon: Icon }) => <button key={key} className={view === key && !(key === 'catalog' && catalogWishlist) ? 'nav-item active' : 'nav-item'} aria-current={view === key && !(key === 'catalog' && catalogWishlist) ? 'page' : undefined} title={t[key]} onClick={() => { if (key === 'catalog') openCatalog(); else { history.pushState({}, '', location.pathname); setView(key); window.dispatchEvent(new Event('figdex:navigate')); } }}><Icon size={20} /><span>{t[key]}</span>{key === 'collection' && stats && <small>{stats.copies}</small>}</button>)}<button className={`nav-item${catalogWishlist && view === 'catalog' ? ' active' : ''}`} onClick={() => openCatalog(true)} title={t.wishlist}><Bookmark size={20} /><span>{t.wishlist}</span></button></nav>
      <LibraryNavigation revision={revision} language={language} onNavigate={navigateLibrary} active={view === 'catalog' && !catalogWishlist} />
      <div className="library-sidebar-footer">{sidebarAddOpen && <div className="sidebar-add-menu" role="menu"><button role="menuitem" onClick={() => { setSidebarAddOpen(false); openCatalog(); searchInput.current?.focus(); }}><Search size={16} />{language === 'pl' ? 'Znajdź figurkę' : 'Find a figure'}</button><button role="menuitem" onClick={() => { setSidebarAddOpen(false); setDialog({ figure: null }); }}><Plus size={16} />{language === 'pl' ? 'Dodaj ręcznie' : 'Add manually'}</button><button role="menuitem" onClick={() => { setSidebarAddOpen(false); setView('sets'); }}><Box size={16} />{language === 'pl' ? 'Importuj zestawy LEGO' : 'Import LEGO sets'}</button></div>}<button className="nav-item" onClick={() => setSidebarAddOpen(value => !value)} title={t.add}><Plus size={20} /><span>{language === 'pl' ? 'Dodaj / Importuj' : 'Add / Import'}</span></button><button className={`nav-item${view === 'settings' ? ' active' : ''}`} onClick={() => setView('settings')} title={t.settings}><Settings size={20} /><span>{t.settings}</span></button><button className="sidebar-collapse" onClick={() => { if (window.innerWidth <= 760) { setMobileSidebarOpen(value => !value); return; } const next = !sidebarCollapsed; setSidebarCollapsed(next); localStorage.setItem('figdex-sidebar-collapsed', next ? '1' : '0'); }} aria-label={sidebarCollapsed ? 'Rozwiń panel' : 'Zwiń panel'}>{sidebarCollapsed ? '›' : '‹'}</button></div>
    </aside>
    <div className={`workspace library-workspace${sidebarCollapsed ? ' sidebar-is-collapsed' : ''}`}><header className="topbar">
      <form className="global-search" role="search" onSubmit={submitGlobalSearch}>
        <Search size={17} aria-hidden="true" /><input ref={searchInput} type="search" aria-label={t.search} placeholder={t.catalogQuery} value={headerQuery} onChange={event => setHeaderQuery(event.target.value)} maxLength={100} />
        <SearchPreview query={headerQuery} language={language} onOpen={query => { setHeaderQuery(query); setCatalogRequest({ query, serial: Date.now() }); setCatalogWishlist(false); setView('catalog'); history.pushState({}, '', `?catalog=search&q=${encodeURIComponent(query)}`); }} /><kbd>Ctrl K</kbd><button type="submit" aria-label={t.catalogSearch}>{t.catalogSearch}</button>
      </form>
      <div className="topbar-actions"><div className="add-menu-wrap"><button className="topbar-add" aria-expanded={addMenuOpen} aria-haspopup="menu" onClick={() => setAddMenuOpen(value => !value)}><Plus size={17} />{language === 'pl' ? 'Dodaj' : 'Add'}</button>
        {addMenuOpen && <div className="add-menu" role="menu"><button role="menuitem" onClick={() => { setAddMenuOpen(false); setCatalogWishlist(false); setView('catalog'); searchInput.current?.focus(); }}><Search size={16} />{language === 'pl' ? 'Znajdź figurkę' : 'Find a figure'}</button><button role="menuitem" onClick={() => { setAddMenuOpen(false); setDialog({ figure: null }); }}><Plus size={16} />{language === 'pl' ? 'Dodaj ręcznie' : 'Add manually'}</button><button role="menuitem" onClick={() => { setAddMenuOpen(false); setView('sets'); }}><Box size={16} />{language === 'pl' ? 'Importuj zestawy LEGO' : 'Import LEGO sets'}</button></div>}</div>
        <button className="settings-link" aria-label={t.settings} title={t.settings} aria-current={view === 'settings' ? 'page' : undefined} onClick={() => setView('settings')}><Settings size={19} /></button></div>
    </header>
      <main id="content">
        {view !== 'catalog' && <div className="page-heading"><div>
          <h1>{t[view]}</h1>{view === 'collection' && <p>{stats ? `${new Intl.NumberFormat(language).format(stats.copies)} ${language === 'pl' ? 'egzemplarzy' : 'copies'}` : '—'}</p>}</div>
        </div>}
        {(error || settingsError) && <div className="error error-banner" role="alert">{t.error}<button className="secondary" onClick={() => setRevision(r => r + 1)}>{t.retry}</button></div>}
        {autoImportNotice && <div className="auto-import-notice" role="status">{autoImportNotice}<button className="icon-button" onClick={() => setAutoImportNotice('')} aria-label={t.close}><X size={15} /></button></div>}
        {view === 'catalog' && <div className="catalog-mode"><button className={!catalogWishlist ? 'active' : ''} onClick={() => openCatalog()}>{t.catalog}</button><button className={catalogWishlist ? 'active' : ''} onClick={() => openCatalog(true)}><Bookmark size={16} />{t.wishlist}</button></div>}
        <div hidden={view !== 'catalog'}><CatalogView key={catalogRequest?.serial ?? catalogSerial} t={t} request={catalogRequest} wishlistOnly={catalogWishlist} revision={revision} onChanged={() => setRevision(r => r + 1)} /></div>
        {view === 'catalog' ? null : view === 'sets' ? <SetsView language={language} onChanged={() => setRevision(r => r + 1)} onOpenCatalog={number => { setCatalogRequest(previous => ({ query: number, serial: (previous?.serial ?? 0) + 1 })); setCatalogWishlist(false); setView('catalog'); }} /> : view === 'settings' ? <div className="settings-stack"><section className="settings-card"><div className="settings-icon"><Settings size={22} /></div><div><h2>{t.language}</h2><p>{t.languageDescription}</p></div><select aria-label={t.language} value={language} disabled={languageSaving || !settingsReady} onChange={event => void changeLanguage(event.target.value as Language)}><option value="pl">Polski</option><option value="en">English</option></select></section>
          <section className="settings-card"><div className="settings-icon"><Database size={22} /></div><div><h2>{t.integrations}</h2><div className="provider-status"><span>Rebrickable</span><small>{integrations ? integrations.rebrickable.configured ? t.keyConfigured : t.keyMissing : t.pending}</small></div><p>{t.rebrickableSetup}</p><div className="provider-status"><span>BrickLink</span><small>{t.pending}</small></div></div></section>
          <section className="settings-card catalog-sync-card"><div className="settings-icon"><Database size={22} /></div><div><h2>{language === 'pl' ? 'Pełny katalog' : 'Full catalog'}</h2><p>{catalogSync ? `${new Intl.NumberFormat(language).format(catalogSync.figures)} ${language === 'pl' ? 'figurek' : 'figures'} · ${catalogSync.syncing ? (language === 'pl' ? 'Synchronizacja trwa' : 'Sync in progress') : catalogSync.ready ? (language === 'pl' ? 'Gotowy' : 'Ready') : (language === 'pl' ? 'Oczekiwanie na dane' : 'Waiting for data')}` : t.loading}</p>{catalogSync?.last_synced && <small>{language === 'pl' ? 'Ostatnia aktualizacja' : 'Last update'}: {new Date(catalogSync.last_synced).toLocaleString(language)}</small>}{catalogSync?.error && <p className="error" role="alert">{catalogSync.error}</p>}</div><button className="secondary" disabled={catalogSyncQueued || catalogSync?.syncing} onClick={() => void forceCatalogSync()}>{language === 'pl' ? 'Synchronizuj teraz' : 'Sync now'}</button></section>
          <section className="settings-card"><div className="settings-icon"><Box size={22} /></div><div><h2>{t.sets}</h2></div><button className="secondary" onClick={() => setView('sets')}>{language === 'pl' ? 'Otwórz' : 'Open'}</button></section>
        </div> : <section className="collection-section">
          <div className="collection-toolbar"><h2>{language === 'pl' ? 'Twoje figurki' : 'Your figures'}<span>{collection?.total ?? '—'}</span></h2>
            <label className="search-box"><Search size={16} /><input type="search" aria-label={language === 'pl' ? 'Filtruj kolekcję' : 'Filter collection'} placeholder={language === 'pl' ? 'Filtruj kolekcję…' : 'Filter collection…'} value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} /></label>
            <div className="collection-controls"><select aria-label={language === 'pl' ? 'Pochodzenie' : 'Origin'} value={originFilter} onChange={event => { setOriginFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Wszystkie' : 'All origins'}</option><option value="lego">{t.lego}</option><option value="replica">{t.replica}</option><option value="third_party">{t.third_party}</option></select>
              <button className={`favorite-filter ${favoriteFilter ? 'active' : ''}`} aria-pressed={favoriteFilter} onClick={() => { setFavoriteFilter(value => !value); setPage(1); }} title={t.favorites}><Heart size={16} fill={favoriteFilter ? 'currentColor' : 'none'} /><span>{t.favorites}</span></button>
              <select aria-label={language === 'pl' ? 'Sortowanie' : 'Sort'} value={sort} onChange={event => { setSort(event.target.value as typeof sort); setPage(1); }}><option value="name">{language === 'pl' ? 'Nazwa' : 'Name'}</option><option value="quantity">{language === 'pl' ? 'Ilość' : 'Quantity'}</option></select>
              <select aria-label={language === 'pl' ? 'Rozmiar kafelków' : 'Card size'} value={cardSize} onChange={event => { const next = event.target.value as CardSize; setCardSize(next); localStorage.setItem('figdex-card-size', next); }}><option value="small">{language === 'pl' ? 'Małe' : 'Small'}</option><option value="standard">{language === 'pl' ? 'Standardowe' : 'Standard'}</option><option value="large">{language === 'pl' ? 'Duże' : 'Large'}</option></select></div>
            <details className="collection-advanced"><summary>{language === 'pl' ? 'Więcej filtrów' : 'More filters'}</summary><div>
              <label>{language === 'pl' ? 'Motyw' : 'Theme'}<select aria-label={language === 'pl' ? 'Motyw kolekcji' : 'Collection theme'} value={themeFilter} onChange={event => { setThemeFilter(event.target.value); setPage(1); }}><option value="">{language === 'pl' ? 'Wszystkie motywy' : 'All themes'}</option>{themes.map(theme => <option value={theme} key={theme}>{theme}</option>)}</select></label>
              <button className="secondary" onClick={() => { setThemeFilter(''); setPage(1); }}>{language === 'pl' ? 'Wyczyść' : 'Clear'}</button>
            </div></details>
          </div>
          {loading ? <div className="loading" role="status">{t.loading}<div className="loading-line" /></div> : collection && !error && (collection.items.length > 0 ? <>
            <CardGrid cards={collection.items} size={cardSize} t={t} onDetails={setDetails} onFavorite={card => void toggleFavorite(card)} onChanged={() => setRevision(r => r + 1)} />
            {collection.total > collection.page_size && <div className="pagination"><span>{t.page} {page} / {Math.ceil(collection.total / collection.page_size)}</span><button className="secondary" disabled={page === 1} onClick={() => setPage(p => p - 1)}><ChevronLeft size={16} />{t.previous}</button><button className="secondary" disabled={page * collection.page_size >= collection.total} onClick={() => setPage(p => p + 1)}>{t.next}<ChevronRight size={16} /></button></div>}
          </> : <div className="empty-state">
            <h2>{noCollectionMatches ? t.noResults : t.emptyTitle}</h2>{noCollectionMatches && <p>{t.noResultsText}</p>}
            {!noCollectionMatches && <button className="secondary" onClick={() => setDialog({ figure: null })}><Plus size={17} />{t.add}</button>}
          </div>)}
        </section>}
      </main>
    </div>
    {dialog && <AddDialog t={t} figure={dialog.figure} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); setNotice(true); setRevision(r => r + 1); }} />}
    {details && <DetailsDialog card={details} cards={collection?.items ?? []} onSelect={setDetails} t={t} onClose={() => setDetails(null)} onChanged={() => setRevision(r => r + 1)} onDeleted={id => { setUndoId(id); setRevision(r => r + 1); }} />}
    {undoId && <div className="toast" role="status">{t.deleted}<button className="secondary" onClick={() => { void api(`undo/${undoId}`, { method: 'POST' }).then(() => { setUndoId(null); setRevision(r => r + 1); }).catch(() => { setUndoId(null); setRevision(r => r + 1); }); }}>{t.undo}</button></div>}
    {notice && <div className="toast" role="status"><Check size={18} />{t.saved}</div>}
  </>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
