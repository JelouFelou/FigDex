import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';

type SetEntry = { id: string; number: string; canonical_number: string | null; name: string | null; quantity: number; catalog_status: string; version: number; variant_candidates: string[]; sync_error: string | null; sync_page: number; sync_queued: boolean };
type SetPage = { items: SetEntry[]; total: number; page: number; page_size: number };
type SetFigure = { external_id: string; name: string; image_url: string | null; per_set: number; expected: number; variant_numbers: string[]; owned_lego: number; owned_replica: number; wishlist: boolean; verification: string };
type SelectedVariant = { number: string; quantity: number; catalog_status: string; sync_error: string | null };
type SetFiguresPage = { set: SetEntry; items: SetFigure[]; total: number; page: number; selected_variants: SelectedVariant[] };
type VariantDetail = { number: string; name: string | null; year: number | null; num_parts: number | null; image_url: string | null };
type PreviewRow = { index: number; number: string; name: string | null; quantity: number; status: string; existing: SetEntry | null; selected?: boolean; action?: 'add' | 'keep' | 'replace' };
type Kind = 'lego_builder_json' | 'csv' | 'list';
type FigureImportRow = { set_number: string; set_name: string | null; external_id: string; name: string; image_url: string | null; expected: number; imported: number; remaining: number; existing: { item_id: string; available: number }[] };
type FigureImportPreview = { rows: FigureImportRow[]; ready_sets: number; unresolved_sets: number; fingerprint: string };

function VariantPicker({ item, details, failed, selected, pl, onToggle, onQuantity, onSave }: {
  item: SetEntry; details: VariantDetail[] | null; failed: boolean;
  selected: Record<string, number>; pl: boolean;
  onToggle: (number: string) => void; onQuantity: (number: string, quantity: number) => void;
  onSave: () => void;
}) {
  const selectedNumbers = Object.keys(selected);
  const totalQuantity = Object.values(selected).reduce((sum, quantity) => sum + quantity, 0);
  const invalid = Object.values(selected).some(quantity => !Number.isInteger(quantity) || quantity < 1 || quantity > 10000);
  return <div className="set-candidate-panel">
    {!details && !failed && <p role="status">{pl ? 'Pobieranie opisów wariantów…' : 'Loading variant details…'}</p>}
    {failed && <p className="error">{pl ? 'Nie udało się pobrać opisów. Możesz wybrać na podstawie numerów.' : 'Could not load descriptions. You can choose by number.'}</p>}
    <div className="set-candidate-grid">{item.variant_candidates.map(number => {
      const detail = details?.find(value => value.number === number);
      const checked = number in selected;
      return <article className={`set-candidate ${checked ? 'selected' : ''}`} key={number}>
        <label><input type="checkbox" checked={checked} onChange={() => onToggle(number)} />{pl ? 'Posiadam ten wariant' : 'I own this variant'}</label>
        {detail?.image_url ? <img src={detail.image_url} alt={detail.name ?? number} loading="lazy" decoding="async" referrerPolicy="no-referrer" /> : <div className="set-figure-fallback">{pl ? 'Brak zdjęcia' : 'No image'}</div>}
        <strong>{detail?.name || item.name || number}</strong><span>{number}{detail?.year ? ` · ${detail.year}` : ''}{detail?.num_parts ? ` · ${detail.num_parts} ${pl ? 'części' : 'parts'}` : ''}</span>
        {checked && <label>{pl ? 'Liczba sztuk' : 'Quantity'}<input type="number" min="1" max="10000" step="1" value={selected[number]} onChange={event => onQuantity(number, Number(event.target.value))} /></label>}
        <a href={`https://rebrickable.com/sets/${number}/`} target="_blank" rel="noopener noreferrer">{pl ? 'Sprawdź w Rebrickable' : 'View on Rebrickable'}</a>
      </article>;
    })}</div>
    <p>{pl ? `Wybrane warianty: ${selectedNumbers.length} · Łączna liczba sztuk: ${totalQuantity}.` : `${selectedNumbers.length} variants selected, ${totalQuantity} copies total.`}</p>
    <button className="primary" disabled={selectedNumbers.length === 0 || invalid || totalQuantity > 10000} onClick={onSave}>{pl ? 'Zapisz wybrane warianty' : 'Save selected variants'}</button>
  </div>;
}

