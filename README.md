# FigDex

Prywatna, lokalna biblioteka minifigurek. Jeden użytkownik, ciemny motyw, interfejs PL/EN, bez logowania. Projekt jest na początku implementacji.

## Co już działa

- Pulpit z liczbą egzemplarzy, wariantów i grup wariant + pochodzenie.
- Ręczne dodawanie figurek: nazwa, motyw, ilość, pochodzenie, stan, kompletność i notatka.
- Dodawanie kolejnych partii z kafelka. Oryginał i replika jednego wariantu mają osobne kafelki; ilości są sumowane.
- Szczegóły partii: edycja całej partii albo pojedynczego egzemplarza (rozdzielenie), usuwanie po potwierdzeniu i cofnięcie przez 5 minut.
- Ulubione dla pary wariant + pochodzenie: serce na kafelku i osobny widok. Usunięcie ostatniej partii usuwa oznaczenie, cofnięcie je przywraca.
- Katalog Rebrickable: wyszukiwanie na żądanie po nazwie i figurkach zestawu z pełnym numerem; wymaga własnego klucza API.
- Pole wyszukiwania katalogowego jest na pulpicie, nad statystykami; osobna zakładka Katalog pozostaje dostępna.
- Wishlista: ręczne dodanie i edycja ilości, priorytetu, ceny docelowej za sztukę, preferowanego pochodzenia i notatki; usunięcie oraz częściowe lub pełne przeniesienie do kolekcji z ceną zakupu za sztukę i możliwością cofnięcia transferu przez 5 minut.
- Lokalna wyszukiwarka po nazwie, paginacja i wirtualizacja wierszy galerii.
- Trwałe dane SQLite, migracja Alembic, zapamiętywanie języka.
- Idempotentny zapis i podstawowa ochrona lokalnego API przed żądaniami z obcych stron.
- Snapshot i odtwarzanie obecnej bazy przez CLI.

Nie ma jeszcze zdjęć, kompletowania ani wycen rynkowych w aplikacji. Cofnięcie transferu jest odrzucane, gdy powiązana partia lub wpis wishlisty zostały później zmienione. Ceny wpisywane ręcznie są w PLN; brak ceny pozostaje pusty, a zero oznacza bezpłatny zakup. Katalog bez klucza pokazuje instrukcję konfiguracji. Fixture dostawców służą wyłącznie testom i nie są ładowane do kolekcji. Wyszukiwanie lokalne jest na razie prostym dopasowaniem nazwy; FTS, polska normalizacja i ranking należą do kolejnych etapów.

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

Backend developerski stosuje migracje przed uruchomieniem. Bezpośrednie `uvicorn app.main:app` wymaga wcześniejszego `python -m app.main`. Domyślna baza to `data/collection.sqlite` w katalogu projektu, gdy backend uruchamiany jest z `backend/`. Zmienna `FIGDEX_DATA_DIR` pozwala wskazać inny katalog. Dane, backupy, sekrety i dokumentacja `Docs/` są ignorowane przez Git.

## Docker Compose

Gdy uzyskasz własny klucz Rebrickable, wpisz go w lokalnym, ignorowanym przez Git pliku `.env` jako `FIGDEX_REBRICKABLE_API_KEY=...` (przykład w `.env.example`; plik `.env` jest już przygotowany z pustą wartością). Uruchom ponownie kontenery przez `docker compose up -d --build`. Klucz trafia tylko do backendu; ustawienia pokazują, czy jest skonfigurowany, bez ujawniania jego wartości. Bez klucza lokalna kolekcja działa normalnie. Wyszukiwanie wywołuje API dopiero po kliknięciu przycisku; nie pobiera masowo katalogu ani zdjęć. W katalogu można wyszukać nazwę figurki lub pełny numer zestawu, np. `70614-1`. Wyniki nie zapisują się automatycznie w kolekcji. Dostęp live nie był testowany na koncie użytkownika.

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

Snapshot korzysta z SQLite Online Backup API, uwzględnia WAL i sprawdza integralność oraz wersję schematu. Nie nadpisuje istniejącego pliku. Jest kopią obecnej bazy; gdy pojawią się zdjęcia, trzeba rozszerzyć format kopii o media i manifest.

Odtwarzanie: zatrzymaj backend, zachowaj dotychczasowy katalog danych w bezpiecznym miejscu, ustaw **nowy, pusty** katalog docelowy i wykonaj:

```powershell
$env:FIGDEX_DATA_DIR = '../data-restored'
.\.venv\Scripts\python.exe -m app.backup restore ../backups/collection-01.sqlite --confirm-stopped
```

Uruchom backend z tym samym `FIGDEX_DATA_DIR`. Odtwarzanie odmawia nadpisania istniejącej bazy. CLI nie wykrywa samodzielnie działającego backendu; zatrzymanie procesu jest warunkiem operacji. Backup kontenerowego volume nie ma jeszcze gotowej procedury eksportu w tym etapie.

## Dokumentacja i dalsza praca

Lokalna dokumentacja projektowa jest w ignorowanym `Docs/`. Przed kolejnym etapem przeczytaj `Docs/AGENTS.md`, `Docs/DECISIONS.md` i odpowiednie wymagania; śledź kolejność w `Docs/12_ROADMAP.md`. Bieżące ustalenia integracyjne zapisano w `Docs/16_INTEGRATION_SPIKE.md`.

Następny etap: własne zdjęcia oraz dalsza weryfikacja dostawców. Pełny zakres produktu pozostaje w dokumentacji; ten etap nie zamyka MVP.
