import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { ArrowLeft, ChevronRight, FolderPlus, MoreHorizontal } from 'lucide-react';
import { api } from './api';
import { messages } from './i18n';
import { CharacterShelf } from './CharacterShelf';

type Figure = { provider: string; external_id: string; name: string; image_url: string | null };
type Page = { items: Figure[]; total: number; next_page: number | null };
type Folder = {
  kind?: string;
  id: number; name: string; parent_id: number | null; total: number;
  owned_original: number; owned_replica: number; year_from: number | null;
  year_to: number | null; children: number; direct_figures: number;
  cover_ids: string[]; cover_url: string | null; hidden: boolean;
  cover_mode?: 'custom' | 'default' | 'auto';
  grouping?: 'folders' | 'years' | 'figures'; completion_goal?: boolean;
  artwork?: Artwork | null;
};
type Artwork = { image_url: string; display_url?: string; source_url: string; kind: 'banner' | 'key_art' | 'poster' | 'logo'; attribution: string; accent: string; fallback_logo?: Artwork };
type Group = { name: string; total: number; owned_original: number; owned_replica: number; cover_ids: string[]; year?: number; character?: string };
type Tree = { folder: Folder | null; breadcrumbs: { id: number; name: string }[]; children: Folder[]; years: Group[]; characters: Group[]; total: number; owned_child_count: number; hidden_child_count: number; grouping: 'folders' | 'years' | 'figures' };
type Mode = 'auto' | 'folders' | 'figures' | 'years' | 'characters';
type Filter = 'all' | 'owned' | 'missing' | 'wishlist' | 'original' | 'replica';
type Route = { folder: number | null; mode: Mode; year: number | null; character: string | null; filter: Filter; sort: 'name' | 'year'; ownedFirst: boolean; query: string; allThemes: boolean; showHidden: boolean; size: 'small' | 'standard' | 'large' };

function fromUrl(): Route {
  const query = new URLSearchParams(location.search);
  const folder = Number(query.get('folder'));
  const year = Number(query.get('year'));
  const mode = query.get('mode');
  const filter = query.get('filter');
  const sort = query.get('sort');
  const size = query.get('size');
  return {
    folder: query.has('folder') && Number.isInteger(folder) && folder !== 0 ? folder : null,
    mode: mode === 'figures' || mode === 'years' || mode === 'characters' || mode === 'folders' ? mode : 'auto',
    year: query.has('year') && Number.isInteger(year) && year > 0 ? year : null,
    character: query.get('character'),
    filter: filter === 'owned' || filter === 'missing' || filter === 'wishlist' || filter === 'original' || filter === 'replica' ? filter : 'all',
    sort: sort === 'year' ? 'year' : 'name', ownedFirst: query.get('owned_first') === '1',
    query: query.get('q') ?? '', allThemes: query.get('all') === '1', showHidden: query.get('hidden') === '1',
    size: size === 'small' || size === 'large' ? size : 'standard',
  };
}

function routeUrl(route: Route, page: number): string {
  const query = new URLSearchParams();
  query.set('catalog', '1');
  if (route.folder !== null) query.set('folder', String(route.folder));
  if (route.mode !== 'auto') query.set('mode', route.mode);
  if (route.year !== null) query.set('year', String(route.year));
  if (route.character) query.set('character', route.character);
  if (route.filter !== 'all') query.set('filter', route.filter);
  if (route.sort !== 'name') query.set('sort', route.sort);
  if (route.ownedFirst) query.set('owned_first', '1');
  if (route.query) query.set('q', route.query);
  if (route.allThemes) query.set('all', '1');
  if (route.showHidden) query.set('hidden', '1');
  if (route.size !== 'standard') query.set('size', route.size);
  if (page > 1) query.set('page', String(page));
  return `${location.pathname}?${query}${location.hash}`;
}

