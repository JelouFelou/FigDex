import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Search } from 'lucide-react';
import { api } from './api';

type Folder = { id: number; name: string; total: number; owned_original: number; owned_replica: number; completion_goal?: boolean };
type Group = { name: string; year: number; total: number };
type Tree = { children: Folder[]; years: Group[]; characters: { name: string }[]; grouping: string; breadcrumbs?: { id: number }[] };

export function LibraryNavigation({ revision, language, onNavigate, active }: { revision: number; language: string; onNavigate: (url: string) => void; active: boolean }) {
  const [folders, setFolders] = useState<Folder[]>([]);
  const [expanded, setExpanded] = useState<number | null>(() => Number(localStorage.getItem('figdex-expanded-theme')) || null);
  const [branch, setBranch] = useState<Tree | null>(null);
  const [all, setAll] = useState(false);
  const [query, setQuery] = useState('');
  const [failed, setFailed] = useState(false);
  const [branchFailed, setBranchFailed] = useState(false);
  const [current, setCurrent] = useState(location.search);
  const [activePath, setActivePath] = useState<number[]>([]);
  const pl = language === 'pl';
  useEffect(() => {
    const updatePath = (event: Event) => setActivePath((event as CustomEvent<number[]>).detail);
    window.addEventListener('figdex:catalog-path', updatePath);
    return () => window.removeEventListener('figdex:catalog-path', updatePath);
  }, []);
  useEffect(() => {
    const update = () => setCurrent(location.search);
    window.addEventListener('popstate', update);
    window.addEventListener('figdex:navigate', update);
    return () => { window.removeEventListener('popstate', update); window.removeEventListener('figdex:navigate', update); };
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    api<Tree>('catalog/tree?all_themes=true', { signal: abort.signal }).then(value => { setFolders(value.children); setFailed(false); }).catch(() => { if (!abort.signal.aborted) setFailed(true); });
    return () => abort.abort();
  }, [revision]);
  useEffect(() => {
    setBranch(null); setBranchFailed(false);
    if (expanded === null) return;
    const abort = new AbortController();
    api<Tree>(`catalog/tree?folder_id=${expanded}`, { signal: abort.signal }).then(setBranch).catch(() => { if (!abort.signal.aborted) setBranchFailed(true); });
    return () => abort.abort();
  }, [expanded, revision]);
  const go = (url: string) => { setCurrent(url); onNavigate(url); };
  const params = new URLSearchParams(current);
  const isCurrent = (id: number, mode = 'auto', year?: number) => active && params.get('folder') === String(id)
    && (params.get('mode') ?? 'auto') === mode && (year !== undefined ? params.get('year') === String(year) : !params.has('year')) && !params.has('character');
  const visible = [...folders].sort((a, b) => Number(a.completion_goal === false) - Number(b.completion_goal === false) || (all ? a.name.localeCompare(b.name) : b.owned_original + b.owned_replica - a.owned_original - a.owned_replica || a.name.localeCompare(b.name))).filter(folder => (all || query || folder.owned_original + folder.owned_replica > 0) && folder.name.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  return <section className="library-tree" aria-label={pl ? 'Motywy katalogu' : 'Catalog themes'}>
    <div className="library-tree-heading"><span>{pl ? 'Motywy' : 'Themes'}</span><button onClick={() => setAll(value => !value)}>{all ? (pl ? 'Moje' : 'Mine') : (pl ? 'Wszystkie' : 'All')}</button></div>
    {all && <label className="tree-search"><Search size={14} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder={pl ? 'Znajdź motyw…' : 'Find a theme…'} aria-label={pl ? 'Szukaj motywów w panelu' : 'Search sidebar themes'} /></label>}
    {failed && <p className="hint">{pl ? 'Motywy chwilowo niedostępne' : 'Themes temporarily unavailable'}</p>}
    {visible.map(folder => <div key={folder.id} className="library-tree-branch">
      <div className={`tree-folder${isCurrent(folder.id) ? ' current' : active && activePath.includes(folder.id) ? ' ancestor' : ''}`}>
        <button className="tree-expand" aria-label={`${expanded === folder.id ? (pl ? 'Zwiń' : 'Collapse') : (pl ? 'Rozwiń' : 'Expand')}: ${folder.name}`} aria-expanded={expanded === folder.id} aria-controls={`theme-branch-${folder.id}`} onClick={() => { const next = expanded === folder.id ? null : folder.id; setExpanded(next); localStorage.setItem('figdex-expanded-theme', String(next ?? '')); }}>{expanded === folder.id ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>
        <button className="tree-folder-name" aria-current={isCurrent(folder.id) ? 'page' : undefined} onClick={() => go(`?catalog=1&folder=${folder.id}`)}><span>{folder.name}</span><small>{folder.owned_original + folder.owned_replica} / {folder.total}</small></button>
      </div>
      {expanded === folder.id && <div className="tree-children" id={`theme-branch-${folder.id}`}>
        <button className={isCurrent(folder.id, 'figures') ? 'current' : ''} aria-current={isCurrent(folder.id, 'figures') ? 'page' : undefined} onClick={() => go(`?catalog=1&folder=${folder.id}&mode=figures`)}>{pl ? 'Wszystkie figurki' : 'All figures'}</button>
        {!!branch?.characters.length && <button className={isCurrent(folder.id, 'characters') ? 'current' : ''} aria-current={isCurrent(folder.id, 'characters') ? 'page' : undefined} onClick={() => go(`?catalog=1&folder=${folder.id}&mode=characters`)}>{pl ? 'Postacie' : 'Characters'}</button>}
        {!branch && <span className="hint">{branchFailed ? (pl ? 'Nie udało się wczytać.' : 'Could not load.') : (pl ? 'Ładowanie…' : 'Loading…')}</span>}
        {branch?.grouping === 'folders' && branch.children.map(child => <button className={isCurrent(child.id) ? 'current' : ''} aria-current={isCurrent(child.id) ? 'page' : undefined} key={child.id} onClick={() => go(`?catalog=1&folder=${child.id}`)}><span>{child.name}</span><small>{child.owned_original + child.owned_replica} / {child.total}</small></button>)}
        {branch?.grouping === 'years' && branch.years.map(year => <button className={isCurrent(folder.id, 'figures', year.year) ? 'current' : ''} aria-current={isCurrent(folder.id, 'figures', year.year) ? 'page' : undefined} key={year.year} onClick={() => go(`?catalog=1&folder=${folder.id}&mode=figures&year=${year.year}`)}><span>{year.name}</span><small>{year.total}</small></button>)}
      </div>}
    </div>)}
    {!visible.length && !failed && <button className="tree-show-all" onClick={() => setAll(true)}>{pl ? 'Przeglądaj wszystkie motywy' : 'Browse all themes'}</button>}
  </section>;
}