export function SetsView({ language, onOpenCatalog, onChanged }: { language: 'pl' | 'en'; onOpenCatalog: (setNumber: string) => void; onChanged: () => void }) {
  const pl = language === 'pl';
  const [sets, setSets] = useState<SetPage | null>(null);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState<Kind>('lego_builder_json');
  const [content, setContent] = useState('');
  const [rows, setRows] = useState<PreviewRow[] | null>(null);
  const [absentCount, setAbsentCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [revision, setRevision] = useState(0);
  const [syncStatus, setSyncStatus] = useState<{ total: number; counts: Record<string, number>; queued: number } | null>(null);
  const [expandedSet, setExpandedSet] = useState<string | null>(null);
  const [figures, setFigures] = useState<SetFiguresPage | null>(null);
  const [figurePage, setFigurePage] = useState(1);
  const [chosenVariants, setChosenVariants] = useState<Record<string, Record<string, number>>>({});
  const [choiceOverride, setChoiceOverride] = useState<Record<string, SetEntry>>({});
  const [needsChoice, setNeedsChoice] = useState<{ total: number; items: SetEntry[] } | null>(null);
  const [activeChoice, setActiveChoice] = useState<string | null>(null);
  const [variantDetails, setVariantDetails] = useState<VariantDetail[] | null>(null);
  const [variantError, setVariantError] = useState(false);
  const importKey = useRef(crypto.randomUUID());
  const [figureImport, setFigureImport] = useState<FigureImportPreview | null>(null);
  const figureDetailsRef = useRef<HTMLDetailsElement>(null);
  const [figureImportUndo, setFigureImportUndo] = useState<string | null>(null);
  const [autoImport, setAutoImport] = useState<{ undo_id: string; undo_expires_at: string; added_copies: number; linked_copies: number; settled_sets: number; undone?: boolean } | null>(null);
  const [figureDecisions, setFigureDecisions] = useState<Record<string, string>>({});
  const [figureQuantities, setFigureQuantities] = useState<Record<string, number>>({});
  const [importCondition, setImportCondition] = useState<'new' | 'used' | 'damaged'>('used');
  const [importCompleteness, setImportCompleteness] = useState<'complete' | 'incomplete' | 'unknown'>('complete');
  const figureImportKey = useRef(crypto.randomUUID());

  useEffect(() => {
    let active = true;
    const refresh = () => api<{ last: typeof autoImport }>('sets/figures/reconcile/status')
      .then(value => { if (active) setAutoImport(value.last); }).catch(() => undefined);
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 6000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  async function undoAutoImport() {
    if (!autoImport || busy) return;
    setBusy(true); setError('');
    try {
      await api(`sets/figures/import/${autoImport.undo_id}/undo`, { method: 'POST' });
      setAutoImport({ ...autoImport, undone: true });
      setRevision(value => value + 1); onChanged();
      setNotice(pl ? 'Cofnięto automatyczny import figurek.' : 'Automatic figure import undone.');
    } catch { setError(pl ? 'Nie udało się cofnąć importu.' : 'Could not undo the import.'); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    if (figureImport && figureDetailsRef.current) {
      figureDetailsRef.current.open = figureImport.rows.some(row => row.remaining > 0 && row.existing.length > 0);
    }
  }, [figureImport]);

  function figureRowKey(row: FigureImportRow) { return `${row.set_number}:${row.external_id}`; }

  async function previewFigures() {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<FigureImportPreview>('sets/figures/import/preview');
      setFigureImport(result);
      setFigureDecisions(Object.fromEntries(result.rows.filter(row => row.remaining > 0).map(row => [
        figureRowKey(row), row.existing.length ? 'undecided' : 'add',
      ])));
      setFigureQuantities(Object.fromEntries(result.rows.filter(row => row.remaining > 0).map(row => [figureRowKey(row), row.remaining])));
      figureImportKey.current = crypto.randomUUID();
    } catch { setError(pl ? 'Nie udało się przygotować podglądu figurek.' : 'Could not prepare figure preview.'); }
    finally { setBusy(false); }
  }

  async function commitFigures() {
    if (!figureImport) return;
    const decisions = figureImport.rows.filter(row => row.remaining > 0).map(row => {
      const value = figureDecisions[figureRowKey(row)] ?? 'skip';
      return { set_number: row.set_number, external_id: row.external_id,
        action: value.startsWith('link:') ? 'link' : value,
        collection_item_id: value.startsWith('link:') ? value.slice(5) : null,
        quantity: value === 'skip' ? null : figureQuantities[figureRowKey(row)],
        condition: importCondition,
        completeness: importCompleteness === 'unknown' ? null : importCompleteness };
    });
    setBusy(true); setError('');
    try {
      const result = await api<{ added_copies: number; linked_copies: number; skipped_copies: number; undo_id: string }>('sets/figures/import/commit', {
        method: 'POST', headers: { 'Idempotency-Key': figureImportKey.current },
        body: JSON.stringify({ fingerprint: figureImport.fingerprint, decisions }),
      });
      setNotice(pl ? `Dodano ${result.added_copies} figurek, powiązano ${result.linked_copies} istniejących, pominięto ${result.skipped_copies}.` : `Added ${result.added_copies} figures, linked ${result.linked_copies} existing, skipped ${result.skipped_copies}.`);
      setFigureImportUndo(result.undo_id);
      setFigureImport(null); setRevision(value => value + 1); onChanged();
    } catch (reason) {
      setError(reason instanceof ApiError && reason.code === 'set_import_preview_stale'
        ? (pl ? 'Dane zmieniły się od podglądu. Odśwież go przed zatwierdzeniem.' : 'Data changed since preview. Refresh it before confirming.')
        : (pl ? 'Nie udało się dodać figurek. Sprawdź wybory i spróbuj ponownie.' : 'Could not add figures. Review choices and retry.'));
    } finally { setBusy(false); }
  }

  async function undoFigureImport() {
    if (!figureImportUndo || busy) return;
    setBusy(true); setError('');
    try {
      await api(`sets/figures/import/${figureImportUndo}/undo`, { method: 'POST' });
      setFigureImportUndo(null);
      setNotice(pl ? 'Cofnięto import figurek. Możesz ponownie przejrzeć zestawy.' : 'Figure import undone. You can review the sets again.');
      setRevision(value => value + 1); onChanged();
    } catch (reason) {
      setError(reason instanceof ApiError && reason.code === 'set_import_changed'
        ? (pl ? 'Nie można cofnąć importu, bo jedna z dodanych partii została już zmieniona.' : 'Cannot undo the import because an added batch has changed.')
        : (pl ? 'Nie można już cofnąć tego importu.' : 'This import can no longer be undone.'));
      setFigureImportUndo(null);
    } finally { setBusy(false); }
  }

  useEffect(() => {
    const abort = new AbortController();
    api<SetPage>(`sets?page=${page}&page_size=50&q=${encodeURIComponent(query)}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setSets(value); })
      .catch(() => { if (!abort.signal.aborted) setError(pl ? 'Nie udało się pobrać zestawów.' : 'Could not load sets.'); });
    return () => abort.abort();
  }, [page, query, revision, pl]);

  useEffect(() => {
    const abort = new AbortController();
    api<{ total: number; items: SetEntry[] }>('sets/sync/needs-choice', { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setNeedsChoice(value); })
      .catch(() => { if (!abort.signal.aborted) setError(pl ? 'Nie udało się pobrać wariantów zestawów.' : 'Could not load set variants.'); });
    return () => abort.abort();
  }, [revision, pl]);

  useEffect(() => {
    if (!activeChoice) return;
    const abort = new AbortController();
    setVariantDetails(null); setVariantError(false);
    api<{ items: VariantDetail[] }>(`sets/${activeChoice}/variants`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setVariantDetails(value.items); })
      .catch(() => { if (!abort.signal.aborted) setVariantError(true); });
    return () => abort.abort();
  }, [activeChoice]);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      void api<{ total: number; counts: Record<string, number>; queued: number }>('sets/sync/status')
        .then(value => { if (active) setSyncStatus(value); })
        .catch(() => { if (active) setSyncStatus(null); });
    };
    refresh();
    const timer = window.setInterval(() => {
      refresh();
      setRevision(value => value + 1);
    }, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    if (!expandedSet) return;
    const abort = new AbortController();
    api<SetFiguresPage>(`sets/${expandedSet}/figures?page=${figurePage}`, { signal: abort.signal })
      .then(value => { if (!abort.signal.aborted) setFigures(value); })
      .catch(() => { if (!abort.signal.aborted) setError(pl ? 'Nie udało się pobrać figurek zestawu.' : 'Could not load set figures.'); });
    return () => abort.abort();
  }, [expandedSet, figurePage, revision, pl]);

  async function preview() {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ rows: PreviewRow[]; absent_count: number }>('sets/import/preview', { method: 'POST', body: JSON.stringify({ kind, content }) });
      importKey.current = crypto.randomUUID();
      setAbsentCount(result.absent_count);
      setRows(result.rows.map(row => ({ ...row, selected: row.status === 'new', action: row.status === 'new' ? 'add' : 'keep' })));
    } catch (reason) { setError(reason instanceof ApiError ? reason.code : pl ? 'Nie udało się odczytać pliku.' : 'Could not read file.'); }
    finally { setBusy(false); }
  }

  async function commit() {
    if (!rows) return;
    const entries = rows.filter(row => row.selected && (row.status === 'new' || row.status === 'existing'))
      .map(row => ({ number: row.number, name: row.name, quantity: row.quantity, action: row.action }));
    setBusy(true); setError('');
    try {
      const result = await api<{ added: number; updated: number; kept: number }>('sets/import/commit', {
        method: 'POST', headers: { 'Idempotency-Key': importKey.current }, body: JSON.stringify({ kind, entries }),
      });
      setNotice(pl ? `Dodano ${result.added}, zaktualizowano ${result.updated}, bez zmian ${result.kept}.` : `Added ${result.added}, updated ${result.updated}, unchanged ${result.kept}.`);
      setRows(null); setContent(''); setRevision(value => value + 1); onChanged();
    } catch (reason) { setError(reason instanceof ApiError ? reason.code : pl ? 'Błąd zapisu.' : 'Save failed.'); }
    finally { setBusy(false); }
  }

  function changeRow(index: number, patch: Partial<PreviewRow>) {
    setRows(current => current?.map(row => row.index === index ? { ...row, ...patch } : row) ?? null);
  }

  async function editSet(item: SetEntry) {
    const raw = window.prompt(pl ? 'Liczba posiadanych zestawów' : 'Number of owned sets', String(item.quantity));
    if (raw === null) return;
    const quantity = Number(raw);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 10000) { setError(pl ? 'Ilość musi wynosić od 1 do 10000.' : 'Quantity must be 1–10000.'); return; }
    try {
      await api(`sets/${item.id}`, { method: 'PATCH', body: JSON.stringify({ version: item.version, name: item.name, quantity }) });
      setRevision(value => value + 1);
    } catch { setError(pl ? 'Nie udało się zapisać zmiany.' : 'Could not save change.'); }
  }

  async function removeSet(item: SetEntry) {
    if (!window.confirm(pl ? `Usunąć zestaw ${item.number}?` : `Remove set ${item.number}?`)) return;
    try {
      await api(`sets/${item.id}?version=${item.version}`, { method: 'DELETE' });
      setRevision(value => value + 1);
    } catch { setError(pl ? 'Nie udało się usunąć zestawu.' : 'Could not remove set.'); }
  }

  function openCatalog(item: SetEntry) {
    let number = item.number;
    if (!number.includes('-')) {
      const selected = window.prompt(
        pl ? `Podaj pełny numer wariantu zestawu ${number} (np. ${number}-1). FigDex nie wybiera go automatycznie.` :
          `Enter the full variant number for set ${number} (for example ${number}-1). FigDex will not select it automatically.`,
        `${number}-`,
      );
      if (selected === null) return;
      number = selected.trim();
      if (!new RegExp(`^${item.number}-[1-9][0-9]{0,3}$`).test(number)) {
        setError(pl ? 'Podaj poprawny wariant tego zestawu.' : 'Enter a valid variant of this set.');
        return;
      }
    }
    onOpenCatalog(number);
  }

  async function chooseVariants(item: SetEntry) {
    const variants = Object.entries(chosenVariants[item.id] ?? {}).map(([number, quantity]) => ({ number, quantity }));
    if (!variants.length) return;
    try {
      await api(`sets/${item.id}/selected-variants`, { method: 'PUT', body: JSON.stringify({ version: item.version, variants }) });
      setActiveChoice(null); setVariantDetails(null);
      setChoiceOverride(previous => { const next = { ...previous }; delete next[item.id]; return next; });
      setRevision(value => value + 1);
    } catch { setError(pl ? 'Nie udało się zapisać wariantów. Odśwież listę i spróbuj ponownie.' : 'Could not save variants. Refresh the list and retry.'); }
  }

  async function openChoice(item: SetEntry) {
    if (activeChoice === item.id) { setActiveChoice(null); return; }
    let currentItem = item;
    if (!item.number.includes('-')) {
      try {
        currentItem = await api<SetEntry>(`sets/${item.id}/variant-options`, { method: 'POST' });
        setChoiceOverride(previous => ({ ...previous, [item.id]: currentItem }));
        setRevision(value => value + 1);
      } catch { setError(pl ? 'Nie udało się pobrać wariantów tego zestawu.' : 'Could not load set variants.'); return; }
    }
    setActiveChoice(item.id);
    try {
      const current = await api<{ items: SelectedVariant[] }>(`sets/${item.id}/selected-variants`);
      const selected = Object.fromEntries(current.items.filter(value => currentItem.variant_candidates.includes(value.number)).map(value => [value.number, value.quantity]));
      if (!current.items.length && currentItem.canonical_number && currentItem.variant_candidates.includes(currentItem.canonical_number)) {
        selected[currentItem.canonical_number] = currentItem.quantity;
      }
      setChosenVariants(previous => ({ ...previous, [item.id]: selected }));
    } catch { setError(pl ? 'Nie udało się odczytać wybranych wariantów.' : 'Could not load selected variants.'); }
  }

  function toggleVariant(itemId: string, number: string) {
    setChosenVariants(previous => {
      const current = { ...(previous[itemId] ?? {}) };
      if (number in current) delete current[number]; else current[number] = 1;
      return { ...previous, [itemId]: current };
    });
  }

  function changeVariantQuantity(itemId: string, number: string, quantity: number) {
    setChosenVariants(previous => ({ ...previous, [itemId]: { ...(previous[itemId] ?? {}), [number]: quantity } }));
  }

  async function retrySync(item: SetEntry) {
    try {
      await api(`sets/${item.id}/retry`, { method: 'POST' });
      setRevision(value => value + 1);
    } catch { setError(pl ? 'Nie udało się wznowić pobierania.' : 'Could not retry sync.'); }
  }

  async function startSync() {
    if (!syncStatus) return;
    const text = pl
      ? `Rozpocząć pobieranie figurek z Twoich zestawów? Numery zestawów zostaną wysłane do Rebrickable (do ${syncStatus.total} zestawów).`
      : `Fetch figures from your sets? Set numbers will be sent to Rebrickable (up to ${syncStatus.total} sets).`;
    if (!window.confirm(text)) return;
    try {
      const result = await api<{ queued: number; needs_choice: number }>('sets/sync/start', { method: 'POST' });
      setNotice(pl ? `Dodano do kolejki: ${result.queued}. Wymaga wyboru wariantu: ${result.needs_choice}.` : `Queued: ${result.queued}. Need variant choice: ${result.needs_choice}.`);
      setRevision(value => value + 1);
    } catch (reason) { setError(reason instanceof ApiError && reason.code === 'catalog_key_missing' ? (pl ? 'Brak klucza API Rebrickable.' : 'Rebrickable API key is missing.') : (pl ? 'Nie udało się uruchomić pobierania.' : 'Could not start sync.')); }
  }

  function toggleDetails(item: SetEntry) {
    setFigures(null); setFigurePage(1);
    setExpandedSet(current => current === item.id ? null : item.id);
  }

  const reviewRows = figureImport?.rows.filter(row => row.remaining > 0) ?? [];
  const copiesToAdd = reviewRows.reduce((sum, row) => sum + (
    figureDecisions[figureRowKey(row)] === 'add' ? figureQuantities[figureRowKey(row)] ?? row.remaining : 0
  ), 0);
  const copiesToLink = reviewRows.reduce((sum, row) => sum + (
    figureDecisions[figureRowKey(row)]?.startsWith('link:') ? figureQuantities[figureRowKey(row)] ?? row.remaining : 0
  ), 0);
  const copiesToSkip = reviewRows.reduce((sum, row) => {
    const decision = figureDecisions[figureRowKey(row)];
    if (decision === 'skip') return sum + row.remaining;
    if (decision === 'add' || decision?.startsWith('link:')) return sum + row.remaining - (figureQuantities[figureRowKey(row)] ?? row.remaining);
    return sum;
  }, 0);
  const undecidedRows = reviewRows.filter(row => figureDecisions[figureRowKey(row)] === 'undecided').length;
  const invalidFigureQuantity = reviewRows.some(row => {
    const decision = figureDecisions[figureRowKey(row)];
    const quantity = figureQuantities[figureRowKey(row)];
    return decision !== 'skip' && decision !== 'undecided' && (!Number.isInteger(quantity) || quantity < 1 || quantity > Math.min(row.remaining, 10000));
  });

  return <div className="sets-view">
    <details className="settings-card sets-import"><summary><strong>{pl ? 'Importuj nowe zestawy' : 'Import new sets'}</strong><span>LEGO Builder JSON · CSV · {pl ? 'numery' : 'numbers'}</span></summary><div>
      <p>{pl ? 'Wybierz plik LEGO Builder JSON lub CSV albo wklej numery, po jednym w wierszu. FigDex pobierze składy zestawów, a potem pokaże zbiorczy podgląd figurek przed dodaniem ich do kolekcji.' : 'Choose a LEGO Builder JSON or CSV file, or paste set numbers. FigDex fetches the set inventories and then shows a figure preview for approval before adding copies to your collection.'}</p>
      <div className="sets-controls"><label>{pl ? 'Format' : 'Format'}<select value={kind} onChange={event => { setKind(event.target.value as Kind); setRows(null); }}><option value="lego_builder_json">LEGO Builder JSON</option><option value="csv">CSV</option><option value="list">{pl ? 'Lista numerów' : 'Number list'}</option></select></label>
        <label>{pl ? 'Plik' : 'File'}<input type="file" accept={kind === 'lego_builder_json' ? '.json,application/json' : kind === 'csv' ? '.csv,text/csv' : '.txt,text/plain'} onChange={async event => { const file = event.target.files?.[0]; if (!file) return; if (file.size > 2 * 1024 * 1024) { setError(pl ? 'Plik jest za duży.' : 'File is too large.'); return; } setContent(await file.text()); setRows(null); }} /></label></div>
      <label>{pl ? 'Dane do importu' : 'Import data'}<textarea value={content} onChange={event => { setContent(event.target.value); setRows(null); }} rows={5} /></label>
      <button className="primary" disabled={busy || !content.trim()} onClick={() => void preview()}>{pl ? 'Pokaż podgląd' : 'Preview'}</button>
    </div></details>
    {rows && <section className="sets-preview"><h2>{pl ? 'Podgląd' : 'Preview'} ({rows.length})</h2>
      <p>{pl ? `Nowe: ${rows.filter(row => row.status === 'new').length} · istniejące: ${rows.filter(row => row.status === 'existing').length} · duplikaty: ${rows.filter(row => row.status === 'duplicate').length} · błędne: ${rows.filter(row => row.status !== 'new' && row.status !== 'existing' && row.status !== 'duplicate').length} · nieobecne w pliku: ${absentCount}` : `New: ${rows.filter(row => row.status === 'new').length} · existing: ${rows.filter(row => row.status === 'existing').length} · duplicates: ${rows.filter(row => row.status === 'duplicate').length} · invalid: ${rows.filter(row => row.status !== 'new' && row.status !== 'existing' && row.status !== 'duplicate').length} · absent from file: ${absentCount}`}</p>
      <p>{pl ? 'Powtórzenia i błędne numery wymagają poprawy w źródle. Istniejące zestawy pozostają bez zmian, chyba że wybierzesz „Zastąp ilość”.' : 'Duplicates and invalid numbers need correction in the source. Existing sets stay unchanged unless you select “Replace quantity”.'}</p>
      <div className="sets-table-wrap"><table><thead><tr><th></th><th>{pl ? 'Numer' : 'Number'}</th><th>{pl ? 'Nazwa' : 'Name'}</th><th>{pl ? 'Ilość' : 'Quantity'}</th><th>{pl ? 'Stan' : 'Status'}</th><th>{pl ? 'Działanie' : 'Action'}</th></tr></thead><tbody>{rows.map(row => <tr key={row.index}><td><input type="checkbox" checked={!!row.selected} disabled={row.status !== 'new' && row.status !== 'existing'} onChange={event => changeRow(row.index, { selected: event.target.checked })} /></td><td>{row.number || '—'}</td><td><input aria-label={`${pl ? 'Nazwa' : 'Name'} ${row.index + 1}`} value={row.name ?? ''} maxLength={200} onChange={event => changeRow(row.index, { name: event.target.value })} /></td><td><input aria-label={`${pl ? 'Ilość' : 'Quantity'} ${row.index + 1}`} type="number" min="1" max="10000" value={row.quantity} onChange={event => changeRow(row.index, { quantity: Number(event.target.value) })} /></td><td>{row.status}</td><td>{row.status === 'existing' ? <select aria-label={`${pl ? 'Działanie' : 'Action'} ${row.index + 1}`} value={row.action} onChange={event => changeRow(row.index, { action: event.target.value as 'keep' | 'replace' })}><option value="keep">{pl ? 'Zachowaj' : 'Keep'}</option><option value="replace">{pl ? 'Zastąp ilość' : 'Replace quantity'}</option></select> : row.status === 'new' ? pl ? 'Dodaj' : 'Add' : '—'}</td></tr>)}</tbody></table></div>
      <button className="primary" disabled={busy || !rows.some(row => row.selected) || rows.some(row => row.selected && (!Number.isInteger(row.quantity) || row.quantity < 1 || row.quantity > 10000))} onClick={() => void commit()}>{pl ? 'Zapisz wybrane' : 'Save selected'}</button>
    </section>}
    {error && <p className="error" role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {figureImportUndo && <p role="status"><button className="secondary" disabled={busy} onClick={() => void undoFigureImport()}>{pl ? 'Cofnij import figurek' : 'Undo figure import'}</button></p>}
    <section className="sets-owned"><h2>{pl ? 'Posiadane zestawy' : 'Owned sets'} ({sets?.total ?? '—'})</h2>
      {autoImport && <div className="auto-import-notice" role="status"><span>{autoImport.undone ? (pl ? 'Automatyczny import cofnięty.' : 'Automatic import undone.') : (pl ? `Automatycznie rozliczono ${autoImport.settled_sets} zestawów: dodano ${autoImport.added_copies} figurek, powiązano ${autoImport.linked_copies}.` : `Automatically reconciled ${autoImport.settled_sets} sets: added ${autoImport.added_copies} figures, linked ${autoImport.linked_copies}.`)}</span>{!autoImport.undone && new Date(autoImport.undo_expires_at).getTime() > Date.now() && <button className="secondary" disabled={busy} onClick={() => void undoAutoImport()}>{pl ? 'Cofnij' : 'Undo'}</button>}</div>}
      <section className="settings-card set-figure-import"><div><h3>{pl ? 'Figurki z posiadanych zestawów' : 'Figures from owned sets'}</h3><p>{pl ? 'Nowe figurki z jednoznacznych zestawów trafiają do kolekcji automatycznie. Sprawdź pozycje wymagające Twojej decyzji.' : 'Unambiguous set figures enter the collection automatically. Review items requiring your decision.'}</p></div><button className="primary" disabled={busy} onClick={() => void previewFigures()}>{pl ? 'Przejrzyj nierozstrzygnięte' : 'Review unresolved'}</button></section>
      {figureImport && <section className="sets-preview set-figure-review"><div className="set-review-heading"><div><h3>{pl ? 'Podgląd importu figurek' : 'Figure import preview'}</h3><p>{pl ? `Gotowe zestawy: ${figureImport.ready_sets} · wymagają rozstrzygnięcia: ${figureImport.unresolved_sets} · figurki do decyzji: ${reviewRows.length}.` : `Ready sets: ${figureImport.ready_sets} · unresolved: ${figureImport.unresolved_sets} · figures to decide: ${reviewRows.length}.`}</p></div><button className="secondary" onClick={() => setFigureImport(null)}>{pl ? 'Zamknij' : 'Close'}</button></div>
        {reviewRows.length === 0 ? <p>{pl ? 'Wszystkie pobrane figurki są już rozliczone albo zestawy nie zawierają figurek.' : 'All fetched figures are already accounted for, or the sets contain no figures.'}</p> : <>
          <div className="set-review-impact"><strong>+{copiesToAdd} {pl ? 'figurek w kolekcji' : 'figures in collection'}</strong><span>{pl ? `Powiązanie istniejących: ${copiesToLink} · świadomie pominięte: ${copiesToSkip} · wymagają decyzji: ${undecidedRows}` : `Existing copies to link: ${copiesToLink} · explicitly skipped: ${copiesToSkip} · need a decision: ${undecidedRows}`}</span></div>
          <p>{pl ? 'Dla figurek obecnych już w kolekcji wybierz: dodaj nowy egzemplarz, powiąż istniejący albo pomiń. Powiązanie nie zwiększa liczby figurek.' : 'For figures already in your collection, choose to add a new copy, link an existing copy, or skip. Linking does not increase the count.'}</p>
          <div className="set-review-defaults"><label>{pl ? 'Stan nowych egzemplarzy (propozycja)' : 'Condition of new copies (proposal)'}<select value={importCondition} onChange={event => setImportCondition(event.target.value as 'new' | 'used' | 'damaged')}><option value="used">{pl ? 'Używana' : 'Used'}</option><option value="new">{pl ? 'Nowa' : 'New'}</option><option value="damaged">{pl ? 'Uszkodzona' : 'Damaged'}</option></select></label><label>{pl ? 'Kompletność (propozycja)' : 'Completeness (proposal)'}<select value={importCompleteness} onChange={event => setImportCompleteness(event.target.value as 'complete' | 'incomplete' | 'unknown')}><option value="complete">{pl ? 'Kompletna' : 'Complete'}</option><option value="incomplete">{pl ? 'Niekompletna' : 'Incomplete'}</option><option value="unknown">{pl ? 'Nieustalona' : 'Unknown'}</option></select></label></div>
          <details className="set-review-details" ref={figureDetailsRef}><summary>{pl ? `Pokaż szczegóły ${reviewRows.length} pozycji i zmień wybory` : `Show ${reviewRows.length} rows and edit choices`}</summary><div className="sets-table-wrap"><table><thead><tr><th>{pl ? 'Zestaw' : 'Set'}</th><th>{pl ? 'Figurka' : 'Figure'}</th><th>{pl ? 'Oczekiwane' : 'Expected'}</th><th>{pl ? 'Ilość' : 'Quantity'}</th><th>{pl ? 'Decyzja' : 'Decision'}</th></tr></thead><tbody>{reviewRows.map(row => { const key = figureRowKey(row); const decision = figureDecisions[key] ?? 'undecided'; const quantity = figureQuantities[key] ?? row.remaining; return <tr key={key}><td>{row.set_number}</td><td><div className="set-review-figure">{row.image_url ? <img src={row.image_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; }} /> : null}<span><strong>{row.name}</strong><small>{row.external_id}</small></span></div></td><td>{row.remaining}{row.imported > 0 && <small>{pl ? ` · już rozliczono ${row.imported}` : ` · already accounted for ${row.imported}`}</small>}</td><td><input aria-label={`${pl ? 'Ilość' : 'Quantity'}: ${row.name}, ${row.set_number}`} type="number" min="1" max={Math.min(row.remaining, 10000)} value={quantity} disabled={decision === 'skip' || decision === 'undecided'} onChange={event => setFigureQuantities(previous => ({ ...previous, [key]: Number(event.target.value) }))} /></td><td><select aria-label={`${pl ? 'Decyzja' : 'Decision'}: ${row.name}, ${row.set_number}`} value={decision} onChange={event => setFigureDecisions(previous => ({ ...previous, [key]: event.target.value }))}>{row.existing.length > 0 && <option value="undecided">{pl ? 'Wybierz działanie' : 'Choose action'}</option>}<option value="add">{pl ? 'Dodaj do kolekcji' : 'Add to collection'}</option><option value="skip">{pl ? 'Pomiń' : 'Skip'}</option>{row.existing.filter(item => item.available >= quantity).map(item => <option value={`link:${item.item_id}`} key={item.item_id}>{pl ? `Powiąż istniejące (dostępne ${item.available})` : `Link existing (available ${item.available})`}</option>)}</select></td></tr>; })}</tbody></table></div></details>
          <div className="set-review-actions"><span>{undecidedRows > 0 ? (pl ? `Wybierz działanie dla ${undecidedRows} pozycji.` : `Choose an action for ${undecidedRows} rows.`) : (pl ? 'Zapis nastąpi dopiero po zatwierdzeniu.' : 'Nothing is saved until you confirm.')}</span><button className="primary" disabled={busy || invalidFigureQuantity || undecidedRows > 0} onClick={() => void commitFigures()}>{copiesToAdd > 0 ? (pl ? `Dodaj ${copiesToAdd} figurek do kolekcji` : `Add ${copiesToAdd} figures to collection`) : (pl ? 'Zapisz decyzje' : 'Save decisions')}</button></div>
        </>}
      </section>}
      {syncStatus && syncStatus.total > 0 && <div className="set-sync-summary" role="status"><strong>{pl ? 'Wyszukiwanie figurek w zestawach' : 'Finding figures in sets'}</strong><p>{pl ? `Zakończono ${(syncStatus.counts.ready ?? 0) + (syncStatus.counts.no_minifigs ?? 0)} z ${syncStatus.total}.` : `Completed ${(syncStatus.counts.ready ?? 0) + (syncStatus.counts.no_minifigs ?? 0)} of ${syncStatus.total}.`} {needsChoice?.total ? (pl ? `${needsChoice.total} zestawów czeka na wybór wariantu.` : `${needsChoice.total} sets need a variant choice.`) : null} {syncStatus.queued > 0 ? (pl ? `${syncStatus.queued} w kolejce.` : `${syncStatus.queued} queued.`) : null}</p><progress max={syncStatus.total} value={(syncStatus.counts.ready ?? 0) + (syncStatus.counts.no_minifigs ?? 0)} /><p>{pl ? `${syncStatus.counts.ready ?? 0} z figurkami, ${syncStatus.counts.no_minifigs ?? 0} bez figurek, ${syncStatus.counts.failed ?? 0} z błędem.` : `${syncStatus.counts.ready ?? 0} with figures, ${syncStatus.counts.no_minifigs ?? 0} without figures, ${syncStatus.counts.failed ?? 0} failed.`}</p>{syncStatus.queued === 0 && syncStatus.total > (syncStatus.counts.ready ?? 0) + (syncStatus.counts.no_minifigs ?? 0) + (needsChoice?.total ?? 0) && <button className="primary" onClick={() => void startSync()}>{pl ? 'Pobierz pozostałe figurki' : 'Fetch remaining figures'}</button>}</div>}
      {needsChoice && needsChoice.total > 0 && <section className="set-choice-section" id="sets-needs-choice"><h3>{pl ? `Wymagają wyboru wariantów (${needsChoice.total})` : `Variant choices needed (${needsChoice.total})`}</h3><p>{pl ? 'Możesz posiadać kilka wariantów z jednego numeru. Zaznacz każdy posiadany wariant i podaj jego ilość. Pozostałe nie zostaną dodane.' : 'You may own several variants under one number. Select each owned variant and its quantity. The others will not be added.'}</p>
        {needsChoice.items.map(item => <article className="set-choice-item" key={item.id}><div><strong>{item.number} · {item.name || (pl ? 'Bez nazwy' : 'Unnamed')}</strong><span>{(choiceOverride[item.id] ?? item).variant_candidates.length} {pl ? 'możliwych wariantów' : 'possible variants'}</span><button className="secondary" onClick={() => void openChoice(item)}>{activeChoice === item.id ? (pl ? 'Zwiń' : 'Collapse') : (pl ? 'Wybierz warianty' : 'Select variants')}</button></div>
          {activeChoice === item.id && <VariantPicker item={choiceOverride[item.id] ?? item} details={variantDetails} failed={variantError} selected={chosenVariants[item.id] ?? {}} pl={pl} onToggle={number => toggleVariant(item.id, number)} onQuantity={(number, quantity) => changeVariantQuantity(item.id, number, quantity)} onSave={() => void chooseVariants(choiceOverride[item.id] ?? item)} />}
        </article>)}</section>}
      <input type="search" value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} placeholder={pl ? 'Szukaj numeru lub nazwy' : 'Search number or name'} />
      {sets?.items.map(item => <article className="settings-card set-item" key={item.id}><div className="set-item-main"><strong>{item.number} · {item.name || (pl ? 'Bez nazwy' : 'Unnamed')}</strong><p>{pl ? 'Ilość' : 'Quantity'}: {item.quantity} · {item.catalog_status === 'ready' ? (pl ? 'Figurki pobrane' : 'Figures loaded') : item.catalog_status === 'no_minifigs' ? (pl ? 'Brak figurek w katalogu' : 'No catalog figures') : item.catalog_status === 'pending' ? (pl ? 'Pobieranie w toku' : 'Fetching figures') : item.catalog_status === 'failed' ? (pl ? `Błąd: ${item.sync_error ?? 'nieznany'}` : `Error: ${item.sync_error ?? 'unknown'}`) : item.variant_candidates.length > 1 ? (pl ? 'Wybierz warianty' : 'Choose variants') : item.sync_queued ? (pl ? 'Dopasowywanie numeru' : 'Matching set number') : (pl ? 'Oczekuje na pobranie' : 'Waiting to fetch')}</p>
        {activeChoice === item.id && item.catalog_status !== 'unresolved' && <VariantPicker item={choiceOverride[item.id] ?? item} details={variantDetails} failed={variantError} selected={chosenVariants[item.id] ?? {}} pl={pl} onToggle={number => toggleVariant(item.id, number)} onQuantity={(number, quantity) => changeVariantQuantity(item.id, number, quantity)} onSave={() => void chooseVariants(choiceOverride[item.id] ?? item)} />}
        {expandedSet === item.id && <div className="set-figures"><h3>{pl ? 'Figurki z zestawu' : 'Figures in set'} {figures && `(${figures.total})`}</h3>
          {figures && figures.selected_variants.length > 0 && <p>{pl ? 'Wybrane warianty' : 'Selected variants'}: {figures.selected_variants.map(value => `${value.number} ×${value.quantity}`).join(', ')}</p>}
          {item.catalog_status === 'pending' && <p>{pl ? 'Pobieranie trwa. Wyniki pojawią się po zakończeniu.' : 'Fetching. Results will appear when complete.'}</p>}
          {item.catalog_status === 'no_minifigs' && <p>{pl ? 'Katalog nie przypisuje minifigurek do tego zestawu.' : 'The catalog lists no minifigures in this set.'}</p>}
          {figures && figures.items.length > 0 && <div className="set-figure-grid">{figures.items.map(figure => <article className="set-figure" key={figure.external_id}>{figure.image_url ? <img src={figure.image_url} alt={figure.name} loading="lazy" decoding="async" referrerPolicy="no-referrer" /> : <div className="set-figure-fallback">{pl ? 'Brak zdjęcia' : 'No image'}</div>}<strong>{figure.name}</strong><small>{figure.external_id}</small><p>{pl ? 'Warianty' : 'Variants'}: {figure.variant_numbers.join(', ')}</p><p>{pl ? 'Oczekiwane z zestawu' : 'Expected from set'}: {figure.expected}</p><p>{pl ? 'W kolekcji' : 'In collection'}: LEGO {figure.owned_lego}, {pl ? 'repliki' : 'replicas'} {figure.owned_replica}</p><p>{pl ? 'Weryfikacja: nieustalona' : 'Verification: unknown'}{figure.wishlist ? ` · ${pl ? 'na wishliście' : 'on wishlist'}` : ''}</p><button className="secondary" onClick={() => onOpenCatalog(figure.external_id)}>{pl ? 'Otwórz figurkę' : 'Open figure'}</button></article>)}</div>}
          {figures && figures.total > 48 && <div className="pagination"><button className="secondary" disabled={figurePage === 1} onClick={() => setFigurePage(value => value - 1)}>{pl ? 'Poprzednia' : 'Previous'}</button><span>{figurePage} / {Math.ceil(figures.total / 48)}</span><button className="secondary" disabled={figurePage * 48 >= figures.total} onClick={() => setFigurePage(value => value + 1)}>{pl ? 'Następna' : 'Next'}</button></div>}
        </div>}</div><div className="set-item-actions"><button className="secondary" onClick={() => toggleDetails(item)}>{expandedSet === item.id ? (pl ? 'Zamknij figurki' : 'Hide figures') : (pl ? 'Pokaż figurki' : 'Show figures')}</button>{item.catalog_status === 'failed' && <button className="secondary" onClick={() => void retrySync(item)}>{pl ? 'Ponów pobieranie' : 'Retry'}</button>}<button className="secondary" onClick={() => openCatalog(item)}>{pl ? 'Katalog' : 'Catalog'}</button>{!item.number.includes('-') && item.catalog_status !== 'unresolved' ? <button className="secondary" onClick={() => void openChoice(item)}>{pl ? 'Edytuj warianty' : 'Edit variants'}</button> : <button className="secondary" onClick={() => void editSet(item)}>{pl ? 'Edytuj ilość' : 'Edit quantity'}</button>}<button className="secondary" onClick={() => void removeSet(item)}>{pl ? 'Usuń' : 'Remove'}</button></div></article>)}
      {sets && sets.total > sets.page_size && <div className="pagination"><button className="secondary" disabled={page === 1} onClick={() => setPage(value => value - 1)}>{pl ? 'Poprzednia' : 'Previous'}</button><span>{page} / {Math.ceil(sets.total / sets.page_size)}</span><button className="secondary" disabled={page * sets.page_size >= sets.total} onClick={() => setPage(value => value + 1)}>{pl ? 'Następna' : 'Next'}</button></div>}
    </section>
  </div>;
}
