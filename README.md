# FigDex

> **Uwaga (4 grudnia 2026):** obowiązującą specyfikacją jest ignorowany przez Git plik `Docs/PRODUCT_REDESIGN.md`, a aktualny stan prac opisuje `Docs/CURRENT_DIRECTION.md`. Poniższa lista funkcji pochodzi z poprzedniej koncepcji i jest w trakcie aktualizacji. Pełny katalog Rebrickable pobiera się teraz automatycznie z oficjalnych CSV.GZ do trwałego wolumenu Dockera; nie wymaga ręcznego pobierania plików ani klucza API do samego indeksu. Zdjęcia są pobierane przez backend na żądanie. Kolekcja pokazuje jedną kartę na wariant, a główna nawigacja ma Kolekcję i Katalog. Dane historyczne pozostają w bazie.

Prywatna, lokalna biblioteka minifigurek. Jeden użytkownik, ciemny motyw, interfejs PL/EN, bez logowania. Aktualna wizja produktu jest w lokalnym `Docs/FINAL_VISION.md`; stan wdrożenia i luki w `Docs/IMPLEMENTATION_STATUS.md`.

## Co już działa

- Kolekcja jako strona startowa, z liczbą fizycznych egzemplarzy nad galerią.
- Ręczne dodawanie figurek: nazwa, motyw, ilość, pochodzenie, stan, kompletność i notatka.
- Dodawanie kolejnych partii z kafelka. Oryginał i replika jednego wariantu mają osobne kafelki; ilości są sumowane.
- Szczegóły w panelu bocznym: edycja całej partii albo pojedynczego egzemplarza (rozdzielenie), usuwanie po potwierdzeniu i cofnięcie przez 5 minut.
- Ulubione dla pary wariant + pochodzenie: serce na kafelku; ulubione są na początku kolekcji. Usunięcie ostatniej partii usuwa oznaczenie, cofnięcie je przywraca.
- Katalog Rebrickable: wyszukiwanie na żądanie po nazwie i ID figurki, pełnym lub bazowym numerze zestawu oraz obsługiwanym linku Rebrickable; wymaga własnego klucza API. Dla bazowego numeru z kilkoma wydaniami użytkownik wybiera wydanie przed pokazaniem jego figurek.
- Globalna wyszukiwarka w nagłówku zawsze przeszukuje katalog po zatwierdzeniu zapytania. Lokalny filtr kolekcji jest oddzielny.
- Wyniki katalogu tworzą neutralną galerię zdjęć dostawcy, z bocznym panelem szczegółów, powiększeniem i porównaniem do trzech wariantów. Wybrany wariant można dodać do kolekcji lub wishlisty; pozostałe wyniki nie trafiają do bazy.
- Własne zdjęcia JPEG/PNG/WebP dla posiadanych figurek z miniaturami WebP. Własne zdjęcie ma pierwszeństwo, a fotografia oryginału przy replice jest oznaczona jako referencyjna.
- Wishlista: galeria ze zdjęciami katalogowymi, filtr i sortowanie, panel boczny, ręczne dodanie i edycja ilości, priorytetu, ceny docelowej za sztukę, preferowanego pochodzenia i notatki; częściowe lub pełne przeniesienie do kolekcji z możliwością cofnięcia transferu przez 5 minut.
- Import zestawów LEGO Builder JSON, CSV lub listy numerów z podglądem i pobieraniem katalogowych figurek. Zestawy są dostępne z menu Dodaj i Ustawień. Dla niejednoznacznego numeru można wybrać kilka wariantów; wpisy „Complete - All Sets” są wykluczone. Po pobraniu składów można zatwierdzić zbiorczy import figurek do fizycznej kolekcji i cofnąć całą operację przez pięć minut, dopóki dodane partie nie zostaną zmienione. Rozliczenie zapamiętuje dodanie, powiązanie istniejącej partii i pominięcie, więc identyczny ponowny import nie tworzy duplikatów.
- Lokalny filtr kolekcji po nazwie, motywie, pochodzeniu, stanie i kompletności; sortowanie, paginacja i wirtualizacja wierszy galerii.
- Trwałe dane SQLite, migracja Alembic, zapamiętywanie języka.
- Idempotentny zapis i podstawowa ochrona lokalnego API przed żądaniami z obcych stron.
- Snapshot SQLite oraz pełny backup bazy i własnych zdjęć z manifestem i kontrolą sum.

FigDex ma być wizualną biblioteką. Użytkownik identyfikuje fizyczną figurkę sam, porównując ją ze zdjęciami katalogowymi. Nie ma automatycznego rozpoznawania zdjęć. Zdjęcia Rebrickable są wyświetlane bez trwałego kopiowania; warunki przechowywania i przetwarzania obrazów wymagają dalszej weryfikacji. Kompletowanie, pełny lokalny indeks katalogowy oraz wyceny rynkowe nie są jeszcze gotowe. Wyszukiwanie lokalne jest na razie prostym dopasowaniem nazwy.

## Uruchomienie lokalne bez Dockera

Wymagania: Python 3.13, uv, Node.js 22.12+ (sprawdzone na 24.22). Zależności są przypięte w `backend/uv.lock` i `frontend/package-lock.json`.

Terminal 1, z katalogu projektu:

```powershell
cd backend
uv sync --locked --python 3.13
.\.venv\Scripts\python.exe -m app.devserver
```