function CoverArt({ ids, custom, artwork, mode, seed, folderId, name }: { ids: string[]; custom?: string | null; artwork?: Artwork | null; mode?: Folder['cover_mode']; seed: number | string; folderId?: number; name: string }) {
  const [customFailed, setCustomFailed] = useState(false);
  const [artworkLoaded, setArtworkLoaded] = useState(false);
  const [fallbackIds, setFallbackIds] = useState<string[] | null>(null);
  const [failedIds, setFailedIds] = useState<string[]>([]);
  const [useLogo, setUseLogo] = useState(false);
  useEffect(() => { setCustomFailed(false); setArtworkLoaded(false); setFallbackIds(null); setFailedIds([]); setUseLogo(false); }, [custom, artwork?.display_url, mode, seed]);
  const displayedArt = useLogo ? artwork?.fallback_logo : artwork;
  const tone = Math.abs(Array.from(String(seed)).reduce((sum, char) => sum * 31 + char.charCodeAt(0), 0)) % 5;
  const activeCustom = !!custom && (!mode || mode === 'custom') && !customFailed;
  const activeArtwork = !!artwork && mode !== 'auto' && !activeCustom && fallbackIds === null;
  const showComposition = !activeCustom && (!activeArtwork || fallbackIds !== null);
  const compositionIds = (fallbackIds ?? ids).filter(id => !failedIds.includes(id));
  const visibleIds = compositionIds.slice(0, 3);
  const loadFallback = () => {
    if (!useLogo && artwork?.fallback_logo) { setUseLogo(true); setArtworkLoaded(false); return; }
    setFallbackIds(ids);
    if (folderId !== undefined && ids.length === 0) {
      void api<{ cover_ids: string[] }>(`catalog/folders/${folderId}/cover/fallback`)
        .then(value => setFallbackIds(value.cover_ids)).catch(() => undefined);
    }
  };
  return <div className={`folder-cover tone-${tone}${artworkLoaded && activeArtwork ? ` artwork-loaded${displayedArt?.kind === 'logo' ? ' with-logo' : ''}` : ''}`} style={{ '--art-accent': displayedArt?.accent ?? 'transparent' } as CSSProperties} aria-hidden="true">
    {showComposition && (visibleIds.length ? <div className={`folder-cover-figures count-${visibleIds.length}`}>{visibleIds.map(id => <img key={id} src={`/api/v1/catalog/index/images/${id}`} alt="" loading="lazy" decoding="async" onError={() => setFailedIds(value => [...value, id])} />)}</div> : <div className="folder-cover-placeholder"><strong className="folder-cover-text">{name}</strong></div>)}
    {activeArtwork && <div className={`folder-artwork-layer ${displayedArt?.kind}`}><img src={useLogo && artwork?.display_url ? `${artwork.display_url}?variant=logo` : displayedArt?.display_url ?? displayedArt?.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onLoad={() => setArtworkLoaded(true)} onError={loadFallback} /><small>{displayedArt?.attribution}</small></div>}
    {activeCustom && <img className="folder-custom-cover" src={custom ?? ''} alt="" loading="lazy" decoding="async" onError={() => { setCustomFailed(true); if (!artwork) loadFallback(); }} />}
  </div>;
}

function Progress({ total, original, replica }: { total: number; original: number; replica: number }) {
  const owned = original + replica;
  const progress = !total || !owned ? '0%' : owned * 100 / total < 1 ? '<1%' : `${Math.round(owned * 100 / total)}%`;
  return <><div className="folder-progress" aria-label={`${owned} / ${total}`}><i style={{ width: `${total ? original * 100 / total : 0}%` }} /><em style={{ width: `${total ? replica * 100 / total : 0}%` }} /></div><small>{owned} / {total} · {progress}</small></>;
}

function bestMode(tree: Tree, folder: number | null): Mode {
  if (folder === null) return 'folders';
  return tree.grouping === 'years' && tree.years.length > 1 ? 'years' :
    tree.grouping === 'folders' && tree.children.length > 0 ? 'folders' : 'figures';
}

export function CatalogExplorer({ t, revision, page, setPage, onResults, onBusy, onError, onBrowseActive, onChanged }: {
  t: typeof messages.pl; revision: number; page: number; setPage: (page: number) => void;
  onResults: (page: Page) => void; onBusy: (busy: boolean) => void;
  onError: (message: string) => void; onBrowseActive: (active: boolean) => void;
  onChanged: () => void;
}) {
  const [route, setRoute] = useState<Route>(fromUrl);
  const [tree, setTree] = useState<Tree | null>(null);
  const [queryInput, setQueryInput] = useState(route.query);
  const [themeQuery, setThemeQuery] = useState('');
  const [editor, setEditor] = useState<Folder | 'create' | null>(null);
  const [options, setOptions] = useState<{ id: number; label: string }[]>([]);
  const [menu, setMenu] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState('');
  const scrollRestore = useRef<number | null>(null);

  function navigate(next: Route, nextPage = 1, replace = false) {
    history.replaceState({ ...(history.state ?? {}), scrollY: window.scrollY }, '', location.href);
    const url = routeUrl(next, nextPage);
    if (replace) history.replaceState({ scrollY: window.scrollY }, '', url);
    else history.pushState({ scrollY: 0 }, '', url);
    setRoute(next); setPage(nextPage);
    window.dispatchEvent(new Event('figdex:navigate'));
    if (!replace) window.scrollTo(0, 0);
  }

  useEffect(() => {
    const onPop = (event: PopStateEvent) => {
      setRoute(fromUrl());
      const restoredPage = Number(new URLSearchParams(location.search).get('page'));
      setPage(Number.isInteger(restoredPage) && restoredPage > 0 ? restoredPage : 1);
      scrollRestore.current = typeof event.state?.scrollY === 'number' ? event.state.scrollY : 0;
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [setPage]);

  useEffect(() => { setQueryInput(route.query); }, [route.query]);
  useEffect(() => {
    if (page > 1) history.replaceState(history.state, '', routeUrl(route, page));
  }, [page, route]);
  useEffect(() => {
    if (queryInput === route.query) return;
    const timer = window.setTimeout(() => navigate({ ...route, query: queryInput }, 1, true), 300);
    return () => window.clearTimeout(timer);
  }, [queryInput, route]);

  useEffect(() => {
    const abort = new AbortController();
    api<Tree>(`catalog/tree?${new URLSearchParams({ ...(route.folder !== null ? { folder_id: String(route.folder) } : {}), all_themes: String(route.allThemes), show_hidden: String(route.showHidden) })}`, { signal: abort.signal })
      .then(value => {
        if (abort.signal.aborted) return;
        setTree(value);
        window.dispatchEvent(new CustomEvent('figdex:catalog-path', { detail: value.breadcrumbs.map(item => item.id) }));
        if (scrollRestore.current !== null) {
          const target = scrollRestore.current;
          scrollRestore.current = null;
          window.setTimeout(() => window.scrollTo(0, target), 140);
        }
      })
      .catch(() => { if (!abort.signal.aborted) onError(t.catalogError); });
    return () => abort.abort();
  }, [route.folder, route.allThemes, route.showHidden, revision]);

  useEffect(() => {
    const active = (route.mode === 'auto' ? (tree ? bestMode(tree, route.folder) : 'folders') : route.mode) === 'figures';
    onBrowseActive(active);
    if (!active) return;
    const abort = new AbortController();
    const query = new URLSearchParams({ page: String(page), filter_by: route.filter, sort: route.sort, owned_first: String(route.ownedFirst), q: route.query });
    if (route.folder !== null) query.set('folder_id', String(route.folder));
    if (route.year !== null) query.set('year', String(route.year));
    if (route.character) query.set('character', route.character);
    onBusy(true); onError('');
    api<Page>(`catalog/browse?${query}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) onResults(value); })
      .catch(() => { if (!abort.signal.aborted) onError(t.catalogError); })
      .finally(() => { if (!abort.signal.aborted) onBusy(false); });
    return () => abort.abort();
  }, [route, tree, page, revision]);

  useEffect(() => {
    if (!editor) return;
    api<{ items: { id: number; label: string }[] }>('catalog/folders/options')
      .then(value => setOptions(value.items)).catch(() => setOptions([]));
  }, [editor]);

  const mode: Mode = route.mode === 'auto' && tree ? bestMode(tree, route.folder) : route.mode;
  const rawGroups: (Folder | Group)[] = mode === 'folders' ? tree?.children ?? [] : mode === 'years' ? tree?.years ?? [] : tree?.characters ?? [];
  const groups = route.folder === null && !route.allThemes ? [...rawGroups].sort((a, b) => Number("completion_goal" in a && a.completion_goal === false) - Number("completion_goal" in b && b.completion_goal === false) || b.owned_original + b.owned_replica - a.owned_original - a.owned_replica || a.name.localeCompare(b.name)) : rawGroups;
  const visibleGroups = groups.filter(item => item.name.toLocaleLowerCase().includes(themeQuery.toLocaleLowerCase()));
  const openFolder = (id: number) => navigate({ ...route, folder: id, mode: 'auto', year: null, character: null, filter: 'all', query: '' });
  const selectGroup = (item: Folder | Group) => {
    if ('id' in item) openFolder(item.id);
    else navigate({ ...route, mode: 'figures', year: item.year ?? null, character: item.character ?? null, filter: 'all', query: '' });
  };

  async function saveFolder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editor || saving) return;
    const values = new FormData(event.currentTarget);
    const name = String(values.get('name') ?? '').trim();
    const parentValue = String(values.get('parent') ?? '');
    const parent_id = parentValue ? Number(parentValue) : null;
    setSaving(true); setEditError('');
    try {
      if (editor === 'create') {
        await api('catalog/folders', { method: 'POST', body: JSON.stringify({ name, parent_id }) });
      } else {
        await api(`catalog/folders/${editor.id}`, { method: 'PATCH', body: JSON.stringify({ name, parent_id }) });
      }
      setEditor(null); onChanged();
    } catch { setEditError(t.saveError); } finally { setSaving(false); }
  }

  async function changeCover(folder: Folder, file: File | undefined) {
    if (!file) return;
    setSaving(true); setEditError('');
    try {
      await api(`catalog/folders/${folder.id}/cover`, {
        method: 'PUT', headers: { 'Content-Type': file.type }, body: file,
      });
      setEditor(null); onChanged();
    } catch { setEditError(t.saveError); } finally { setSaving(false); }
  }

  async function folderAction(folder: Folder, action: 'regenerate' | 'hide' | 'show' | 'reset' | 'remove_cover' | 'artwork' | 'auto' | 'custom') {
    setSaving(true); setEditError('');
    try {
      if (action === 'regenerate') await api(`catalog/folders/${folder.id}/cover/regenerate`, { method: 'POST' });
      if (action === 'hide') await api(`catalog/folders/${folder.id}`, { method: 'PATCH', body: JSON.stringify({ hidden: true }) });
      if (action === 'show') await api(`catalog/folders/${folder.id}`, { method: 'PATCH', body: JSON.stringify({ hidden: false }) });
      if (action === 'reset') await api(`catalog/folders/${folder.id}/overrides`, { method: 'DELETE' });
      if (action === 'remove_cover') await api(`catalog/folders/${folder.id}/cover`, { method: 'DELETE' });
      if (action === 'artwork' || action === 'auto' || action === 'custom') await api(`catalog/folders/${folder.id}/cover/mode`, { method: 'PUT', body: JSON.stringify({ mode: action === 'artwork' ? 'default' : action }) });
      setEditor(null); onChanged();
    } catch { setEditError(t.saveError); } finally { setSaving(false); }
  }

  return <div className="catalog-explorer" data-size={route.size}>
    <div className="catalog-breadcrumbs" aria-label={t === messages.pl ? 'Ścieżka katalogu' : 'Catalog path'}>
      {route.folder !== null && <button onClick={() => navigate({ ...route, folder: null, mode: 'auto', year: null, character: null, filter: 'all', query: '' })}>{t.catalog}</button>}
      {tree?.breadcrumbs.map((item, index) => <span key={item.id}><ChevronRight size={14} /><button aria-current={index === tree.breadcrumbs.length - 1 && route.year === null && !route.character ? 'location' : undefined} onClick={() => navigate({ ...route, folder: item.id, mode: 'auto', year: null, character: null, filter: 'all', query: '' })}>{item.name}</button></span>)}
      {route.year !== null && <span><ChevronRight size={14} /><strong>{route.year}</strong></span>}
      {route.character && <span><ChevronRight size={14} /><strong>{route.character}</strong></span>}
    </div>
    <div className="catalog-explorer-heading">
      <div>{tree?.breadcrumbs.length ? <button className="catalog-back" onClick={() => navigate({ ...route, folder: tree.breadcrumbs.at(-2)?.id ?? null, mode: 'auto', year: null, character: null, filter: 'all', query: '' })}><ArrowLeft size={16} />{t === messages.pl ? 'Wstecz' : 'Back'}</button> : null}<h2>{route.year ?? route.character ?? tree?.folder?.name ?? t.catalog}</h2>{tree?.folder && tree.folder.completion_goal !== false && <span>{tree.folder.owned_original + tree.folder.owned_replica} / {tree.folder.total} · {tree.folder.total ? Math.round((tree.folder.owned_original + tree.folder.owned_replica) * 100 / tree.folder.total) : 0}%</span>}</div>
      {route.folder !== null && tree?.folder && tree.folder.completion_goal !== false && <button className="catalog-more" onClick={() => setEditor(tree.folder)} aria-label={t === messages.pl ? 'Edytuj folder' : 'Edit folder'}><MoreHorizontal size={19} /></button>}
    </div>
    <div className={`catalog-explorer-tabs${route.folder === null && mode === 'folders' ? ' discovery-tabs' : ''}`}>
      {tree && tree.total > 0 && <button className={mode === 'figures' ? 'active' : ''} onClick={() => navigate({ ...route, mode: 'figures', year: null, character: null })}>{t === messages.pl ? 'Wszystkie figurki' : 'All figures'}</button>}
      {tree && tree.grouping === 'folders' && tree.children.length > 0 && <button className={mode === 'folders' ? 'active' : ''} onClick={() => navigate({ ...route, mode: 'folders', year: null, character: null })}>{t === messages.pl ? 'Serie / podserie' : 'Series / subthemes'}</button>}
      {tree && tree.grouping === 'years' && tree.years.length > 1 && <button className={mode === 'years' ? 'active' : ''} onClick={() => navigate({ ...route, mode: 'years', year: null, character: null })}>{t === messages.pl ? 'Lata' : 'Years'}</button>}
      {route.folder !== null && tree && tree.characters.length > 0 && <button className={mode === 'characters' ? 'active' : ''} onClick={() => navigate({ ...route, mode: 'characters', year: null, character: null })}>{t === messages.pl ? 'Postacie' : 'Characters'}</button>}    </div>
    {mode === 'figures' && <div className="catalog-browse-controls"><input type="search" value={queryInput} onChange={event => setQueryInput(event.target.value)} aria-label={t === messages.pl ? 'Szukaj w folderze' : 'Search in folder'} placeholder={t === messages.pl ? 'Szukaj w tym folderze…' : 'Search in this folder…'} /><select value={route.filter} onChange={event => navigate({ ...route, filter: event.target.value as Filter })} aria-label={t === messages.pl ? 'Filtr figurek' : 'Figure filter'}><option value="all">{t === messages.pl ? 'Wszystkie' : 'All'}</option><option value="owned">{t === messages.pl ? 'Posiadane' : 'Owned'}</option><option value="missing">{t === messages.pl ? 'Brakujące' : 'Missing'}</option><option value="wishlist">Wishlist</option><option value="original">{t === messages.pl ? 'Oryginały' : 'Originals'}</option><option value="replica">{t === messages.pl ? 'Repliki' : 'Replicas'}</option></select><select value={route.sort} onChange={event => navigate({ ...route, sort: event.target.value as 'name' | 'year' })} aria-label={t === messages.pl ? 'Sortowanie' : 'Sort'}><option value="name">{t === messages.pl ? 'Nazwa' : 'Name'}</option><option value="year">{t === messages.pl ? 'Rok' : 'Year'}</option></select><label className="catalog-owned-first"><input type="checkbox" checked={route.ownedFirst} onChange={event => navigate({ ...route, ownedFirst: event.target.checked })} />{t === messages.pl ? 'Posiadane najpierw' : 'Owned first'}</label><select value={route.size} onChange={event => navigate({ ...route, size: event.target.value as Route['size'] }, page, true)} aria-label={t === messages.pl ? 'Rozmiar kafelków' : 'Card size'}><option value="small">{t === messages.pl ? 'Małe' : 'Small'}</option><option value="standard">Standard</option><option value="large">{t === messages.pl ? 'Duże' : 'Large'}</option></select></div>}
    {route.folder === null && mode === 'folders' && tree && <div className="catalog-theme-scope" role="group" aria-label={t === messages.pl ? 'Zakres motywów' : 'Theme scope'}><button className={!route.allThemes ? 'active' : ''} aria-pressed={!route.allThemes} onClick={() => navigate({ ...route, allThemes: false }, 1, true)}>{t === messages.pl ? 'Moje motywy' : 'My themes'}</button><button className={route.allThemes ? 'active' : ''} aria-pressed={route.allThemes} onClick={() => navigate({ ...route, allThemes: true }, 1, true)}>{t === messages.pl ? 'Wszystkie motywy' : 'All themes'}</button></div>}
    {mode === 'figures' && <div className="ownership-filters" aria-label={t === messages.pl ? 'Posiadanie' : 'Ownership'}>{(['all', 'owned', 'missing'] as const).map((filter, index) => <button key={filter} className={route.filter === filter ? 'active' : ''} aria-pressed={route.filter === filter} onClick={() => navigate({ ...route, filter })}>{(t === messages.pl ? ['Wszystkie', 'Posiadane', 'Brakujące'] : ['All', 'Owned', 'Missing'])[index]}</button>)}</div>}
    {mode !== 'figures' && <label className="theme-search"><input type="search" value={themeQuery} onChange={event => setThemeQuery(event.target.value)} placeholder={mode === 'characters' ? (t === messages.pl ? 'Filtruj postacie…' : 'Filter characters…') : (t === messages.pl ? 'Filtruj motywy lub serie…' : 'Filter themes or series…')} aria-label={mode === 'characters' ? (t === messages.pl ? 'Filtruj postacie' : 'Filter characters') : (t === messages.pl ? 'Filtruj motywy i serie' : 'Filter themes and series')} /></label>}
    {mode === 'folders' && tree && tree.hidden_child_count > 0 && <label className="catalog-hidden-toggle"><input type="checkbox" checked={route.showHidden} onChange={event => navigate({ ...route, showHidden: event.target.checked }, 1, true)} />{t === messages.pl ? 'Pokaż ukryte foldery' : 'Show hidden folders'}</label>}
    {mode !== 'figures' && <><div className={`catalog-folder-grid size-${route.size}${route.folder === null ? ' discovery-grid' : ''}`}>{visibleGroups.map(item => <article className="catalog-folder-card" key={'id' in item ? item.id : item.year ?? item.character}><button className="catalog-folder-open" onClick={() => selectGroup(item)}><CoverArt name={item.name} ids={'character' in item ? item.cover_ids.slice(0, 1) : item.cover_ids} custom={'cover_url' in item ? item.cover_url : null} artwork={'id' in item ? item.artwork : null} mode={'id' in item ? item.cover_mode : undefined} seed={'id' in item ? item.id : item.year ?? item.character ?? item.name} folderId={'id' in item ? item.id : undefined} /><span className="catalog-folder-body"><strong>{item.name}</strong>{'year_from' in item && item.kind !== 'series' && item.year_from !== null && <span>{item.year_from === item.year_to ? item.year_from : `${item.year_from}–${item.year_to}`}</span>}{"completion_goal" in item && item.completion_goal === false ? <small>{item.total} figurek</small> : <Progress total={item.total} original={item.owned_original} replica={item.owned_replica} />}</span></button>{'id' in item && item.completion_goal !== false && <><button className="catalog-folder-menu" aria-label={`${t === messages.pl ? 'Opcje folderu' : 'Folder options'}: ${item.name}`} onClick={() => setMenu(menu === item.id ? null : item.id)}><MoreHorizontal size={18} /></button>{menu === item.id && <div className="catalog-folder-popover"><button onClick={() => { setEditor(item); setMenu(null); }}>{t === messages.pl ? 'Edytuj folder' : 'Edit folder'}</button><button onClick={() => { void folderAction(item, 'regenerate'); setMenu(null); }}>{t === messages.pl ? 'Odśwież okładkę' : 'Regenerate cover'}</button></div>}</>}</article>)}</div>{mode === 'folders' && <button className="catalog-create-folder secondary" onClick={() => setEditor('create')}><FolderPlus size={16} />{t === messages.pl ? 'Nowy folder klasyfikacyjny' : 'New classification folder'}</button>}{visibleGroups.length === 0 && <p className="hint">{t.noResults}</p>}</>}
    {route.folder !== null && mode !== 'figures' && mode !== 'characters' && tree && tree.characters.length > 0 && <CharacterShelf characters={tree.characters.filter(item => item.character) as (Group & { character: string })[]} pl={t === messages.pl} onOpen={character => navigate({ ...route, mode: 'figures', year: null, character })} />}
    {mode !== 'figures' && <p className="catalog-artwork-credit">© The LEGO Group / respective licensors. {t === messages.pl ? 'FigDex nie jest sponsorowany ani wspierany przez Grupę LEGO.' : 'FigDex is not sponsored or endorsed by the LEGO Group.'} <a href="https://www.lego.com/en-us/legal/notices-and-policies/fair-play" target="_blank" rel="noreferrer">LEGO Fair Play</a></p>}
    {editor && <div className="catalog-editor-backdrop" role="presentation" onClick={() => setEditor(null)}><div className="catalog-editor" role="dialog" aria-modal="true" aria-label={editor === 'create' ? (t === messages.pl ? 'Nowy folder' : 'New folder') : (t === messages.pl ? 'Edytuj folder' : 'Edit folder')} onClick={event => event.stopPropagation()}><h2>{editor === 'create' ? (t === messages.pl ? 'Nowy folder' : 'New folder') : editor.name}</h2><form onSubmit={event => void saveFolder(event)}><label>{t === messages.pl ? 'Nazwa' : 'Name'}<input name="name" maxLength={120} required defaultValue={editor === 'create' ? '' : editor.name} /></label><label>{t === messages.pl ? 'Folder nadrzędny' : 'Parent folder'}<select name="parent" defaultValue={editor === 'create' ? route.folder ?? '' : editor.parent_id ?? ''}><option value="">{t.catalog}</option>{options.filter(item => editor === 'create' || item.id !== editor.id).map(item => <option value={item.id} key={item.id}>{item.label}</option>)}</select></label>{editError && <p className="error" role="alert">{editError}</p>}<div className="dialog-actions"><button type="button" className="secondary" onClick={() => setEditor(null)}>{t.cancel}</button><button className="primary" disabled={saving}>{t.save}</button></div></form>{editor !== 'create' && <div className="catalog-editor-actions"><label className="secondary">{t === messages.pl ? 'Własna okładka' : 'Custom cover'}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => void changeCover(editor, event.target.files?.[0])} /></label>{editor.artwork && <><button className="secondary" onClick={() => void folderAction(editor, 'artwork')}>{t === messages.pl ? 'Użyj grafiki motywu' : 'Use theme artwork'}</button><a className="catalog-art-source" href={editor.artwork.source_url} target="_blank" rel="noreferrer">{t === messages.pl ? 'Źródło grafiki' : 'Artwork source'}</a></>}<button className="secondary" onClick={() => void folderAction(editor, 'auto')}>{t === messages.pl ? 'Użyj kompozycji figurek' : 'Use figure composition'}</button>{editor.cover_url && <button className="secondary" onClick={() => void folderAction(editor, 'custom')}>{t === messages.pl ? 'Przywróć własną okładkę' : 'Restore custom cover'}</button>}{editor.cover_url && <button className="secondary" onClick={() => void folderAction(editor, 'remove_cover')}>{t === messages.pl ? 'Usuń własną okładkę' : 'Remove custom cover'}</button>}<button className="secondary" onClick={() => void folderAction(editor, 'regenerate')}>{t === messages.pl ? 'Odśwież kompozycję' : 'Regenerate composition'}</button><button className="secondary" onClick={() => void folderAction(editor, editor.hidden ? 'show' : 'hide')}>{editor.hidden ? (t === messages.pl ? 'Pokaż folder' : 'Show folder') : (t === messages.pl ? 'Ukryj folder' : 'Hide folder')}</button>{editor.id > 0 && <button className="secondary" onClick={() => void folderAction(editor, 'reset')}>{t === messages.pl ? 'Przywróć dane źródłowe' : 'Restore source data'}</button>}</div>}</div></div>}
  </div>;
}
