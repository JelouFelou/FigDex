# FigDex — zasady pracy w repozytorium

Najwyższy priorytet wymagań produktowych ma `Docs/FINAL_VISION.md` (grudzień 2026). Dokumenty w `Docs/` opisujące wcześniejszą koncepcję wymagają uzgodnienia z tą specyfikacją. Stan wykonania i luki zapisano w `Docs/IMPLEMENTATION_STATUS.md`. Zasady kontroli Git przekazane przez użytkownika pozostają obowiązujące.

- Przed zmianami czytaj `README.md`, `Docs/AGENTS.md`, `Docs/DECISIONS.md` i dokumenty dotyczące zadania. Zachowuj dane, migracje, działające funkcje i testy.
- Implementuj etapami według `Docs/12_ROADMAP.md`; po każdym etapie uruchamiaj testy i zapisuj faktyczne ograniczenia. Wynik fixture nie oznacza działającej integracji live.
- Zdjęcia własne są trwałymi danymi użytkownika. Zdjęcia katalogowe wymagają weryfikacji warunków źródła. Nie implementuj automatycznego rozpoznawania zdjęć ani wysyłania fotografii do zewnętrznych usług.
- Klucze API pozostają wyłącznie w backendzie, poza repozytorium i logami. Dostęp aplikacji pozostaje lokalny.
- `Docs/` jest celowo ignorowaną dokumentacją projektową. Nie zmieniaj tej decyzji bez nowego polecenia użytkownika.
- Obowiązują zasady Git przekazane przez użytkownika: każda operacja zmieniająca stan repozytorium wymaga oddzielnego potwierdzenia po pokazaniu dokładnego polecenia. Nie dodawaj, nie commituj i nie wypychaj zmian automatycznie.