Terminal 2, z katalogu projektu:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Otwórz http://127.0.0.1:5173. Backend nasłuchuje na `127.0.0.1:8000`; frontend przekazuje `/api` do backendu. Oba procesy zatrzymasz przez Ctrl+C w ich terminalach. Na Linux/macOS użyj `.venv/bin/python` i `npm`.

W tym workspace środowiska są już zainstalowane. Możesz pominąć `uv sync` i `npm ci`. Lokalny interpreter pomocniczy znajduje się w ignorowanym `.tools/python/`.

Backend developerski stosuje migracje przed uruchomieniem. Bezpośrednie `uvicorn app.main:app` wymaga wcześniejszego `python -m app.main`. Domyślna baza to `data/collection.sqlite` w katalogu projektu, gdy backend uruchamiany jest z `backend/`. Zmienna `FIGDEX_DATA_DIR` pozwala wskazać inny katalog. Dane, backupy, sekrety i dokumentacja `Docs/` są celowo ignorowane przez Git.

## Docker Compose

Własny klucz Rebrickable wpisz w lokalnym, ignorowanym przez Git `.env` jako `FIGDEX_REBRICKABLE_API_KEY=...` (szablon `.env.example`) i uruchom ponownie kontenery przez `docker compose up -d --build`. Klucz trafia tylko do backendu. Jedno świadome live wyszukiwanie `Jay` po skonfigurowaniu klucza zwróciło 90 wyników i stronę 48; nie weryfikuje to innych trybów, praw do zdjęć ani retencji. Lokalna kolekcja działa bez klucza. Katalog wywołuje API po kliknięciu, nie pobiera masowo danych ani zdjęć. Wyniki nie zapisują się automatycznie w kolekcji.

```powershell
docker compose up -d --build
```

Adres: http://127.0.0.1:8080. Jedyny publikowany port jest przypięty do loopback. Backend nie publikuje portu, baza trafia do trwałego volume `figdex_data`. Port można zmienić przez `FIGDEX_PORT` w `.env` według `.env.example`.

Zatrzymanie: `docker compose stop`. Nie usuwaj volume przy zwykłej aktualizacji. Przed aktualizacją wykonaj snapshot; dopiero potem przebuduj i uruchom kontenery. Powrót do poprzedniego kodu musi uwzględniać kompatybilność schematu bazy.

Budowanie i uruchomienie kontenerów zostało potwierdzone po włączeniu Dockera. Backend zgłosił stan healthy, a lokalny endpoint health zwrócił HTTP 200. Dane są w trwałym volume.

## Testy

Z `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
```

Z `frontend/`:

```powershell
npm.cmd run build
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Split-Path (Get-Location)) '.cache/ms-playwright'
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

Testy E2E uruchamiają własny backend i frontend na portach 8001/5174 oraz osobną bazę w `.cache/e2e/`. Nie używają kolekcji użytkownika ani zewnętrznych API. Testy backendu używają tymczasowych baz z prawdziwymi migracjami. Testy dostawców są syntetyczne; testy live mają status **BLOCKED**.

## Snapshot i odtwarzanie

Z `backend/`, dla uruchomienia lokalnego:

```powershell
.\.venv\Scripts\python.exe -m app.backup create ../backups/collection-01.sqlite
```

Snapshot korzysta z SQLite Online Backup API, uwzględnia WAL i sprawdza integralność oraz wersję schematu. Jest kopią samej bazy. Do zabezpieczenia zdjęć własnych użyj pełnego archiwum:

```powershell
docker compose exec -T backend python -m app.backup bundle /data/figdex-complete.figback
docker compose cp backend:/data/figdex-complete.figback ./backups/figdex-complete.figback
```

Każda ścieżka archiwum musi być nowa. Pełne archiwum zawiera bazę, ustawienia i własne zdjęcia; pomija `.env` i cache. Odtwarzanie do pustego katalogu po zatrzymaniu backendu: `python -m app.backup restore-bundle ARCHIWUM --confirm-stopped`. Najpierw wykonaj kopię bieżących danych. CLI weryfikuje sumy i integralność bazy, ale nie zatrzymuje backendu samodzielnie.

Odtwarzanie: zatrzymaj backend, zachowaj dotychczasowy katalog danych w bezpiecznym miejscu, ustaw **nowy, pusty** katalog docelowy i wykonaj:

```powershell
$env:FIGDEX_DATA_DIR = '../data-restored'
.\.venv\Scripts\python.exe -m app.backup restore ../backups/collection-01.sqlite --confirm-stopped
```

Uruchom backend z tym samym `FIGDEX_DATA_DIR`. Odtwarzanie odmawia nadpisania istniejącej bazy. CLI nie wykrywa samodzielnie działającego backendu; zatrzymanie procesu jest warunkiem operacji.

## Dokumentacja i dalsza praca

Lokalna dokumentacja projektowa jest w celowo ignorowanym katalogu `Docs/`. Przed kolejnym etapem przeczytaj `AGENTS.md`, `Docs/AGENTS.md`, `Docs/DECISIONS.md` i odpowiednie wymagania; śledź aktualną kolejność na początku `Docs/12_ROADMAP.md`. Bieżące ustalenia integracyjne zapisano w `Docs/16_INTEGRATION_SPIKE.md`.

Następny etap: szerszy indeks katalogowy, filtry, kompletowanie i weryfikacja warunków zdjęć. Pełny zakres produktu pozostaje w dokumentacji.
