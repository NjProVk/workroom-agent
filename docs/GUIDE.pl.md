# Workroom Agent — szczegółowy przewodnik

Krótki opis, instalację i pierwszy start znajdziesz w [README](../README.md). Tutaj funkcje są opisane według rozdziałów.

Lokalna aplikacja komputerowa w Pythonie dla istniejącego silnika `agent_sim`. Ma jasny i ciemny motyw, pasek boczny z obszarami roboczymi i czatami oraz obszar pracy z kartami. Korzystasz z własnego silnika, modeli i API.

Interfejs używa projektu konsolowego bezpośrednio. Nie zawiera kopii logiki agenta i nie zmienia jego `config.ini`, `mcp_servers.json`, `.runtime_project` ani kodu źródłowego.

![Główny ekran Workroom Agent](screenshots/home.png)

## Uruchamianie

Wydaną wersję uruchomisz tak jak każdą inną aplikację. W Windows uruchom ją z menu Start lub za pomocą `Workroom Agent.exe`, a w macOS z folderu Aplikacje. W systemie Linux uruchom plik AppImage lub `./workroom-agent`. Informację, który plik pobrać dla swojego systemu, znajdziesz w [README](../README.md#download).

Jeśli masz klon repozytorium, uruchom raz **`setup.bat`** (w systemach macOS i Linux `./setup.sh`), a potem **`start.bat`** (`./start.sh`). Silnik znajduje się w folderze `agent_sim` w tym repozytorium, więc nie musisz pobierać niczego więcej. W Windows aplikacja otwiera się w jednym oknie bez konsoli przez `pythonw.exe`. Okno `start.bat` mignie i się zamknie. Opcja **Ustawienia → O aplikacji → Utwórz skrót** tworzy skróty na pulpicie i w menu Start, które otwierają okno aplikacji bezpośrednio. Gdy aplikacja działa bez konsoli, wszystkie dane wyjściowe trafiają do `agent-sim.log` w folderze danych. Jeśli aplikacja nie wystartuje, przyczyna pojawi się w oknie komunikatu i w `agent-sim-start-error.log` obok `main.py`. Aby widzieć dane wyjściowe na bieżąco, uruchom aplikację za pomocą **`start-console.bat`**.

Możesz też uruchomić aplikację z PowerShella w folderze repozytorium.

```powershell
.\.venv\Scripts\python.exe main.py
```

Przy uruchamianiu możesz wskazać inny silnik lub projekt.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` pozwala wybrać osobny folder danych, na przykład dla niezależnego profilu testowego.

## Pierwsza sesja

1. W **Ustawienia → Połączenie** sprawdź adres serwera i wybierz model: kliknięcie pola pobiera listę z serwera. „Sprawdź połączenie” wypróbowuje to, co tam wpisano, bez zapisywania. Przy pierwszym starcie interfejs odczytuje te dane z `agent_sim/config.ini` i `AGENT_SIM_*`.
2. Utwórz obszar roboczy przyciskiem folderu na pasku bocznym lub wybierz folder pod polem wiadomości.
3. Wybierz model i tryb uprawnień, opisz zadanie i naciśnij Enter.
4. Prośby o zgodę na użycie narzędzi oraz pytania agenta pojawiają się tuż nad polem wiadomości.
5. Przycisk panelu po prawej otwiera zmiany sesji i Git, pliki, statystyki, podagentów i wbudowaną przeglądarkę MCP.

## Obszary robocze

Obszar roboczy ma nazwę, jeden lub kilka folderów oraz własne czaty. Pasek boczny pokazuje je jako drzewo. Strzałka zwija obszar, `+` otwiera w nim nowy czat, a prawy przycisk myszy lub `⋯` otwiera opcje edycji i usunięcia.

Pierwszy folder jest główny i w nim zaczyna się nowy czat. Inny folder wybierz pod polem wiadomości. Agent ma dostęp do wszystkich folderów obszaru. Silnik dodaje je jako foldery robocze i wymienia w kontekście. Usunięcie obszaru pozostawia jego czaty i foldery na dysku. Czaty bez obszaru są w „Ostatnich sesjach”. Aby przenieść czat, użyj jego menu.

W projekcie git nowe czaty mogą pracować na własnej gałęzi (**Ustawienia → Agent → Gdzie pracują nowe czaty w projekcie git**). Możesz wybrać osobną gałąź dla każdego czatu lub wspólną gałąź dla czatów jednego obszaru roboczego. Gałąź ma osobny folder (git worktree w folderze danych aplikacji), więc równoległe czaty nie mieszają swoich zmian, a kopia robocza projektu pozostaje taka, jaką ją zostawiłeś. W tym folderze nie ma plików ignorowanych przez git, takich jak zależności i `.env`. Nagłówek czatu pokazuje gałąź, a z menu czatu możesz scalić ją z projektem lub usunąć wraz z folderem. Jeśli dojdzie do konfliktu scalania, projekt pozostaje w poprzednim stanie. Schematy i webhooki mają ten sam przełącznik dla każdego przebiegu.

## Importowanie sesji z konsoli

**Importuj sesję** pokazuje sesje wersji konsolowej z wyszukiwaniem. Nie trzeba odnajdywać ich ręcznie. **Wybierz plik…** przyjmuje `conversation.json`, `history.jsonl`, zrzut `/dump` i eksport z aplikacji Desktop.

Import czyta dziennik kroków `history.jsonl`, ponieważ `conversation.json` zawiera tylko skompaktowaną pamięć, z jedną wiadomością użytkownika i jedną połączoną odpowiedzią na turę. Przywracane są rozumowanie, tekst między krokami, wywołania narzędzi z pełnymi argumentami i wynikami, błędy, tokeny i czas pracy. Bloki grupują się jak w nowym czacie. Przy zrzucie `/dump` program automatycznie szuka dziennika w archiwum silnika.

Tury odtworzone z wcześniejszej sesji są pobierane z migawki i dziennika `working_memory`. CLI skraca tam wyniki do 8000 znaków i łączy rozumowanie z danej tury. Wstawki techniczne, takie jak `[RESTORED HISTORICAL SESSIONS…]`, są ukryte w wiadomościach użytkownika, ale model wciąż je otrzymuje.

Po imporcie możesz kontynuować czat. Aby zaktualizować sesje zaimportowane starszą wersją aplikacji, zaimportuj je ponownie.

## Praca na czacie

- **Edycja i usuwanie.** Wskaż wiadomość, aby zobaczyć przyciski. Te same działania są w menu pod prawym przyciskiem. Po edycji kontekst kolejnej tury powstaje z widocznej historii.
- **Wyślij ponownie.** Przycisk w edytorze własnej wiadomości usuwa wszystko po niej i uruchamia turę od nowa.
- **Kontynuuj generowanie.** Przycisk pojawia się przy przerwanej odpowiedzi, na przykład po utracie połączenia. Odpowiedź jest kontynuowana w tej samej wiadomości i zachowuje już otrzymany fragment.
- **Kod.** Bloki kodu mają przycisk kopiowania. Bloki `svg` i `html` można wyświetlić po renderowaniu.
- **Obrazy.** Wklej obraz skrótem Ctrl+V lub przeciągnij go do okna. Możesz dodać do sześciu plików PNG, JPEG, GIF lub WebP. Duże obrazy są pomniejszane do 2048 px. Plik zapisuje się w folderze sesji, agent ogląda go przez `view_image`, a czat pokazuje miniaturę. Jeśli „Wizja” była wyłączona, włączy się automatycznie.
- **Przeciąganie plików.** Przeciągnij dowolny plik do okna lub wklej go przez Ctrl+V. Możesz dodać do ośmiu plików po 20 MB, z dowolnego folderu, także na czacie działającym w folderze tymczasowym. Strona czyta plik, a aplikacja umieszcza kopię w folderze czatu (`runtime/<id>/core/attachments`). Oryginał pozostaje na miejscu. Plik tekstowy do 200 000 znaków trafia do wiadomości w całości. Dla większego lub binarnego pliku wiadomość zawiera ścieżkę do kopii, którą agent otwiera narzędziami. Przycisk „+” dołącza pliki projektu i robi zrzut ekranu.
- **Nowy czat od tego miejsca.** Użyj przycisku rozgałęzienia przy wiadomości lub pozycji w menu kontekstowym. Od odpowiedzi otrzymujesz nowy czat z całą historią do tej odpowiedzi włącznie. Od własnej wiadomości otrzymujesz wcześniejszą historię, a sama wiadomość trafia do pola edycji do zmiany i wysłania. Gałąź od ostatniej odpowiedzi dostaje dotychczasową pamięć silnika. Gałąź od wcześniejszej wiadomości odbudowuje ją z widocznej historii. Pełne wyniki narzędzi są kopiowane. Pierwotny czat pozostaje, a nowy otrzymuje nazwę „… · gałąź”.
- **Czasy wiadomości.** Twoja wiadomość pokazuje czas wysłania. Odpowiedź pokazuje czas rozpoczęcia i trwania („14:32 · 2 min 13 s”). Wiadomości z innych dni mają datę. Czas jest widoczny w eksporcie Markdown/HTML i w wynikach wyszukiwania. Wyłącz go w **Ustawienia → Wygląd**. Wiadomości napisane przed tą wersją nie mają czasu.
- **Nazwy czatów** (**Ustawienia → Agent**, „Model nadaje nazwę czatowi”, wł.). Model pisze krótką nazwę na początku pierwszej odpowiedzi, a aplikacja usuwa ten wiersz, zanim go zobaczysz. Nie wymaga to osobnego żądania i nie narusza pamięci podręcznej serwera. Jeśli nie ma jeszcze tematu, na przykład po samym powitaniu, aplikacja prosi ponownie przy następnych wiadomościach, łącznie trzy razy. Zmiana lub ponowne wysłanie pierwszej wiadomości daje czatowi nową nazwę. Nazwa nadana przez Ciebie nigdy nie jest zastępowana.
- **Nowa odpowiedź w innym czacie.** Jeśli tura kończy się na niewidocznym czacie, obok niego na liście pojawia się kropka. Znika po otwarciu czatu. Wyłącz ją w **Ustawienia → Wygląd**.
- **Tokeny obok odpowiedzi.** Obok czasu widać, ile tokenów tura odczytała w ostatnim żądaniu do modelu i ile zapisała, przykładowo „45,2K → 830 tokenów”, wg obliczeń serwera. „≈” oznacza szacunek, gdy serwer nie podał liczby. Tokeny są też w eksporcie. Możesz je wyłączyć w tych samych ustawieniach.
- **Pamięć podręczna obok odpowiedzi** (**Ustawienia → Wygląd → Pamięć podręczna serwera**, wł.). Obok tokenów „pamięć 41K · od nowa 3,4K” pokazuje, ile serwer odczytał z pamięci podręcznej w pierwszym żądaniu tury i ile przeczytał od nowa przez całą turę. Podpowiedź rozbija wynik na żądania. Jeśli serwer odrzucił więcej niż ustalony próg zawartości pamięci po poprzednim żądaniu (domyślnie 8000 tokenów), znacznik się podświetla i wskazuje prawdopodobną przyczynę. Może to być zmiana modelu, narzędzi, promptu systemowego lub slotu, skrócenie lub edycja historii, zajęcie pamięci przez inny czat lub podagenta albo restart. Nowa zawartość (Twoja wiadomość i wyniki narzędzi) nie liczy się jako utrata. Liczby podaje serwer (`timings.cache_n`/`prompt_n` w llama.cpp i `prompt_tokens_details.cached_tokens` w serwerach zgodnych z OpenAI). Bez danych serwera znacznik się nie pojawia.
- **Prompt bez zbędnego ponownego odczytu** (**Ustawienia → Agent → Pamięć podręczna serwera**). Serwer z pamięcią podręczną (llama.cpp z jednym slotem) ponownie wykorzystuje rozmowę, dopóki początek żądania jest taki sam. Cztery przełączniki utrzymują go bez zmian lub przywracają wcześniejsze zachowanie:
  - **Planuj z tym samym promptem i narzędziami** (wł.). Żądanie planowania powtarza żądanie wykonania z tym samym promptem systemowym, narzędziami i historią. Polecenie ułożenia planu trafia na koniec, za Twoją wiadomość. Wcześniej planowanie miało własny prompt i narzędzia, więc serwer czytał całą rozmowę dwa razy w każdej turze. Teraz czyta tylko nowy koniec. Reguły silnika blokują zapis podczas planowania jeszcze przed hookami i kartami. Jeśli „Odczyt podczas planowania” jest włączony, można czytać pliki. Inne czynności są niedostępne.
  - **Stała lista narzędzi** (wł., działa, gdy „Pełne schematy narzędzi” są wyłączone). Agent wywołuje narzędzia znalezione przez `tool_search` za pośrednictwem `use_tool(name, arguments)`. Lista narzędzi żądania i nazwy narzędzi odroczonych w prompcie systemowym pozostają stałe. Czat pokazuje wywołanie właściwego narzędzia. Uprawnienia i hooki używają jego nazwy.
  - **Tryb uprawnień w prompcie systemowym** (wył.). Gdy zmienia się tryb „Tylko podgląd” lub lista narzędzi wymagających zgody, agent otrzymuje je z Twoją wiadomością (`<permission_state>`). Informacja o wyłączeniu planowania dla tej tury również przychodzi z wiadomością. Wcześniej te dane trafiały do promptu systemowego, a zmiana trybu lub przełączenie „Najpierw plan” powodowały przeczytanie wszystkiego od nowa.
  - **Tytuły notatek w prompcie systemowym** (wył.). Zob. „Pamięć”.
- **Pamięć czatu na dysku serwera** (**Ustawienia → Połączenie**, wył.). Tylko dla llama.cpp uruchomionego z `--slot-save-path FOLDER`. Zanim slot zajmie podagent lub inny czat, pamięć podręczna bieżącego czatu trafia do pliku na dysku serwera (`POST /slots/<id>?action=save`, jeden plik `agentsim-<chat>.bin` na czat). Przed kolejnym żądaniem czatu pamięć jest przywracana (`action=restore`), więc serwer nie czyta rozmowy od nowa. Pamięć podagentów nie jest zapisywana. Próg zapisu to 8000 tokenów i można go zmienić. Krótką rozmowę serwer szybciej odczyta ponownie. Aplikacja śledzi właścicieli slotów w `slot-cache.json` w folderze danych, wspólnym dla wszystkich czatów. Wszystko odbywa się w jednej kolejce żądań do modelu. Slot jest znany, gdy włączono „Sloty llama.cpp” albo serwer ma jeden slot. Jeśli serwer nie obsługuje zapisu, aplikacja to zgłasza i nie pyta ponownie. Pliki leżą na serwerze i dla długich rozmów zajmują od setek MB do kilku GB. Usunięcie czatu nie usuwa jego pliku. Na osi czasu wczytanie ma pasek „Pamięć czatu z dysku serwera”, a podpowiedź znacznika pamięci pokazuje liczbę wczytanych tokenów.
- **Własny model jednym kliknięciem** (krok „Model” pierwszej konfiguracji i **Ustawienia → Serwery modeli**). Aplikacja sprawdza kartę graficzną, pamięć i dyski i proponuje silnik, model oraz folder; „Pobierz i uruchom” robi resztę. Silnik jest wypróbowywany przed pobraniem modelu, więc wersja, która tu nie działa, kosztuje niewiele i proponowana jest inna. Pobieranie trwa dalej po przerwie, pauzie lub zamknięciu aplikacji, a każdy plik jest porównywany z jego SHA-256. Potem model jest uruchamiany, proszony o odpowiedź i wywołanie narzędzia, i wybierany dla nowych czatów. „Zmień” otwiera silnik (llama.cpp, KoboldCpp, Ollama, program, który masz, albo archiwum pod podanym adresem), jego wersję i odmianę, model, foldery i źródła (lustro Hugging Face, własną listę modeli, klucz). Oprócz proponowanych modeli można tam znaleźć dowolny model GGUF z Hugging Face po nazwie lub adresie: pobierane są tylko pliki wybranej odmiany, razem z jej tablicą n-gramów, gdy odmiana jest bez niej. Jeśli coś się nie uda, karta mówi dlaczego i co robić dalej. To, co pobrano, jest niżej na tej samej stronie: zaktualizuj silnik lub wróć do poprzedniej wersji, usuń albo przenieś foldery. LM Studio i Strata instaluje się z ich własnych stron.
- **Serwery modeli uruchamiane przez aplikację** (**Ustawienia → Serwery modeli**). Profil uruchamia serwer na tym komputerze: aplikacja wykonuje jego polecenie, pokazuje, czy serwer odpowiada, przechowuje jego wyjście i zatrzymuje go przy zamknięciu, chyba że profil każe go zostawić; profil może też startować razem z aplikacją. Dla llama.cpp, Strata, Ollama, LM Studio, KoboldCpp i vLLM wybierasz gotowe ustawienie (jeden czat z całym kontekstem, kilka czatów i podagenci, mało pamięci wideo, tylko procesor), program, model i kontekst, a aplikacja pisze polecenie i pokazuje je tak, jak zostanie uruchomione; „Napiszę polecenie samodzielnie” oddaje je Tobie, dla innego silnika lub innej wersji. Program i modele są wyszukiwane na tym komputerze: tam, gdzie wskazuje profil, w PATH i tam, gdzie umieszczają je instalatory; model wybierasz potem z listy: modele samej Strata według rodziny i wersji, modele Ollama, pliki GGUF z LM Studio, Hugging Face, pamięci podręcznej llama.cpp i folderów, których profile już używają, oraz modele Hugging Face dla vLLM. Większość modeli, które widzą obrazy, trzyma tę część w osobnym pliku `mmproj`: aplikacja znajduje go obok modelu i mówi, gdy go brakuje. „Użyj do czatów” wpisuje adres profilu w **Ustawienia → Połączenie**. Profile zostają na tym komputerze i nigdy nie trafiają do pliku ustawień.
- **Odpowiedz ponownie.** Przycisk przy ostatniej odpowiedzi tworzy ją na nowo z tego samego żądania. Poprzednia jest zachowana jako wariant (**Ustawienia → Wygląd**, „Zachowuj poprzednie odpowiedzi”, wł.). Użyj ‹ 2/3 › do przewijania wariantów. Czat zaczyna od pokazanego wariantu i odbudowuje dla niego pamięć silnika. Edycje plików z wcześniejszych wariantów pozostają.
- **Wizualizacje w odpowiedziach** (**Ustawienia → Agent**, wł.). Agent może narysować makietę, diagram lub mały wykres albo pokazać opcje obok siebie, bezpośrednio w odpowiedzi i w kolorach Twojego motywu. Przyciski wizualizacji wstawiają odpowiedź do pola wiadomości po wpisanym już tekście. Ty ją wysyłasz. Wizualizacja działa w piaskownicy i nie ma dostępu do aplikacji ani do internetu. Przycisk z ikoną oka przełącza na widok kodu wizualizacji. Do każdego żądania dochodzi z tego powodu około 130 tokenów. Reguły rysowania są wysyłane tylko wtedy, gdy agent rysuje.
- **Multimedia w odpowiedziach** (**Ustawienia → Wygląd**, włączone). Gdy agent wskazuje w odpowiedzi obraz, GIF, wideo lub dźwięk (`![co pokazuje](ścieżka)`), czat pokazuje plik w tym miejscu. Ścieżka jest bezwzględna albo względna wobec projektu. Po najechaniu na obraz pojawia się lupa; kliknięcie otwiera go na środku okna, a kliknięcie tam, w obraz lub obok niego, albo Esc go zamyka. Przycisk nad obrazem większym niż okno pokazuje go w pełnym rozmiarze. Przy wyłączonej opcji „Odtwarzaj GIF-y w czacie” GIF stoi na pierwszej klatce, dopóki go nie otworzysz. Pliku z sieci strona w ogóle nie ładuje: pobiera go aplikacja, domyślnie dopiero po Twoim kliknięciu, bo adres napisany przez model może zawierać dane, które podstępem skłoniono go ujawnić. „Multimedia z sieci” zmienia to na zawsze albo nigdy. Plik jest rozpoznawany po zawartości, a nie po nazwie, więc pokazywane są tylko prawdziwe multimedia.
- **Lista zadań agenta** nad polem wiadomości pokazuje ostatni zapis przez `todo_write`: pierścień postępu, bieżące zadanie i znaczniki ukończenia. Listę można zwinąć. Jest widoczna, dopóki pozostało zadanie do wykonania. Wyłącz ją w tych samych ustawieniach.
- **Konspekt długiego czatu.** Pasek po prawej pojawia się od sześciu wiadomości. Pokazuje Twoje prośby, błędy, zakładki, cele i ramkę widocznej części. Kliknij, aby przejść do wiadomości. Wyłącz go w tych samych ustawieniach.
- **Dwa czaty obok siebie** (tamże, szerokość 520 px). Kliknij czat na liście prawym przyciskiem i wybierz „Otwórz obok”. Po prawej otwiera się aktywny czat, w którym można pisać we własnym polu i zatrzymywać pracę. „Ustaw jako główny czat” zamienia czaty miejscami. Użyj menu kontekstowego karty podagenta, aby otworzyć ją obok czatu.
- **„Zapytaj o to”.** Zaznacz fragment wiadomości. Pojawi się nad nim przycisk. Kliknij, aby dodać zaznaczenie do pola wiadomości w formie cytatu (`> …`). Wyłącz w **Ustawienia → Wygląd → Na czacie**.
- **Ścieżki plików są linkami.** Ścieżka w `kodzie` (`src/app.py`, `src/app.py:42`, `.env`) lub względny link w odpowiedzi otwiera plik w panelu bocznym na wybranej linii. Jeśli czat zmienił ten plik, jego zmiany otworzą się w karcie „Zmiany”. `console.log` i `process.env` nie są linkami. Wyłącz w tych samych ustawieniach.
- **Skróty na czacie.** `Alt+↑` i `Alt+↓` przechodzą do poprzedniej lub następnej wiadomości, a `Ctrl+Tab` i `Ctrl+Shift+Tab` do kart nad czatem. Zmień je w **Ustawienia → Skróty klawiszowe** lub wyłącz w **Wygląd → Na czacie**.
- **Kolejność kart nad czatem.** Przeciągnij kartę na inną pozycję w jej grupie: przy krawędzi, wśród przypiętych lub pozostałych. Kolejność jest zapamiętywana. Wyłącz ją tamże.
- **Wprowadzanie głosowe** (**Ustawienia → Głos**, wył.). Kliknij mikrofon przy polu wiadomości i mów. Czas nagrania pojawia się nad przyciskiem. Kliknij ponownie, aby wstawić rozpoznany tekst, lub naciśnij `Esc`, aby anulować. Nagranie (WAV, 16 kHz, mono) trafia tylko do serwera rozpoznawania z ustawień: whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, adres `http://127.0.0.1:8178/inference`) lub zgodnego z OpenAI (`…/v1/audio/transcriptions`, np. faster-whisper-server, speaches lub LocalAI). Aplikacja pomija rozpoznawanie przeglądarki, ponieważ Edge wysyła dźwięk do chmury Microsoft. Zwykły adres wpisuje się sam, gdy wybierzesz program, a „Wypróbuj mikrofon” sprawdza wszystko przed zapisaniem. Rozpoznany tekst można wysłać od razu.
- **Czytanie odpowiedzi na głos** (**Ustawienia → Głos**, wył.). Przycisk pod odpowiedzią ją czyta, a ponowne naciśnięcie zatrzymuje; kod, linki i tabele są pomijane. Głosy systemowe mówią na tym komputerze bez serwera, a głosy online przeglądarki nie są używane. Możesz też podać serwer mowy z adresem w stylu OpenAI (`…/v1/audio/speech`, np. Kokoro-FastAPI, openedai-speech lub LocalAI): tekst trafia tylko tam, po kawałku. „Posłuchaj głosu” pozwala najpierw go usłyszeć. Każdą nową odpowiedź można czytać od razu.
- **Zakładki.** Przycisk zakładki przy wiadomości lub w jej menu oznacza ją paskiem po lewej. Przycisk zakładki w nagłówku pokazuje zakładki czatu, a „Zakładki” na dole paska bocznego pokazują zakładki wszystkich czatów. Kliknij zakładkę, aby otworzyć daną wiadomość.
- **Paleta poleceń** (`Ctrl+Shift+P`). Wyszukaj dowolne działanie (nowy czat, wyszukiwanie, planowanie, tryb uprawnień, zmiana modelu, eksport, archiwum, skrócenie kontekstu, kosz, pamięć i inne) lub ustawienie. Strzałki wybierają, Enter uruchamia. Ustawienie otwiera się w swojej karcie i jest podświetlone.
- **Skróty klawiszowe** (`F1`). Wszystkie skróty na jednej stronie. Skróty palety i ściągi zmienisz w **Ustawienia → Skróty klawiszowe**. F1–F12 można używać bez Ctrl.
- **Strzałka w górę.** W pustym polu wiadomości przywołuje wcześniejsze wiadomości czatu od najnowszej do najstarszej. ↓ wraca w odwrotnej kolejności, jak w terminalu. Wpisany tekst pozostaje. Wyłącz w **Ustawienia → Ogólne**.
- **Zatrzymaj rozumowanie.** Podczas rozumowania modelu pod polem wiadomości pojawia się ten przycisk. Karta podagenta ma własny przycisk, działający tylko na niego. Przyciski nie wpływają na rozumowanie drugiego agenta. Strumień odpowiedzi się urywa, tura trwa dalej, a dotychczasowe rozumowanie pozostaje w czacie. Sposób kontynuacji wybierz w **Ustawienia → Agent → Zatrzymywanie rozumowania**:
  - **Automatycznie** (domyślnie). Wybiera „Dokończ rozumowanie”, jeśli rozumowanie jest częścią odpowiedzi wewnątrz `<think>` (llama.cpp), a w pozostałych przypadkach „Wyślij wiadomość do modelu”.
  - **Dokończ rozumowanie.** Ta sama odpowiedź wraca do modelu z zamkniętym rozumowaniem i ostatnim zdaniem w jego imieniu („Użytkownik zatrzymał moje rozumowanie…”). Model kontynuuje odpowiedź lub wywołuje narzędzie. Serwer ma już całość w pamięci podręcznej i niczego nie czyta ponownie. Wymagany jest serwer, który umie kontynuować ostatnią wiadomość modelu. llama.cpp może to zrobić, o ile nie uruchomiono go z `--no-prefill-assistant`.
  - **Wyślij wiadomość do modelu.** Na końcu rozmowy pojawia się wiadomość z dotychczasowym rozumowaniem i prośbą o natychmiastowe działanie. Tekst zmienisz w ustawieniach. `{reasoning}` jest miejscem na rozumowanie. Wcześniejsza rozmowa pozostaje w pamięci podręcznej.
  - **Wyłącz rozumowanie.** Jak wcześniej, dodaje wiadomość i wyłącza rozumowanie. Serwery, które umieszczają poziom rozumowania na początku promptu (Strata, gpt-oss), ponownie odczytują przez to cały kontekst. Pierwsze trzy sposoby nie zmieniają ustawień żądania.
- **Podsesje.** Agent może uruchomić osobną sesję przez `start_session`, jakby prosił współpracownika o pomoc. Sam opisuje zadanie. Domyślny folder jest taki jak w czacie lub należy do obszaru roboczego. Uruchomienie wymaga zgody jak inne działania. Na liście nowa sesja ma ikonę ↳. Przy wywołaniu otwiera ją przycisk „Otwórz sesję”. `session_status` pokazuje agentowi jej stan i ostatnią odpowiedź.
- **Podagenci w tle** (**Ustawienia → Podagenci**, „Zezwól na podagentów w tle”, wł.). Po wyłączeniu `delegate_task` i `continue_subagent` nie mają parametru `background`. Główny agent zawsze czeka na wynik podagenta, nawet jeśli jego definicja przewiduje tło. Dwa żądania do lokalnego modelu z jednym slotem i tak idą po kolei. Żądania do innych modeli (`call_model`) nadal idą do własnych serwerów.
- **Konsola czatu** (**Ustawienia → Konsola**, wł.). Przycisk w górnym pasku (lub ``Ctrl+` ``) otwiera kartę „Konsola”. Działająca w niej powłoka czatu (PowerShell na Windows, inaczej pwsh lub bash) zachowuje folder, zmienne i aktywowane środowisko między poleceniami. `Enter` uruchamia polecenie, `Shift+Enter` dodaje wiersz, `↑`/`↓` przywołują stare polecenia, `Ctrl+C` zatrzymuje działanie (powłoka uruchamia się ponownie w tym samym folderze), a `Ctrl+L` czyści konsolę. W trakcie polecenia wpisana linia trafia na jego wejście, na przykład jako odpowiedź dla programu. Agent:
  - wraz z następną wiadomością widzi polecenia uruchomione od poprzedniej wiadomości i ich wyniki (`<terminal_activity>`, do 6000 znaków, najnowsze polecenia na początku). Można to wyłączyć.
  - sam uruchamia polecenia przez `terminal_run`. Każde wymaga zgody, jak `run_command`. Jego polecenia mają etykietę „agent”, a karta pojawia się bez przejmowania fokusu. Polecenie może działać najwyżej 600 sekund, po czym konsola się restartuje.
  - czyta całą konsolę przez `terminal_read`.
  Konsola działa też w nowym czacie przed pierwszą wiadomością. Otwiera się w wybranym folderze. Pierwsza wiadomość przypisuje ją do nowego czatu i przekazuje agentowi polecenia wykonane do tej pory. Narzędzia konsoli agenta można wyłączyć osobno („Agent może pracować w konsoli”). Zatrzymanie tury zatrzymuje też jego polecenie w konsoli. Usunięcie czatu zamyka jego konsolę.
- **Prawy przycisk.** W polach tekstowych można wycinać, kopiować, wklejać i zaznaczać wszystko. Zaznaczony tekst można skopiować.
- **Podagenci.** Każdy ma kartę obok **Kod**. Zamknij ją krzyżykiem i przywróć z paska nad czatem. Podczas wywołania narzędzia w nagłówku karty jest „Zatrzymaj bieżące narzędzie: nazwa”. Przycisk zatrzymuje tylko to wywołanie. Podaj przyczynę, jeśli chcesz. Podagent otrzyma ją jako wynik wywołania i będzie kontynuował bez narzędzia. „Anuluj” zatrzymuje całego podagenta. „Odpowiedz teraz” prosi subagenta o odpowiedź od razu: działające narzędzie zostaje zatrzymane, kolejne wywołania narzędzi są odrzucane, a on pisze raport z tego, co ma. Jego zadanie nie jest anulowane.
- **Pisanie do podagenta, gdy pracuje** (**Ustawienia → Podagenci**, wł.). Pod rozmową każdego podagenta pojawia się pole: w jego karcie, w panelu Podagenci i obok czatu. To, co napiszesz, czeka na koniec bieżącego kroku tego podagenta (zakończy się wywołanie narzędzia albo model skończy pisać), a potem trafia na koniec jego własnej rozmowy, tak jak wiadomość do głównego agenta wysłana w trakcie pracy; nic wcześniejszego nie jest przepisywane, więc serwer modelu zachowuje pamięć podręczną. Rozumowanie nie jest przerywane: żeby przybliżyć koniec kroku, użyj „Zatrzymaj rozumowanie” albo „Zatrzymaj narzędzie” w karcie podagenta. Podagent, który pisze już raport, dostanie wiadomość razem z tym szkicem i będzie pracować dalej, zamiast kończyć. Dopóki podagent nie ma wiadomości, stoi ona pod rozmową z przyciskiem „Zabierz”; wiadomość, której nie przeczytał (skończył, został zatrzymany albo wyczerpał czas lub wywołania modelu), zostaje tam oznaczona jako niedostarczona. Podagent, który skończył, nie przyjmuje wiadomości, a pole o tym mówi. Twoje wiadomości nie zużywają wywołań modelu podagenta. Główny agent dowiaduje się z wyniku podagenta, że do niego napisano. Działa dla podagenta, na którego agent czeka, dla działającego w tle i dla innego modelu wywołanego jako podagent; model bez narzędzi dostanie wiadomość po swojej odpowiedzi, w tej samej rozmowie. Wyłącz, jeśli model źle radzi sobie z wiadomością w środku raportu: pole zniknie.
- **Sesje.** Menu kontekstowe zawiera nazwę i opis, przypinanie, archiwum, eksport, przeniesienie do obszaru, usunięcie i „Użyj”.
- **Wiele czatów naraz.** Ctrl i kliknięcie wybierają czat, a Shift i kliknięcie zakres do ostatniego wybranego. Gdy są zaznaczone czaty, zwykłe kliknięcie też wybiera. Pasek nad listą pozwala archiwizować lub przywracać z archiwum, przypinać, przenosić do obszaru lub do Kosza (z potwierdzeniem), wybierać wszystkie widoczne czaty i anulować wybór. Wybór anulujesz też klawiszem Esc. Działające czaty nie trafiają do Kosza, o czym informuje komunikat.
- **Kosz.** Usunięta sesja z folderem silnika i szkicem trafia do Kosza. Otwórz go przyciskiem nad listą sesji i przywróć sesję jednym kliknięciem. Po 30 dniach (**Ustawienia → Ogólne**) jest usuwana na stałe. Baza czatów jest codziennie kopiowana do `backups` w folderze danych. Przechowywanych jest siedem kopii. Dla każdej z nich okno Kosza wskazuje czaty, których nie ma na liście ani w Koszu, i pozwala je przywrócić. Pamięć silnika odbudowuje się z ich wiadomości.
- **Eksport.** Wybierz Markdown do czytania lub wysłania, samodzielną stronę HTML działającą offline w każdej przeglądarce (Markdown renderują wbudowane marked i DOMPurify) albo JSON do ponownego importu. Dokument oznacza wiadomości użytkownika, agenta, wiadomości podczas pracy agenta i automatyczne. Wywołania zawierają argumenty i wyniki (długie wyniki są skracane do 20 000 znaków). Podagenci mają własną sekcję.
- **Wyszukiwanie we wszystkich czatach.** `Ctrl+K` szuka w nazwach i treści: w Twoich wiadomościach, odpowiedziach agenta, wywołaniach z argumentami i wynikami oraz rozmowach podagentów. Wszystkie słowa muszą pasować w jednym miejscu. Wielkość liter nie ma znaczenia. Kliknięcie otwiera sesję i podświetla wiadomość.
- **Filtry wyszukiwania.** Pod polem wyszukiwania (`Ctrl+K`) „Zakładki” ograniczają wyniki do oznaczonych wiadomości, a „Błędy narzędzi” do nieudanych wywołań. Są też filtry okresu (dziś, 7 dni, 30 dni) i folderu projektu. Filtry działają bez zapytania, na przykład do znalezienia wszystkich błędów z tygodnia.
- **Limit tury** (**Ustawienia → Agent**, wył.). Po ustalonym czasie (30 minut) lub liczbie wywołań narzędzi głównego agenta (100), przed następnym wywołaniem pojawia się pytanie. Wybierz „Kontynuuj”, „Zatrzymaj turę” lub „Odpowiedz teraz bez narzędzi” na karcie albo przyciskami w Telegramie. Aplikacja też wysyła powiadomienie. „Kontynuuj” przyznaje drugi taki sam limit. Własna odpowiedź tekstowa również wznawia turę, a jej słowa trafiają do agenta. Tam też ustawisz czas oczekiwania i działanie bez odpowiedzi.
- **Wykrywanie pętli** (tamże, wł.). Gdy to samo narzędzie z tymi samymi argumentami jest wywołane z rzędu, przy trzecim wywołaniu agent otrzymuje sugestię zmiany podejścia. Przy piątym tura zatrzymuje się i wyświetla pytanie. Jeśli nie odpowiesz przez pięć minut, agent dostaje wiadomość, że prawdopodobnie się zapętlił. Przestaje wywoływać narzędzia i opisuje próby oraz przyczynę zatrzymania. U podagenta ponowne wywołanie zostaje po prostu zablokowane. Liczby i czas można zmienić.
- **Cel: `/goal condition`**. Agent od razu pracuje nad warunkiem i kontynuuje turę po turze. Po każdej turze sprawdza się, czy cel został osiągnięty. Jeśli jeszcze nie, agent dowiaduje się, czego brakuje, i kontynuuje sam. Taka wiadomość nosi etykietę „Praca nad celem”. Cel osiągnięty lub nieosiągalny zostaje wyczyszczony. Czat pokazuje przyczynę, a aplikacja wysyła powiadomienie.
  - `/goal` pokazuje warunek, czas, tury, sprawdzenia i ostatni wynik. `/goal clear` (także `stop`, `off`, `reset`, `none` lub `cancel`) usuwa cel. Nowe `/goal` zastępuje poprzednie. Jest jeden cel na czat i pozostaje po restarcie aplikacji.
  - Nad polem wiadomości panel celu pokazuje warunek, stan i ostatnie sprawdzenie. Kliknij po szczegóły, wybierz ×, aby wyczyścić, lub „Kontynuuj”, aby wznowić.
  - Cel zatrzymuje się do Twojej wiadomości, gdy tura zostanie zatrzymana lub przerwana błędem, agent nie użyje narzędzi przez kilka tur z rzędu (3), zostanie osiągnięty limit tur (30, 0 oznacza brak limitu) albo sprawdzenie trzy razy nie uzyska odpowiedzi. Jeśli działają polecenia w tle lub podagenci, sprawdzenie czeka na turę, po której nic już nie działa.
  - **Kto sprawdza** (**Ustawienia → Agent → Cel**). Domyślnie model czatu otrzymuje ponownie ostatnie żądanie z tymi samymi ustawieniami i narzędziami, jego odpowiedź i pytanie o osiągnięcie celu. Odpowiedź JSON podaje stan: osiągnięty, nieosiągnięty lub nieosiągalny, i przyczynę. Serwer ze skeszowaną rozmową czyta tylko pytanie, które nie trafia do pamięci czatu. Możesz też wybrać model z „Inne modele”, aby spojrzał na sprawę świeżo. Otrzymuje rozmowę w formie tekstu.
  - Sprawdzenie widzi tylko czat i nie uruchamia poleceń, więc podaj warunek możliwy do potwierdzenia z wyników, np. „`npm test` przechodzi, pozostałe testy niezmienione”.
- **Zaplanowane zadania** (**Ustawienia → Harmonogram**). Prompt uruchamia się sam raz o wskazanej dacie i godzinie, codziennie, w wybrane dni tygodnia lub co N minut (od 5). Może otwierać nowy czat przy każdym uruchomieniu, w wybranym lub tymczasowym folderze, albo używać wybranego czatu. Jeśli ten czat jest zajęty, zadanie czeka do końca tury. Wiadomość ma etykietę „Zaplanowane: nazwa”. Widoczny czat się nie zmienia. Każde zadanie ma przełącznik, „Uruchom teraz” i czas ostatniego oraz następnego uruchomienia. Harmonogram działa przy otwartej aplikacji. Pominięte uruchomienia nie są nadrabiane. Główny przełącznik znajduje się tamże.
- **Duże wyniki narzędzi.** Wynik zbyt duży dla modelu jest zapisywany w całości do pliku w folderze czatu, a agent dostaje jego początek i ścieżkę pliku, po czym czyta resztę częściami. Przy wyłączonej automatycznej kompresji wynik dociera w całości do około 20 000 tokenów (przy mniejszym kontekście do jednej czwartej okna), z większego pokazywane jest tyle samo od początku, paczka wywołań zajmuje najwyżej połowę kontekstu, a wyniki, które nie mieszczą się w pozostałym miejscu, są pokazywane krócej. Przy włączonej kompresji wynik dłuższy niż 50 000 znaków zostawia krótki podgląd. W czacie i tak widzisz wynik w całości.
- **Co zachowuje kompresja.** Przypnij wiadomość przyciskiem pod nią lub z jej menu („Zachowaj przy kompresji”), a każde podsumowanie będzie ją niosło słowo w słowo; czat mieści do 30 przypiętych wiadomości, które razem zajmują najwyżej jedną ósmą kontekstu. W **Ustawienia → Agent** pole „Co zachować przy kompresji” to Twoje stałe wskazanie, co podsumowanie zachowuje w całości, a co skraca; `/compact` z tekstem po nim określa to dla jednej kompresji. Podsumowanie ma sekcję tropów (rzeczy zauważone, a jeszcze niesprawdzone) i wymienia pliki, w których zapisano duże wyniki. Wiadomości zastępowane przez podsumowanie są zapisywane w całości w folderze czatu (domyślnie włączone), a agent wie, gdzie ich szukać.
- **Gotowość polecenia w tle.** `run_command` przyjmuje `wait_for`, wyrażenie regularne dopasowujące tekst, który gotowy serwer wypisuje (bez rozróżniania wielkości liter, np. `Listening on|ready in`), i `wait_timeout` (domyślnie 60 sekund, najwyżej 600). Polecenie rusza w tle, a wywołanie czeka na dopasowany wiersz. Zwraca `ready: true` z wierszem i końcem wyjścia albo `ready: false` z przyczyną, jeśli polecenie wcześniej się zakończyło lub minął czas. Jeśli kończy się błędem zaraz po dopasowaniu, na przykład powłoka powtórzyła treść polecenia w błędzie, wynik też jest `ready: false`. Agent nie musi zgadywać czasu oczekiwania ani odpytywać wyjścia.
- **Polecenia w tle.** Gdy sesja ma aktywne polecenia agenta w tle, pod polem wiadomości pojawia się etykieta „w tle: N”. Otwiera listę ze stanem, czasem, kodem wyjścia, wyjściem i przyciskiem „Zatrzymaj”. Agent dowiaduje się o zatrzymaniu od razu lub z następną wiadomością. Przy zamykaniu aplikacja pyta o zgodę, jeśli działają polecenia w tle, bo zatrzymają się z silnikiem. Gdy agent w kilku słowach opisze, do czego służy polecenie („Serwer deweloperski dla witryny”), opis staje się nagłówkiem polecenia w czacie, na liście „Polecenia w tle” i na karcie zgody, a samo polecenie jest zawsze widoczne.
- **Pytanie bez odpowiedzi.** Jeśli nie odpowiesz na pytanie `ask_user` w wybranym czasie (**Ustawienia → Agent**, domyślnie 10 minut, minimum minuta lub „Czekaj na odpowiedź”), pytanie zostanie wycofane, a agent będzie pracował sam. Na końcu powie, co założył. Karta pytania odlicza czas. Nie dotyczy to zgód na działania.
- **Powiadomienia Telegram** (**Ustawienia → Powiadomienia**, domyślnie wył.). Potrzebujesz tokena własnego bota od @BotFather i identyfikatora czatu. Agent otrzymuje `send_notification` (tekst, Markdown lub HTML Telegrama, z powrotem do zwykłego tekstu w przypadku błędu składni) i instrukcję powiadamiania przed działaniem wymagającym zgody, przed pytaniem i po długim zadaniu. Podpowiedź wymienia narzędzia wymagające obecnie zgody. Jeśli agent nie wysłał zapowiedzi, aplikacja powiadamia o pojawieniu się pytania lub prośby o zgodę. Wysyła je aplikacja. Token jest szyfrowany jak klucz API i nie trafia do agenta, strony ani czatów. „Wyślij test” sprawdza ustawienie.
- **Pytania z wariantami.** `ask_user` przyjmuje `options`, od dwóch do sześciu krótkich odpowiedzi. Karta pokazuje je jako przyciski; obsługują je też klawisze 1–9, gdy kursor jest poza polem wiadomości. Można wpisać własną odpowiedź. W Telegramie przyciski są pod wiadomością. Agent dostaje wskazówkę, aby podawać warianty, gdy odpowiedź jest wyborem.
- **Odpowiedzi z Telegrama** (tamże, „Odpowiadaj agentowi z Telegrama”, wł.). Pytanie (`ask_user`) przychodzi jako wiadomość z polem odpowiedzi lub przyciskami. Odpowiedź trafia do agenta. Czat pokazuje „Odpowiedziano z Telegrama”, a telefon otrzymuje „✅ Odpowiedź wysłana agentowi”. Gdy czeka jedno pytanie, wystarczy zwykła wiadomość. `/skip` lub `-` pomijają odpowiedź, `/status` pokazuje oczekujące pytania, `/help` (i `/start`) wyświetla pomoc. Polecenia nie liczą się jako odpowiedzi. Aplikacja bierze pod uwagę tylko wiadomości z podanego czatu i tylko gdy pytanie jest otwarte. Stare wiadomości i odpowiedzi na zamknięte pytania nie trafiają do agenta. Potrzebny jest numeryczny identyfikator prywatnego czatu z botem. Bot jest odpytywany, dopóki istnieje pytanie bez odpowiedzi.
- **Zgody z Telegrama** (tamże, „Zatwierdzaj działania z Telegrama”, wł.). Prośba o zgodę zawiera „✅ Zezwól”, „❌ Odmów” i szczegóły działania (polecenie, ścieżkę lub narzędzie). Przycisk działa tylko dla własnej otwartej karty i tylko po kliknięciu przez Ciebie w prywatnym czacie z botem. Odpowiedź w aplikacji usuwa przyciski z telefonu. Stary przycisk informuje, że pytanie jest już zamknięte. Tekst nie udziela zgody. Jeśli okno jest na wierzchu, wiadomość jest wysyłana po 30 sekundach i tylko gdy jeszcze nie odpowiedziałeś.
- **Powiadomienia Windows** (**Ustawienia → Powiadomienia**, wł.). Gdy okno jest zminimalizowane lub w tle, „Gotowe: czat” pokazuje początek odpowiedzi i czas tury. „Twój agent ma pytanie” lub „Wymagana zgoda” pozostaje do zamknięcia. Kliknięcie otwiera czat. Każdy rodzaj ma przełącznik. Są też „Z dźwiękiem” (wył.) i „Pokaż test”. Przychodzą od samej aplikacji, z jej nazwą i logo, a nie od przeglądarki, która rysuje okno.
- **Wiadomość podczas pracy agenta** domyślnie czeka na koniec bieżącego kroku bez przerywania rozumowania. Trafia do agenta po najbliższym wywołaniu narzędzia albo od razu podczas planowania. Jeśli agent pisze końcową odpowiedź, wiadomość zaczyna następną turę i nie przepada. Poprzednie przerywanie od razu można włączyć w **Ustawienia → Agent**.
- **Cofnij wiadomość.** Dopóki wiadomość wysłana podczas pracy czeka na koniec kroku, ma etykietę „oczekiwanie na koniec kroku agenta” i przycisk „Cofnij wiadomość”. Kliknięcie usuwa ją z czatu i zwraca do pola wiadomości, więc agent jej nie dostanie. Jeśli już ją odebrał, wiadomość pozostaje, a aplikacja informuje, że jest za późno. Oba przyciski, „Zabierz” i „Wyślij teraz”, są na samej wiadomości, a zabrana wiadomość wraca razem ze swoimi obrazami i plikami.
- **Szkice na liście czatów.** Jeśli w czacie został niewysłany tekst, obok niego na liście widać ołówek. Przy otwartym czacie ołówek jest ukryty. Wyłącz w **Ustawienia → Wygląd**.
- **Pliki tury i cofanie.** Przy odpowiedzi z tury, w której agent lub jego podagenci zmienili pliki narzędziami zapisu i edycji, jest „Pliki tej tury”. Karta zmian zawiera link do plików ostatniej tury. Okno pokazuje listę i różnice wobec stanu sprzed tury. Kliknij „Cofnij tę turę” dwa razy, aby przywrócić kopie wykonane przed zapisem i usunąć utworzone pliki. Razem z nią cofają się późniejsze tury z edycjami. Okno podaje ich liczbę. Najpierw sprawdzany jest cały plan. Jeśli po agencie plik zmieniło polecenie, edytor lub Ty, cofanie nie rozpocznie się i nic nie nadpisze. Ten mechanizm nie kopiuje i nie cofa zmian z poleceń konsoli. Agent otrzymuje informację o przywróceniu plików.
- **Cofanie zmian wykonanych poleceniami** (**Ustawienia → Agent → Zmiany plików**, „Kopiuj pliki przed poleceniami konsoli”, wł.). Przed `run_command` aplikacja zapisuje stan plików projektu w ukrytym repozytorium Git czatu, w folderze silnika (`runtime/<id>/core/shadow.git`). Nie dotyka `.git` projektu, a sam projekt nie musi mieć repozytorium. Po poleceniu zapisuje poprzednią zawartość zmienionych plików. Dzięki temu „Cofnij tę turę” przywraca też zmiany z poleceń, np. formatera, generatora lub `git checkout`, usuwa utworzone pliki i odzyskuje usunięte. Wymagany jest Git. Polecenia w tle nie są śledzone. W folderach z ponad 20 000 plików (po wykluczeniu `node_modules`, `.venv`, `build` i podobnych) kopie nie są tworzone.
- **Przegląd zmian fragmentami** (tamże, wył.). Przed `write_file`, `edit_file` lub `multi_edit` w pliku projektu pojawia się karta z różnicami podzielonymi na fragmenty. Każdy można zaznaczyć lub odznaczyć i dodać komentarz dla agenta. Zapisywane są tylko zaakceptowane fragmenty. Agent dowiaduje się, które odrzucono. „Zaakceptuj wszystko” stosuje całą zmianę, a „Odrzuć wszystko” ją odrzuca. Dotyczy tylko głównego agenta. Domyślnie karta jest dostępna także w trybie pełnego dostępu.
- **Utracono połączenie z serwerem modelu** (**Ustawienia → Połączenie**, wł.). Jeśli sieć lub serwer przerwie turę (brak połączenia, rozłączenie, przekroczenie czasu lub błąd 5xx), tura wznawia się po 10 sekundach, do trzech prób. Liczbę i odstęp można zmienić. Przerwana odpowiedź pokazuje każdą próbę. Powiadomienie o ukończeniu wtedy nie przychodzi.
- **Model zapasowy** (tamże, domyślnie „Brak”). Po wyczerpaniu prób czat kontynuuje turę na wybranym profilu z „Inne modele”. Używa adresu, modelu, dostawcy i klucza profilu. Klucz nie trafia do strony. Aplikacja sprawdza główny serwer co minutę. Jeśli odpowie, następna tura wróci do niego, z oznaczeniem w czacie.
- **Skład kontekstu** (panel statystyk) to wbudowane rozszerzenie `context-breakdown` z folderu `sim_gui/builtin_extensions`. Działa w tej samej izolacji co własne rozszerzenia i widzi tylko kontekst, stan i statystyki czatu. Wyłączysz je w **Ustawienia → Rozszerzenia** („Wbudowane”). Pasek i wiersze pokazują wiadomości (w tym liczbę wyników narzędzi), schematy narzędzi wbudowanych i MCP, prompt systemowy, katalog umiejętności, pliki pamięci (instrukcje i notatki projektu, notatnik), zapas na automatyczne skracanie i wolną przestrzeń. Listy narzędzi i plików pamięci są rozwijane. Odroczone narzędzia oczekujące na `tool_search` są osobno, bo nie liczą się do kontekstu. Po każdej turze silnik szacuje wynik i koryguje go danymi z odpowiedzi serwera. „Policz dokładnie” używa tokenizatora serwera (`/tokenize` w llama.cpp i Strata). Tam jest także „Skróć teraz”.
- **Rozszerzenia** (**Ustawienia → Rozszerzenia**). Wbudowane („Skład kontekstu” i „Oś czasu tury”) są od razu włączone. Można je wyłączyć, ale nie można ich usunąć. Własny blok to folder `extensions/<id>` w folderze danych z `extension.json` i `block.js`. Manifest wskazuje jedno lub więcej miejsc: `activity` — panel statystyk, `panel` — karta Rozszerzenia w panelu bocznym (można ją przypiąć), `tab` — własna karta obok **Kod**, `composer` — wiersz pod polem wiadomości. Blok może poprosić o otwarcie swojej karty (`AgentSim.openTab()`), ale rysuje tylko we własnej ramce z tytułem. Działa w izolowanym oknie (`extension.html`) bez sieci i dostępu do aplikacji, jej tokena i plików. Otrzymuje tylko dane wymienione w manifeście (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). Ustawienia pokazują zakres danych, z wyróżnieniem treści rozmowy. Włącz nowe rozszerzenie jego przełącznikiem. Dla przycisków bloku aplikacja może przeliczyć kontekst, policzyć go dokładnie lub go skrócić w bieżącym czacie. Dostępne są tylko działania wymienione w manifeście (`actions`), widoczne w ustawieniach pod „Może: …”. Blok może mieć kilka widoków tej samej rzeczy (`views`), a Ty wybierasz jeden na jego karcie w ustawieniach. Są trzy przykłady (`context-bars`, `tool-usage` i `context-line`, czyli wiersz pod polem wiadomości otwierający własną kartę po kliknięciu) i „Kopiuj dokumentację dla AI”. Format opisano w [docs/EXTENSIONS.en.md](EXTENSIONS.en.md), aby inna AI mogła napisać blok.
- **Zachowuj kontekst między wiadomościami** (**Ustawienia → Agent**, wł.). W trybie `agent` zakończona tura zostaje w historii w całości: wywołania narzędzi, ich wyniki i odpowiedź, bez rozumowania. Zapis przetrwa restart silnika. Agent widzi, co naprawdę zrobił i co zwróciły narzędzia, a serwer modelu znajduje rozmowę w swojej pamięci podręcznej. Kontekst rośnie szybciej, więc przy długich czatach warto go skracać. Po wyłączeniu w historii zostaje tylko tekst końcowy i kontekst przy następnej wiadomości jest krótszy, ale po kilku turach typu „poproszono — gotowe” model może zacząć zgłaszać pracę, której nie wykonał. Odpowiedź, która przyszła bez ani jednego wywołania narzędzia, ma oznaczenie **bez narzędzi**.
- **Okno ustawień.** Zmień rozmiar, przeciągając prawy dolny róg. Przycisk w nagłówku lub podwójne kliknięcie go maksymalizuje. Rozmiar jest zapamiętywany. Karty są zgrupowane jako Aplikacja, Model, Agent i Narzędzia.
- **Wyszukiwanie ustawień.** Pole nad kartami (`Ctrl+F` w oknie ustawień) przeszukuje nazwy, opisy i karty. Wybierz wynik, aby otworzyć kartę i podświetlić ustawienie. Wartość zmieniona od domyślnej ma etykietę „zmieniono” i przycisk „przywróć”. Podpowiedź pokazuje wartość domyślną aplikacji lub `config.ini` silnika.
- **Wskaż i popraw.** „Wskaż” w panelu przeglądarki pokazuje agentowi, co zmienić. Element pod wskaźnikiem jest obrysowany i nazwany; kliknięcie stawia na nim numerowany znacznik z polem na opis zmiany. Strzałki przechodzą do otaczającego bloku, do środka i do sąsiadów, `Shift`+kliknięcie dodaje do tego samego znacznika kolejne miejsce, `Ctrl`+kliknięcie klika w samą stronę. Znaczniki mogą być na różnych stronach; czekają przy polu wiadomości i trafiają do agenta razem, a Twoja wiadomość jest dla nich tekstem ogólnym. Agent dostaje każde miejsce z selektorem, HTML-em, stylami, plikami i wierszami CSS oraz obrazem, jeśli model widzi obrazy. To, co wpisano w pola, nigdy nie jest czytane, a obraz, na którym to widać, zostaje u Ciebie. Gdy tura zmieniła pliki, odpowiedź pokazuje każde miejsce przed zmianą i po niej, z przyciskiem, który przywraca pliki; strona z tego komputera jest w tym celu wczytywana ponownie, a strona innej witryny nie. Niepotrzebne? **Ustawienia → Przeglądarka** ukrywa przycisk.
- **Pokaż raz.** „Nagraj” w panelu przeglądarki zapisuje to, co robisz na stronach: co otwierasz, klikasz, wpisujesz i wybierasz, słowami, obok strony. „Zatrzymaj” kończy nagrywanie; dopóki trwa, mówi o tym czerwony pasek. Potem opisz w kilku słowach, co to było („pobranie faktury za zeszły miesiąc”): model raz przegląda kroki i zaznacza, co do tego nie należało i co za każdym razem się zmienia. Tego, co wpisano, nie widzi. Wszystko to można też zrobić ręcznie. Odłożony krok wraca jednym kliknięciem. Od tej chwili akcja jest przyciskiem w oknie **Akcje** (na pasku bocznym), pozycją harmonogramu lub poleceniem takim jak `/invoice`, a aplikacja powtarza ją sama, bez modelu, we własnej karcie.
  - **Co się zmienia.** Krok może wpisać to, co pokazano, datę, która się przesuwa (ten miesiąc, zeszły miesiąc, wczoraj), to, co podasz przy uruchomieniu, następny wiersz pliku, wartość z działu **Sekrety** albo pytać Cię za każdym razem.
  - **Hasła, klucze, kody PIN, kody jednorazowe i numery kart nie są nagrywane.** Aplikacja rozpoznaje je po typie i nazwie pola oraz po tym, jak wygląda wpisany tekst. Hasło zapisane w dziale „Sekrety” jest brane stamtąd; o każde inne aplikacja pyta na komputerze za każdym razem.
  - **Strona się zmieniła.** Po każdym kroku aplikacja sprawdza, czy wynik jest taki sam jak wtedy, gdy krok był pokazywany. Gdy nie ma pewności, że miejsce jest to samo, zatrzymuje się i pyta, z obrazem: „Teraz najbardziej podobne jest to. Czy o to chodzi?” Pytanie widać w czacie, w oknie „Akcje”, w Telegramie i w każdym kanale, w którym można odpowiedzieć. „Tak” jest zapamiętywane; po „Nie, pokażę” klikasz to miejsce samodzielnie. „Najpierw próbuj samodzielnie, pytaj, gdy się nie uda” (przy akcji, wył.) pozwala jej wziąć to, co wygląda tak samo, bez pytania. Strona innej witryny niż pokazana nie dostaje niczego, dopóki nie powiesz, że to ta sama; hasło wpisujesz wtedy jeszcze raz. To, co wpisano na stronie, oraz ramki innych witryn są zasłonięte na każdym obrazie.
  - **Przed zapłatą, wysłaniem, usunięciem lub przyjęciem warunków pyta**, bez względu na to, kto ją uruchomił i jakie są uprawnienia, i mówi, na jakiej stronie, kto zaczął i co dostała. Rozpoznaje takie kroki po słowach na przycisku, po tym, co trafia na stronę, i po tarczy przy kroku; kroki, które coś wysyłają, mają tarczę włączoną od początku. Przycisk może nazywać się dowolnie, więc przejrzyj tarcze. Odpowiada się tylko przyciskiem, nigdy słowami i nigdy z czatu grupowego. Sprawdzenie „Nie jestem robotem” należy do Ciebie. Niektóre strony zabraniają działań automatycznych: zajrzyj do ich zasad.
  - **Agent** może wymienić akcje, uruchomić jedną z nich (za Twoją zgodą, jak przy każdym wywołaniu) i przeczytać kroki w prostych słowach, by je opisać lub napisać skrypt w dowolnym języku. **Plik** przenosi akcję na inny komputer, bez sekretów, folderów, obrazów i czegokolwiek, co zostało przez Ciebie wpisane; cudza akcja uruchomi się dopiero, gdy przejrzysz jej kroki i adresy.
  - **Pliki** trafiają do wybranego folderu albo do „Pobrane”. Plik innego rodzaju niż pokazany, program, dokument z makrami lub plik instrukcji dla agentów zostanie tam umieszczony tylko za Twoją zgodą.
  - **W czasie nagrywania karta jest Twoja.** Agent pracuje dalej we własnej karcie.
  - Niepotrzebne? **Ustawienia → Przeglądarka** ukrywa i to.
- **Listy na stronie** otwierają się w samym panelu: przeglądarka rysuje je w osobnym oknie, którego nie ma na obrazie panelu.
- **Karty nad czatem.** Karty przeglądarki i zmian pozostają po wybranej stronie paska podczas przewijania. Mogą być po lewej za **Kod** lub po prawej przy krawędzi. Wybierz pozycję w **Ustawienia → Wygląd → Karty nad czatem** albo w menu karty. Dla karty podagenta lub rozszerzenia wybierz „Przypnij po lewej” lub „Przypnij po prawej”. Nie przewija się wtedy z innymi kartami i nie ma przycisku zamknięcia. „Odepnij” przywraca jej miejsce. Podagenta przypina się według nazwy we wszystkich czatach. Lista przypiętych i przyciski odpięcia są w tych samych ustawieniach.
- **Zmiany w karcie.** Przycisk z ramką w panelu „Zmiany” i w otwartej różnicy pliku otwiera kartę nad czatem. Po lewej są pliki sesji lub Git z liczbą wierszy, a po prawej różnica wybranego pliku na całej szerokości. Lista śledzi zmiany, a otwarta różnica odświeża się po zmianie pliku. Jeśli włączysz „Otwieraj zmiany w karcie” (**Ustawienia → Wygląd**), „Pokaż zmiany” otworzy tę samą kartę. Karta pozostaje po przejściu do innego czatu i pokazuje jego zmiany.
- **Osobna pamięć KV dla każdego czatu** (**Ustawienia → Połączenie**, „Sloty llama.cpp”, wył.). Każdy czat zajmuje własny slot serwera (`id_slot` w żądaniu). Podagenci biorą wolne sloty, a potem sloty dawno nieotwieranych czatów. Gdy wszystkie są zajęte, miejsce oddaje najdawniej otwierany czat. Do wielu slotów potrzeba `llama-server -np 4`. Jeśli serwer nie działa z `--kv-unified`, kontekst dzieli się na sloty (`ctx-size / np` na slot). Aplikacja odczytuje liczbę od serwera (`/props` → `total_slots` lub `/slots`), bez wnioskowania z dostawcy. Serwer, który nie zgłasza slotów (np. Strata), dostaje żądania jak wcześniej. Numer slotu widać w „Skład kontekstu”.
- **Rozmiar okna.** Okno wraca do rozmiaru i położenia z chwili zamknięcia. Zmaksymalizowane wraca jako zmaksymalizowane. Aplikacja sprawdza zapis względem podłączonych monitorów. Okno ma co najmniej 640×420, mieści się na ekranie i jest w pełni widoczne. Z odłączonego monitora przechodzi na środek głównego.

## Pytania o ekran

Naciśnij `Ctrl+Alt+S` w dowolnym programie albo wybierz „Zapytaj o ekran” w menu ikony w zasobniku. Ekran trochę ciemnieje:

- **Kliknięcie** wybiera okno pod wskaźnikiem, podświetlone już wcześniej. Kółko myszy albo strzałki w górę i w dół przechodzą z okna do jego części i z powrotem.
- **Przeciągnięcie** wybiera prostokąt, **Enter** cały ekran, **Esc** lub prawy przycisk myszy anuluje. `Tab` przechodzi od okna do okna bez myszy.

Obok tego, co wybierzesz, pojawia się mała karta. Wpisz pytanie albo kliknij „Co to jest?”, „Jak to naprawić?”, „Przetłumacz” lub „Skopiuj tekst” (tekst trafia też do schowka). Odpowiedź pojawia się na miejscu. „Kontynuuj w czacie” otwiera rozmowę w aplikacji; zamknięcie karty przerywa odpowiedź, która jest jeszcze pisana.

- **Na co patrzy.** Aplikacja patrzy na ekran tylko wtedy, gdy naciśniesz klawisz. Obraz jest przechowywany w folderze czatu i nigdzie indziej. Jeśli nie zadasz pytania, nic nie zostaje.
- **Dokąd to trafia.** Jeśli model nie działa na Twoim komputerze ani w Twojej sieci, karta pyta, zanim pierwszy obraz trafi na ten serwer, i zapamiętuje zgodę. Hasła i klucze na obrazie nie są zakrywane: zamienniki i blokady działają na tekście. **Ustawienia → Skróty klawiszowe** wymienia serwery, na które już się zgadzasz, i może znowu zacząć pytać.
- **Kto patrzy.** Model nowego czatu. Jeśli nie widzi obrazów, patrzy ten wybrany w **Ustawienia → Skróty klawiszowe → Kto patrzy na ekran**, jeden z sekcji „Inne modele”.
- **Co mu wolno.** To czat tymczasowy, którego narzędzia tylko czytają, dopóki nie otworzysz go w aplikacji.
- **Klawisz.** Zmień go lub wyłącz w **Ustawienia → Skróty klawiszowe**. Jeśli zajmuje go inny program albo jeśli wpisuje literę w jednym z Twoich układów klawiatury (`Ctrl+Alt` to `AltGr`), aplikacja mówi o tym i proponuje wolny.
- **Gry.** W grze na pełnym ekranie obraz jest robiony od razu, a karta czeka, aż wyjdziesz z gry.
- **Wayland i macOS.** O to, co uchwycić, pyta system. To on daje też klawisz: przypisz jakiś w jego ustawieniach klawiatury do `python main.py --screen`; polecenie widać w **Ustawienia → Skróty klawiszowe**.

„+” przy polu wiadomości wstawia taki obraz do wiadomości, którą piszesz.

## Statystyki i panele

**Statystyki wszystkich czatów** (**Ustawienia → Statystyki**. Stronę wyłączysz w **Wygląd → Na czacie**). Za 7, 30 lub 90 dni widać tury, tokeny odczytane i zapisane, czas, udział promptów z pamięci podręcznej i utraconą część pamięci. Wykres według dni pokazuje odczytane i zapisane tokeny, czas, tury lub pamięć podręczną, z podpowiedzią na słupku. Tabela według modeli pokazuje tury, tokeny, czas, tokeny/s dla całej tury i pamięć podręczną. Widać najdłuższe tury i czaty zużywające najwięcej tokenów. Kliknięcie otwiera czat przy odpowiedzi. Dane dotyczą głównego agenta i pochodzą z danych zapisanych przy odpowiedzi. Starsze odpowiedzi sprzed rejestrowania tokenów liczą się tylko czasem. Od tej wersji model zapisuje się przy odpowiedzi. Starsze odpowiedzi używają modelu czatu.

**Oś czasu tury** to wbudowane rozszerzenie z własną kartą nad czatem; wyłączysz je w **Ustawienia → Rozszerzenia**. Najpierw mówi słowami, dlaczego tura trwała tak długo: na co czekała najdłużej i który krok był najdłuższy. Pod spodem jest jeden pasek, w którym każda sekunda tury liczy się raz, więc udziały dają 100%. Niżej tura jest pokazana w jednym z dwóch widoków, które wybierasz w **Ustawienia → Rozszerzenia**:

- **Prosty**, zwykły widok, to lista kroków tury: nazwa, czas trwania i pasek w swoim miejscu na osi czasu. Krótkie kroki idące po sobie tworzą jeden wiersz. Otwórz go albo podagenta, aby zobaczyć, co jest w środku, a wróć ścieżką nad listą. „Najdłuższe” porządkuje kroki według czasu trwania. Przeciągnij po skali czasu, aby przyjrzeć się fragmentowi z bliska. Blady pasek trwał obok czegoś innego i nie wstrzymał tury.
- **Szczegółowy** daje agentowi i każdemu podagentowi osobny pasek. Krok na tyle szeroki, że da się go odczytać, to blok z nazwą; wiele krótkich kroków razem tworzy falę, w której im wyższy kolor, tym więcej zajął czasu. Kliknij falę lub przeciągnij po fragmencie, aby go powiększać, aż każdy krok będzie miał nazwę; działają też Ctrl i rolka, `+`, `−` oraz strzałki. Długie czekanie na Ciebie jest narysowane krócej, niż trwało, a jego prawdziwy czas jest na nim napisany. Znaki nad paskiem pokazują nieudane narzędzia i utratę pamięci podręcznej serwera. Pod paskami są najdłuższe kroki widocznego fragmentu oraz to, ile z promptów każdego agenta pochodziło z pamięci podręcznej serwera.

Oba widoki pokazują, kiedy i dlaczego serwer stracił pamięć podręczną: czytał wtedy od nowa to, co przeczytał już jedno zapytanie wcześniej. Tury czatu są wymienione z boku z pytaniem, dniem i czasem trwania. Przerwa po odmowie serwera (429 i podobne) jest tak właśnie nazwana. W turze dłuższej niż 600 kroków krótkie kroki z jej początku są zapisane razem i żadna sekunda nie ginie.

Pod polem wiadomości jest pierścień zajętości kontekstu, tokeny i szybkość. Kliknij, aby zobaczyć statystyki: kontekst, czas pracy, prędkość, tokeny wejściowe i wyjściowe, liczbę wywołań oraz zmiany plików. Czas pracy obejmuje czekanie na narzędzie lub zgodę. Prędkość liczy się tylko za czas generowania, bez czekania na narzędzia i odczytu promptu.

Dla Strata pojawia się poniżej „Serwer modelu” na podstawie `/metrics`. Pokazuje, co model robi (czyta prompt z procentem i paskiem, rozumuje lub pisze odpowiedź), szybkość generowania i czytania promptu, udział zaakceptowanych szkiców i trafienia w pamięci podręcznej, obciążenie GPU, pamięć wideo, CPU, RAM oraz wykres prędkości. Fazę widać też w pasku stanu pod polem wiadomości. Podczas pracy dane odświeżają się co 1,5 sekundy. Serwer bez `/metrics` jest odpytywany rzadko i nie ma tego panelu.

Dostawca „Auto” odpytuje `/health`. Jeśli odpowiedź zawiera `"service": "strata"`, silnik traktuje serwer jak Strata i wysyła `reasoning_effort` (low/medium/high lub `none` bez rozumowania). W przeciwnym razie adres z `/v1` jest uznawany za llama.cpp, jak wcześniej. Wybranego dostawcę i poziom rozumowania widać w panelu aktywności.

**Ustawienia generowania** mają osobną kartę **Ustawienia → Generowanie**. U góry są zestawy („Domyślne serwera”, „Precyzyjne”, „Zrównoważone”, „Kreatywne”, zmieniające tylko temperaturę, top-p, top-k i min-p) i podsumowanie każdego żądania. Niżej są „Losowość”, „Powtórzenia” oraz „Długość i powtarzalność”. Każdy parametr ma suwak z dokładną wartością i przełącznik „własna wartość”. Gdy jest wyłączony, parametr nie jest wysyłany, a szary wiersz pokazuje wartość serwera (z `/props` w llama.cpp i Strata). W „Zaawansowane” dodasz dowolne inne pola JSON, sprawdzane podczas pisania. Pola `messages`, `model`, `tools` i `stream` są zablokowane. Wybrane wartości trafiają do każdego żądania modelu (główna tura, planowanie, podagenci i kontynuacja po „Zatrzymaj rozumowanie”) i zastępują wartości silnika. Kara za powtórzenia idzie jako `repetition_penalty` i `repeat_penalty` (nazwa llama.cpp). Zmiany działają od następnej wiadomości bez restartu.

„Jedno żądanie do modelu naraz” (**Ustawienia → Połączenie**, domyślnie wł.) ustawia żądania generowania wszystkich czatów, podagentów i faz tury kierowane do tego samego serwera w kolejce ze wspólnym plikiem blokady w folderze danych. Pod polem wiadomości widać wtedy „Oczekiwanie na zwolnienie modelu”. Listy modeli i sprawdzenia stanu nie czekają w kolejce.

Kontekst jest odczytywany z serwera przy starcie sesji: w llama.cpp i Strata z `/props` lub `/slots` (przydzielony kontekst, bez używania `n_ctx_train` z listy modeli), u innych z `/v1/models`, w Ollama z `/api/show`.

Czat śledzi dół, aż przewiniesz w górę, i wznawia śledzenie po powrocie na dół. Rozwijanie wywołań, obrazy i powiększanie pola wiadomości tego nie zakłócają.

Bloki kodu `svg` i `html` można wyświetlić po renderowaniu. Przycisk obok „Kopiuj” zastępuje kod wynikiem, z animacjami i skryptami. Renderowanie działa w odizolowanej ramce (`sandbox="allow-scripts"` bez wspólnego origin), która nie ma dostępu do okna aplikacji, jego tokena i lokalnych usług HTTP. Może ładować tylko zasoby HTTPS.

Menu **Opcje** pod polem wiadomości zawiera przełączniki „Najpierw plan” i „Dogłębna analiza” (w trybie `agent`) oraz ustawienie „Prompt systemowy” dla czatu, a liczba na przycisku pokazuje, ile z tego jest włączone: analiza i wybrany prompt systemowy. „Najpierw plan” włącza lub wyłącza osobną fazę planowania od następnej wiadomości bez ponownego uruchamiania silnika. Plan widać jako osobny krok `planning` wśród wywołań narzędzi. Liczba w **Ustawienia → Agent** pozostaje wartością zapasową. Tam można wyłączyć automatyczne rozpoznawanie.

Po odpowiedzi wszystko przed tekstem końcowym (tekst pośredni, rozumowanie, wywołania) zwija się do wiersza „Praca · czas · N wywołań”. Kliknij, aby rozwinąć. Kartę zmienionych plików zamkniesz krzyżykiem i przywrócisz przyciskiem w nagłówku czatu.

Przycisk pinezki przenosi bieżącą kartę panelu obok czatu. Można przypiąć kilka kart. Strzałka w nagłówku każdej ustawia ją po lewej lub prawej.

## Narzędzia, MCP i uprawnienia

**Ustawienia → Narzędzia** pokazuje wszystkie narzędzia z opisami, wyszukiwaniem i przełącznikami. Aplikacja pobiera listę z silnika w tle i zapisuje ją w pamięci podręcznej, bez tworzenia czatu. Silnik odpowiada też przy wyłączonym serwerze modelu.

**Ustawienia → Blokady:**

- **Pliki.** Pliki i foldery zamknięte przed AI. Model w chmurze nigdy nie zobaczy ich treści, Twój własny tylko za Twoją zgodą. Sprawdzane jest każde żądanie przed wysłaniem, a nie tylko narzędzia agenta ([docs/LOCKS.en.md](LOCKS.en.md)). Mimo to agent może dodawać wiersze do zamkniętego pliku `.env`, nie widząc go: karta pokazuje Ci każdy z nich.
- **Sekrety.** Zapisz login, hasło lub token raz, pod własną nazwą. Model widzi tylko nazwę, ale może używać wartości: aplikacja sama ją wstawi i najpierw zapyta Ciebie. Nie ma znaczenia, skąd pochodzi tekst: z pliku, polecenia, serwera przez SSH czy strony. Wartość, której tu nie zapisano, nie jest ukrywana. Zobacz plik oczami modelu: pokaże, co w pliku będzie ukryte, a co zostanie, i pozwoli to poprawić.

**Ustawienia → Urządzenia** (wyłączone, dopóki ich nie włączysz):

- **Dodawanie.** Serwer przez SSH, z Twoimi kluczami i bez instalowania czegokolwiek na nim; komputer w pobliżu, po tych samych sześciu cyfrach na obu ekranach; telefon, przez kod QR (Termux na Androidzie, iSH na iPhonie); komputer w innej sieci, poleceniem z wierszem parowania albo kodem, który pokazuje. Agent też może poprosić o dodanie urządzenia, na przykład ze zrzutu ekranu, a decydujesz Ty.
- **Co agent tam robi.** Wykonuje polecenie na jednym urządzeniu albo od razu na całej etykiecie („sprawdź wszystkie web”), śledzi długie, czyta, zapisuje i kopiuje pliki. Każde wywołanie pokazuje kartę z dokładnymi urządzeniami, także przy pełnym dostępie; na stronie urządzenia można to wyłączyć dla czatów z pełnym dostępem. Na takie karty odpowiada się tylko przy komputerze, nie ze strony telefonu ani z kanału.
- **Co zostaje tutaj.** Zamknięte pliki nigdy nie są kopiowane na urządzenie, zamknięty projekt pyta o każde wywołanie, a ukryty sekret trafia tylko na urządzenia z jego karty.
- **Dziennik i Połączenie.** Co zrobiono, gdzie i którym programem; port, sieci, w których nasłuchuje, Bluetooth i sprawdzenie wszystkiego. Port jest otwarty tylko wtedy, gdy dodajesz komputer lub telefon, i dopóki jakiś jest na liście.

**Ustawienia → Serwery MCP:**

- Do aplikacji dołączone są trzy serwery. **network** daje agentowi dostęp do internetu za pomocą `http_request` (strony jako oczyszczony tekst, JSON, przekierowania, serwery proxy i sesje z plikami cookie), `dns_lookup` i `check_internet`. Po konfiguracji przy pierwszym uruchomieniu serwer jest włączony, chyba że odznaczysz go podczas konfiguracji. **browser** steruje Twoją przeglądarką Chrome lub Edge. Możesz obserwować jego pracę w prawym panelu. **desktop-pilot** widzi i obsługuje pulpit w systemach Windows i Linux. Oba te serwery pozostają wyłączone, dopóki ich nie wybierzesz.
- **Adresy lokalne.** Narzędzia sieciowe otwierają usługę na tym komputerze lub w Twojej sieci lokalnej (router, NAS, lokalny serwer modelu) tylko za Twoją zgodą. Gdy agent po raz pierwszy chce sięgnąć pod taki adres, karta pokazuje adres i samo żądanie: wybierz „Zezwól raz”, „Zezwól w tej sesji” albo „Zawsze zezwalaj na ten adres”. Adresy dozwolone na stałe oraz te, które dodasz samodzielnie (`nas.local`, `192.168.1.20:8080` albo cała sieć, np. `192.168.1.0/24`), są wymienione w **Ustawienia → Uprawnienia → Adresy lokalne**, gdzie możesz je też usunąć. W trybie Pełny dostęp agent nie pyta. Adresy metadanych chmury pozostają zablokowane w każdym trybie.
- Dodaj serwer z formularza lub wklejając JSON z kluczem `mcpServers`. Możesz edytować, usuwać i przywracać serwery.
- Sprawdź stan, błąd i narzędzia każdego serwera. Restart dotyczy bieżącej sesji, a przy jej braku serwer jest sprawdzany w tle.
- Czas na uruchomienie. Na nowy serwer pierwsza wiadomość czeka do 15 sekund, a na znany wcale: jego narzędzia są dostępne od razu, a wywołanie samo poczeka na serwer. Dla wolnego serwera wpisz własny czas w jego ustawieniach („Ile czekać na uruchomienie”).
- „Bez pytania” dla pojedynczego narzędzia lub zezwolenie na cały serwer. Przy zezwoleniu na serwer można odznaczyć określone narzędzie, aby nadal pytało.
- Reguły poszczególnych wywołań z dokładnym dopasowaniem argumentów.

Regułę utworzysz także z karty zgody przez **Zawsze zezwalaj na to narzędzie** lub **Zawsze zezwalaj na to wywołanie**. Nowa reguła działa od razu w aktywnych sesjach. Ustawienia zapisują się w Desktop. Plik silnika pozostaje bez zmian.

**Zawsze odmawiaj** na karcie zgody pozwala zablokować całe narzędzie, polecenia o tym samym początku (`run_command(git push*)`) lub daną ścieżkę. Reguła trafia do `deny` (**Ustawienia → Uprawnienia**) i od razu działa we wszystkich sesjach. Bieżące wywołanie zostaje odrzucone.

**Hooki** (**Ustawienia → Hooki**, wył.) to Twoje własne polecenia, które aplikacja uruchamia na tym komputerze, zanim agent użyje narzędzia lub po jego użyciu. Narzędzia wybierasz z listy z wyszukiwaniem: są na niej własne narzędzia agenta i narzędzia podłączonych serwerów MCP, możesz też wybrać „Dowolne narzędzie”. Regułę można również wpisać ręcznie jako wyrażenie regularne dla nazwy narzędzia (`write_file|edit_file`, `mcp__github__.*` dla wszystkich narzędzi jednego serwera MCP). „Wypróbuj” uruchamia polecenie raz na przykładowym wywołaniu i pokazuje, co odpowiedziało i czego dowiedziałby się agent. Hook niczego nie odbiera z sieci; aby uruchomić agenta z innego programu, użyj webhooków. Polecenie działa w folderze projektu. Otrzymuje JSON na standardowym wejściu (`event`, `tool`, `args` i po wywołaniu `result`). Przed wywołaniem kod 0 oznacza kontynuację, a JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` może wybrać działanie lub zmienić argumenty. Kod 2 blokuje wywołanie z powodem odczytanym ze stderr. Po wywołaniu kod 2 przekazuje stderr agentowi, aby naprawił problem (np. błąd lintera). `{"message": "..."}` z kodem 0 także trafia do agenta. Przy innym kodzie lub przekroczeniu czasu aplikacja informuje i kontynuuje. „allow” nie omija reguły odmowy w uprawnieniach. Pełny opis jest na tej samej karcie.

**Zapisane połączenia** (**Ustawienia → Połączenie**). Każde połączenie pamięta swój adres, klucz, model, rozmiar kontekstu, rozumowanie, parametry generowania i routing OpenRouter, więc jedno kliknięcie przełącza na przykład między OpenRouter a modelem na Twoim komputerze. Tryby, uprawnienia i narzędzia pozostają bez zmian. Połączenie używane dotychczas staje się pierwszym na liście. „Zapisz jako nowe…” zachowuje to, co jest w polach, pod własną nazwą; jeśli wpiszesz adres innego serwera, przy zapisie aplikacja pyta, czy to nowe połączenie, czy to samo, które się przeniosło. Serwery modeli, własny model, kroki pierwszego uruchomienia, profil lub plik ustawień nigdy nie nadpisują połączenia: przełączają na to, które ma ten serwer, albo dodają nowe. Klucz jest przechowywany ze swoim połączeniem i nie jest wysyłany do żadnego innego serwera.

Czat zachowuje swoje połączenie. Menu modelu pod polem wiadomości wymienia modele według połączeń; wybór w nim zmienia tylko ten czat, a przed wyborem menu mówi, ile z czatu nowy model przeczyta od nowa i czy trzeba będzie czat dla niego skompresować. „Użyj” w ustawieniach dotyczy nowych czatów i tych, w których nic nie wybrano. Kilka czatów może jednocześnie pracować z różnymi serwerami. Jeśli usuniesz połączenie, czaty, które z niego korzystały, mówią o tym i działają dalej na tym, które jest w użyciu. Webhook, zadanie w kolejce lub blok schematu z podanym modelem nadal pyta serwer, dla którego ten model podano.

**Profile ustawień** (**Ustawienia → Profile**). Zapisz bieżące ustawienia połączenia i agenta pod nazwą, np. „Lokalnie, jeden slot” lub „Chmura, szybko”. Wybierz profil w ustawieniach lub przełączniku pod polem wiadomości. Gwiazdka oznacza zmiany po zastosowaniu. Profil obejmuje serwer, model, parametry generowania, tryby, podagentów, MCP, limity i zaszyfrowaną kopię klucza API niewysyłaną do strony. Profil stosuje się jak zwykłe ustawienia. Czaty przejmą je z następną wiadomością.

**Narzędzia MCP w tle** (**Ustawienia → Serwery MCP**, wył.). Narzędzie MCP zyskuje `run_in_background` jak polecenie konsoli w tle, a agent otrzymuje wskazówkę. Wywołania sprawdza się i zatwierdza jak zwykle. Reguły, „Bez pytania” i karta zgody widzą tylko argumenty narzędzia. Wywołanie dalej działa samodzielnie. Agent dostaje numer zadania i kontynuuje, a na końcu otrzymuje wynik jak po zakończeniu polecenia w tle. Lista pod polem wiadomości pokazuje je jako „MCP serwer/narzędzie …” z przyciskiem „Zatrzymaj”. `task_output`, `task_wait` i `task_stop` też je obsługują. Nieukończone wywołanie jest anulowane po godzinie. Obrazy nie zostają w wyniku tła, więc po nie uruchom narzędzie zwyczajnie. `ask_user` nie działa w tle. Przełącznik działa od następnej wiadomości, gdy silnik uruchomi się ponownie.

**Ustawienia → Uprawnienia** określa tryb i własne reguły `allow`, `ask` i `deny` w formacie `run_command(git status*)`. Odmowa ma pierwszeństwo. Reguła dotycząca pliku obowiązuje także polecenie, które wymienia ten plik lub jego folder: aplikacja pyta o takie polecenie, nawet gdy polecenia są dozwolone, a odmawia, gdy reguła zabrania odczytu.

Narzędzia agenta:

| Narzędzie | Działanie |
| --- | --- |
| `agent_pause` | Czeka do 300 sekund jednorazowo, łącznie do 900 sekund w turze. W czacie widać odliczanie i „Kontynuuj teraz”. „Zatrzymaj” przerywa oczekiwanie. |
| `mcp_restart`, `mcp_status` | Ponowne uruchomienie i stan wybranych serwerów MCP bez restartowania agenta. |
| `session_mcp` | Podłącza własny serwer MCP na czas sesji: skrypt Pythona z folderów projektu lub adres HTTP w `localhost`, pętli zwrotnej lub sieci prywatnej. Polecenia add, restart, disable i remove działają tylko dla serwerów utworzonych przez tę sesję. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Wspólny notatnik: wyszukiwanie według słów, czytanie całości stronami, edycja fragmentu, dopisywanie i zmiana nazwy. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Tylko w trybie „Analiza”: kilka zapytań jednocześnie, odczyt stron w postaci oczyszczonego tekstu i zapisywanie ustaleń z cytatami poza kontekstem. Zob. „Analiza”. |
| `send_notification` | Informacja na telefon przez Twojego bota Telegram przed działaniem wymagającym zgody, przed pytaniem lub po długim zadaniu. Dostępne tylko przy włączonych powiadomieniach. |

## Programy bezpieczeństwa

**Ustawienia → Bug bounty** (wyłączone) wyznacza granice dozwolonych testów bezpieczeństwa, czy to programu bug bounty, czy testów na podstawie umowy: co można ruszać, skąd, jak szybko, i prowadzi dziennik tego, co zrobiono. Aplikacja nie dodaje narzędzi do ataku: granice obejmują te, które masz. Program jest przypisany do folderów projektów. Czaty, podagenci, schematy, harmonogramy i webhooki tych folderów się go trzymają, a czaty innych folderów niczego nie zauważą.

- **Cele i wykluczenia**, po jednym w wierszu: `example.com` (tylko ona sama), `*.example.com` (jej subdomeny, ale nie ona sama), adresy i podsieci, port, strony pod adresem. Wykluczenie zawsze jest silniejsze. **Adresy pomocnicze** (dokumentacja, rejestry pakietów, CDN) można tylko czytać. „Weź z pliku lub listy” wypełnia listy z wklejonego tekstu, tabeli CSV z HackerOne, pliku projektu Burp albo otwartej listy programów i najpierw pokazuje, co znaleziono. „Sprawdź adres” mówi, co zdecydują reguły i według którego wiersza.
- **Skąd i jak.** Zaznacz ten komputer lub inne swoje urządzenia, ustaw liczbę żądań na sekundę na host, nagłówki i User-Agent, określ, czy skanery są dozwolone, i napisz słowami, czego nie wolno. Po pięciu błędach z rzędu cel odpoczywa minutę; jeśli zawiedzie i kolejna próba, aplikacja zapyta Ciebie.
- **Co gdzie obowiązuje.** Serwer sieciowy, przeglądarka, polecenia i Twoje serwery MCP wychodzą do sieci przez własne porty aplikacji, więc adres spoza programu tam się nie otworzy. Polecenie, które omija proxy (`nmap`, `ssh`) lub działa na innym urządzeniu, pyta Ciebie i pokazuje cele na karcie, nawet w trybie „Pełny dostęp”. Programu, który ignoruje proxy i którego aplikacja nie zna, nie da się pewnie zatrzymać: karta „Co gdzie obowiązuje” mówi o tym wprost.
- **W czacie** znaczek podaje nazwę programu i urządzenia. O odrzuconym adresie informuje pod odpowiedzią powiadomienie z przyciskiem, który dodaje go do pomocniczych. Nacisnąć go możesz tylko Ty.
- **Dziennik.** Każde działanie sieciowe i każda odmowa: kto, skąd i który wiersz zdecydował. Filtruj według czatu, uruchomienia lub rundy i zapisz jako CSV albo JSON Lines.
- **Znaleziska** to karta panelu bocznego w czatach programu. Agent zapisuje tam, co znalazł, z krokami i dowodami (ciasteczka i klucze są ukryte). Ty oceniasz w CVSS 4.0 lub 3.1, potwierdzasz i kopiujesz raport w układzie HackerOne, Bugcrowd lub Intigriti albo zapisujesz JSON, SARIF lub archiwum. Nic nigdzie nie jest wysyłane.
- **Ukrywaj cele przed modelem w chmurze**: model na cudzym serwerze widzi znaczniki zamiast adresów celów, a narzędzia dostają prawdziwe.

Szczegółowo, po angielsku: [docs/SECURITY_PROGRAMS.en.md](SECURITY_PROGRAMS.en.md).

## Analiza

**Analiza** to tryb do pytań wymagających sięgnięcia do źródeł. Agent wysyła kilka zapytań jednocześnie, czyta znalezione strony, sporządza notatki z cytatami i dołącza do odpowiedzi linki do przeczytanych materiałów. Analizę możesz włączyć lub wyłączyć w menu **Opcje** pod polem wiadomości (w trybie `agent`) albo w **Ustawienia → Dogłębna analiza**, gdzie znajdziesz też profile i usługi wyszukiwania. Zmiana obowiązuje od następnej wiadomości.

- **Profile** określają cel analizy. Aplikacja ma sześć wbudowanych profili: Ogólny, Techniczny, Naukowy, Porównanie, Aktualności i OSINT. W profilu opisujesz cel własnymi słowami i wybierasz szczegółowość (Szybka, Zwykła lub Dogłębna), od której zależy liczba źródeł i rund wyszukiwania. Ustalasz też formę odpowiedzi (Krótka odpowiedź, Szczegółowy raport, Tabela porównawcza lub Własny szablon), źródła wbudowane, witryny priorytetowe i wykluczone, język wyszukiwania, pierwszeństwo plików projektu przed siecią oraz to, czy odpowiedź ma trafić do pliku w folderze `research` projektu. Możesz zmienić profil wbudowany i przywrócić go jednym przyciskiem lub dodać własny. Po włączeniu analizy w menu „Opcje” pojawia się wiersz z aktualnym profilem. Możesz go tam zmienić bez otwierania ustawień.
- **Plan analizy.** Przed pierwszym wyszukiwaniem w czacie agent pokazuje kartę: jak zrozumiał pytanie, co ustali, pierwsze zapytania, co zakłada i gdzie będzie szukać. Kliknij **Zacznij**, wybierz inną szczegółowość dla tej analizy albo napisz, co zmienić. Dopóki nie odpowiesz, wyszukiwanie nie działa. Kolejne pytania w tym samym czacie nie mają karty, chyba że agent uzna je za nowy temat. Ten sam plan trafia do Telegrama i do Twoich kanałów, gdzie odpowiedź rozpoczyna analizę albo ją zmienia. Jeśli dla pytań agenta ustawiono czas oczekiwania i on upłynie, agent działa dalej według swojego planu. Uruchomienia bez użytkownika (harmonogram, webhook, schemat) nie mają planu. Przełącznik „Najpierw pokaż plan wyszukiwania” w profilu go wyłącza.
- **Usługi wyszukiwania** określają, gdzie agent szuka informacji. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub i Stack Overflow są wbudowane i działają bez klucza. Usługa używana „przy każdym zapytaniu” odpowiada domyślnie. Przy ustawieniu „gdy agent ją wskaże” odpowiada tylko w takim przypadku. W każdym profilu zaznaczasz potrzebne usługi wbudowane.
- **Własna usługa** wymaga adresu, w którym `{query}` zastępuje wyszukiwane słowa. Może to być Twoja instancja SearXNG (`http://127.0.0.1:8080/search?q={query}&format=json`), płatne API lub wyszukiwarka danej witryny. Gotowe formularze wypełniają pola dla SearXNG, Brave Search, Tavily, Google, Kagi i Exa. Pozostałe znaczniki to `{count}`, `{freshness}`, `{lang}` i `{key}`. Jeśli znacznik nie ma wartości, jego parametr jest pomijany w żądaniu. Usługa może zwrócić JSON, kanał Atom lub RSS albo stronę wyników. W odpowiedzi JSON aplikacja sama znajduje listę wyników. Możesz też wskazać pola w sekcji „Szczegóły żądania i odpowiedzi”. Przycisk „Testuj” wysyła zapytanie i pokazuje otrzymane wyniki. Twoje usługi używane przy każdym zapytaniu odpowiadają jako pierwsze, a usługi wbudowane pozostają w rezerwie.
- **Klucze.** Klucz usługi jest przechowywany w zabezpieczonej postaci, tak jak klucz API. Trafia wyłącznie do hosta tej usługi, również wtedy, gdy usługa przekierowuje żądanie do innego hosta. Ani strona, ani agent nie widzą klucza.
- **Narzędzia.** W tym trybie agent ma do dyspozycji `web_search` (do sześciu zapytań w jednym wywołaniu do usługi domyślnej lub wskazanych usług, w razie potrzeby z okresem i językiem), `read_pages` (do ośmiu stron naraz jako oczyszczony tekst lub same fragmenty dotyczące pytania), `research_note` i `research_notes`. Te narzędzia służą tylko do odczytu, więc nie wymagają zgody. Pliki PDF można czytać, jeśli w środowisku Python aplikacji jest zainstalowany pakiet `pypdf`. Twoje serwery MCP pozostają dostępne.
- **Tylko adresy, które agent już widział.** `read_pages` otwiera adres, tylko jeśli pojawił się w wynikach wyszukiwania, na przeczytanej stronie, w wyniku innego narzędzia lub w Twojej wiadomości. Adres wymyślony przez model zostanie odrzucony. Strona nie może skierować agenta do Twojej sieci lokalnej. Adres w tej sieci można otworzyć tylko wtedy, gdy podasz go osobiście. Wykluczone witryny nie są ani wyświetlane, ani otwierane.
- **Notatki z cytatami.** `research_note` zapisuje ustalenie, adres źródła i dosłowny cytat ze strony. Aplikacja sprawdza cytat w tekście strony i informuje agenta, jeśli go tam nie znajdzie. Notatki są przechowywane poza kontekstem, w folderze czatu (`research-notes.json`), dzięki czemu przetrwają skrócenie kontekstu. Po skróceniu agent otrzymuje przypomnienie, by przeczytać je ponownie.
- **Źródła.** Czat, w którym prowadzono analizę, dostaje w panelu bocznym kartę **Źródła**. Zawiera każdą stronę przeczytaną przez agenta, z oznaczeniami: przeczytana, użyta w odpowiedzi, ile notatek ją cytuje i ile ich cytatów znaleziono na stronie (✓) lub nie (✗). Strona, którą wymienia notatka, a której nie przeczytano, też jest oznaczona. Niżej są notatki z cytatami i zadane zapytania. Kliknięcie źródła otwiera stronę w przeglądarce; „Kopiuj jako Markdown” i „Zapisz do pliku” dają całą listę jako dokument z linkami.
- **Linki, których nikt nie widział.** Jeśli odpowiedź zawiera link, który nigdzie nie pojawił się podczas analizy, w czacie zobaczysz komunikat z tym linkiem do sprawdzenia.
- **Dokąd trafiają żądania.** Zapytania trafiają do wybranych usług, a strony są pobierane z tego komputera. Jeśli żadna usługa nie jest zaznaczona, agent korzysta z plików projektu i Twoich serwerów MCP.

## Co jeszcze potrafi agent

Każda z tych funkcji ma swoje miejsce w ustawieniach, podane w nawiasie razem z tym, czy na początku jest włączona. Wyszukiwarka ustawień znajduje je po nazwie i po słowie „Eksperymentalne”, czyli nazwie strony, na której były wcześniej. Sama ta strona pojawia się tylko wtedy, gdy coś naprawdę jest wypróbowywane.

### Odpowiedzi

- **Uczciwe podsumowanie** (Ustawienia → Agent, wł.). Wiersz pod każdą odpowiedzią mówi, co sama aplikacja zapisała o turze, cokolwiek twierdzi odpowiedź: sprawdzono po ostatniej zmianie (z liczbą testów, które przeszły), sprawdzenie nie przeszło, sprawdzano przed ostatnią zmianą, zmian nie sprawdzono, wynik jest nieznany albo odpowiedź została urwana. Za sprawdzenia uznawane są znane programy do testów, lintery, kontrola typów i budowanie, własne sprawdzenie projektu oraz polecenia, które tam wymienisz; zmiany w samych dokumentach nie wymagają żadnego. Gdy nie da się ustalić, jak sprawdzenie się skończyło, wiersz mówi to wprost, zamiast zgadywać. Kliknij wiersz, aby zobaczyć po kolei wszystkie zmiany i sprawdzenia, a każde z nich prowadzi do swojego wywołania w czacie; pod ostatnią odpowiedzią przycisk prosi agenta o sprawdzenie lub poprawę. Żaden model nie jest pytany, więc nic to nie kosztuje. „Mów agentowi, gdy zmiany nie zostały sprawdzone” (wył.) robi to bez Twojego udziału, raz na każdą Twoją wiadomość. Ten sam wiersz trafia do Twoich kanałów powiadomień, do stanu uruchomienia webhooka jako `facts` i na bloki schematu.
- **Sprawdzenie przed odpowiedzią** (Ustawienia → Agent). Projekt ma polecenia, które mówią, czy praca w nim jest w porządku, na przykład `ruff check .` i `pytest -q`; ustaw je w menu czatu („Sprawdzenie projektu…”) lub tam. Bez poleceń nie ma sprawdzenia. Gdy agent kończy turę w tym projekcie (domyślnie tylko wtedy, gdy zmienił pliki), aplikacja uruchamia je po kolei, zanim tura zostanie uznana za zakończoną. Jeśli któreś nie przejdzie, jego wynik trafia do agenta, który poprawia i jest sprawdzany ponownie, tyle razy, na ile pozwolisz; odpowiedź zawiera wtedy wynik, a powiadomienia, kolejka i webhooki na niego czekają. Wiersz będący adresem `http(s)` to Twoje własne sprawdzenie: aplikacja wysyła tam projekt i zmienione pliki w JSON, a `{"ok": false, "output": "…"}` uznaje za niepowodzenie. Polecenia są Twoje i działają z Twoimi prawami; model nigdy ich nie pisze i nie są przenoszone w pliku ustawień.
- **Usuwaj z odpowiedzi przypadkowe obce litery** (Ustawienia → Generowanie, wył.). Modele lokalne czasem wtrącają chińskie słowo, cyrylicę albo przecinek pełnej szerokości do odpowiedzi pisanej w innym języku. Aplikacja rozpoznaje takie słowo po tym, co piszesz w czacie: pismo, którym piszesz, jest Twoje, więc czytający po chińsku zachowuje swoje znaki. Cytat z rozmowy, tłumaczenie po dwukropku, kod i osobny wiersz pozostają nietknięte. „Tylko informuj” wymienia pod odpowiedzią to, co znaleziono. „Usuwaj” urywa odpowiedź tuż przed takim słowem i pozwala modelowi kontynuować od tego miejsca: słowo nie trafia ani do czatu, ani do historii, a interpunkcja pełnej szerokości jest zamieniana na zwykłą na miejscu. Słowo, które model pisze ponownie w tym samym miejscu, zostaje, a komunikat pod odpowiedzią o tym informuje.
- **Podobnie wyglądające litery w wywołaniach.** W trybie „Usuwaj” wywołanie, którego nazwa pliku lub polecenie zawiera litery innego alfabetu wyglądające jak sąsiednie (`соnfig.py` z cyrylickim „о”), jest raz wstrzymywane, z nazwą w prawdopodobnie zamierzonej postaci. To samo wywołanie powtórzone zostaje wykonane, podobnie jak wywołanie dla pliku, który naprawdę tak się nazywa.
- **Jak kontynuowana jest urwana odpowiedź.** „Samą odpowiedzią” wymaga serwera, który kontynuuje rozpoczętą odpowiedź, jak llama.cpp: nic nie jest czytane ponownie. „Notatką dla modelu” działa na każdym serwerze. Statystyki liczą takie słowa według modeli.
- **Szybciej kompresuj długi czat** (Ustawienia → Agent, wył.). Gdy kontekst jest kompresowany, model pisze podsumowanie jego starszej części. Zwykle dostaje tę część jako osobną rozmowę, którą serwer modelu czyta od początku. Po włączeniu tej opcji model jest pytany na końcu ostatniego żądania samego czatu: serwer, który ma rozmowę w pamięci podręcznej, czyta tylko pytanie, a pamięć podręczna czatu zostaje na miejscu. Gdy w kontekście nie ma już miejsca albo model wywoła narzędzie zamiast pisać, podsumowanie powstaje w zwykły sposób. Krok kompresji w czacie podaje, którego sposobu użyto i ile tokenów przeczytano od nowa. Działa przy włączonej automatycznej kompresji i dla /compact.
- **Pomoc silniejszego modelu** (Ustawienia → Inne modele, wył.). Praca idzie na Twoim modelu, a gdy utknie, aplikacja proponuje zapytać silniejszy. Kieruje się własnymi zapisami, a nie słowami odpowiedzi: to samo sprawdzenie nie przeszło trzy razy, choć za każdym razem coś zmieniono (coraz mniej błędów to postęp), pięć wywołań z rzędu się nie udało, zadziałała ochrona przed zapętleniem, sprawdzeniu projektu skończyły się próby albo cel trzy razy uznano za nieosiągnięty, a nic się nie zmieniło. Poprosić może też sam model, a także Ty, z menu czatu. Karta mówi, kogo zapytać, dlaczego, ile to mniej więcej kosztuje i ile wydano z limitu miesięcznego, i pokazuje dokładny tekst, który wyjdzie: podsumowanie najwyżej około 12 tysięcy tokenów z zadaniem, tym, czego próbowano, ostatnim błędem, zmianami i fragmentami plików, zawsze bez sekretów, cokolwiek mówią inne ustawienia. Silniejszy model niczego nie uruchamia ani nie zmienia; jego rada trafia na koniec czatu jako zwinięty wiersz, więc Twój serwer zachowuje pamięć podręczną, a dalej pracuje Twój model. Po dwóch radach do jednego zadania agent ma przestać próbować i powiedzieć wprost, gdzie utknął. Wybierz model (dowolny z sekcji „Inne modele”; własny serwer nic nie kosztuje), kiedy pytać (za każdym razem Ciebie, samodzielnie w granicach limitów albo tylko na Twoją prośbę w czacie; gdy przy komputerze nikogo nie ma, pyta tylko tryb „samodzielnie”) oraz limity na czat, dzień i miesiąc w dolarach, a dla modelu o nieznanej cenie liczbę zapytań dziennie. Dopóki to jest włączone, limity obowiązują także płatne modele, które agent wywołuje sam. Wydatki widać w koszcie czatu i w osobnym wierszu statystyk.

### Zadania, czujki i telefon

- **Kolejka zadań** (Ustawienia → Harmonogram, wł.). „Zadania” na pasku bocznym to lista tego, co agent robi jedno po drugim, każde we własnym czacie: tekst (może zaczynać się od Twojego polecenia), folder projektu, model i tryb uprawnień. Uruchom teraz albo o ustalonej godzinie i możesz odejść: zadanie, które się nie uda, zostaje odnotowane i zaczyna się następne, a zadanie, którego agent prosi o zgodę, jest odkładane dla Ciebie, podczas gdy kolejka idzie dalej; w obu przypadkach można wybrać zatrzymanie i czekanie. Podsumowanie pokazuje, co stało się z każdym zadaniem (zrobione, czeka na Ciebie, nie udało się), z przyciskami „Odpowiedz” i „Ponów”. Kolejka działa, dopóki aplikacja jest otwarta, i przetrwa jej ponowne uruchomienie; zadanie, które trwało w chwili zamknięcia, jest oznaczone jako zatrzymane.
- **Tablica zadań** (Ustawienia → Harmonogram, wł.). Druga zakładka okna „Zadania” pokazuje czaty w kolumnach według tego, co teraz robią: w kolejce, pracują (z używanym narzędziem i listą zadań agenta jako paskiem postępu), czekają na Ciebie, zakończone (ze zmienionymi plikami i wynikiem sprawdzenia projektu). Zgodę daje się na samej karcie, gdy pokazuje ona wszystko, co zostałoby uruchomione; długie polecenie lub wywołanie MCP z argumentami zatwierdza się w czacie. Każda karta otwiera swój czat.
- **Czujki** (Ustawienia → Harmonogram, wł.). „Czujki” na pasku bocznym zbierają to, czego aplikacja pilnuje sama: stronę lub miejsce na niej, kanał wiadomości, wartość z odpowiedzi JSON, folder, to, czy serwer odpowiada, polecenie, narzędzie Twojego własnego serwera MCP. Patrzy i porównuje zwykły kod, dzień i noc, dopóki aplikacja jest otwarta, i daje znać tylko wtedy, gdy stanie się to, o co prosisz: w aplikacji, w Telegramie i innych Twoich kanałach, zadaniem dla agenta, schematem lub akcją pokazaną raz. Możesz też poprosić o czujkę agenta w nowym czacie: znajduje źródło, czyta je i dopiero wtedy czujka powstaje. Zob. [WATCHERS.en.md](WATCHERS.en.md).
- **Strona dla telefonu** (Ustawienia → Telefon, wył.). Aplikacja udostępnia małą stronę w Twojej sieci lokalnej (port 8765, jeśli go nie zmienisz): czaty i to, co każdy z nich robi, prośba o zgodę, na którą można odpowiedzieć, wiadomość do agenta, zatrzymanie tury, zmienione pliki i przywrócenie plików tury. Otwórz na telefonie pokazany tam adres albo jego kod QR i wpisz kod parowania: sześć cyfr, ważnych pięć minut i tylko dla jednego telefonu. Sparowany telefon zachowuje dostęp, dopóki nie odbierzesz mu go w tym samym miejscu; „Tylko podgląd” odrzuca wszelkie zmiany z telefonu. Strona używa zwykłego HTTP i jest przeznaczona dla Twojej własnej sieci, nie dla internetu: nie przekierowuj jej portu.

### Dokumenty, strony i modele

- **Biblioteka projektu** (Ustawienia → Dogłębna analiza, wł.). „Biblioteka” na pasku bocznym przechowuje dokumenty, na podstawie których agent odpowiada: PDF, Word (`.docx`), tekst, Markdown i strony WWW (pobierane ponownie co dzień lub co tydzień, jeśli tak ustawisz). Dodaj pliki lub folder, upuść pliki na okno albo wklej adres; każdy dokument jest czytany fragmentami, które zachowują swoją stronę i nagłówek. Gdy są w niej dokumenty, agent dostaje `library_search`, `library_read` i `library_list`; to, z czego korzysta, cytuje jako `[1]`, a cytowane fragmenty widać pod odpowiedzią z dokumentem i stroną. Szuka się po słowach (bez modelu), po znaczeniu (wektory z podanego przez Ciebie adresu embeddingów w formacie OpenAI, na przykład llama.cpp z `--embedding` lub Ollama) albo na oba sposoby; okno ma pole, w którym można to wypróbować. Biblioteka jest przechowywana z danymi aplikacji, osobna dla każdego folderu projektu; zeskanowany PDF bez tekstu nie jest czytany.
- **Czytanie stron przez ukryty Chrome** (Ustawienia → Dogłębna analiza, wył.). Narzędzie `http_request` serwera **network** dostaje parametr `render`: strona, która wróciła pusta lub prosi o JavaScript, otwiera się w ukrytym Chrome (albo Edge, Chromium), który wykonuje jej skrypty. Model ma najpierw próbować bez tego. Każde żądanie strony, także skrypty, ramki i przekierowania, przechodzi to samo sprawdzenie adresu co żądania samego agenta: metadane chmury są zawsze blokowane, ten komputer i sieć lokalna tylko za Twoją zgodą; sprawdzenie samo rozwiązuje każdą nazwę, na nowo przy każdym połączeniu. Chrome uruchamia się przy pierwszej takiej stronie, bez karty graficznej, i zamyka się po dwóch minutach bez żadnej. Z `session_id` pliki cookie są zachowywane między takimi wywołaniami, osobno od zwykłych. Zamiast wbudowanego Chrome możesz podać adres własnego serwera z API Firecrawl (`leanpage serve`, Firecrawl) i jego klucz: wtedy aplikacja sprawdza adres strony, a Twój serwer to, co strona wczytuje.
- **Modele dla tego komputera, przez agenta** (Ustawienia → Serwery modeli, wł.). Agent dostaje dwa narzędzia: jedno mówi, które modele pasują do tego komputera i co już na nim jest, drugie pobiera model i go uruchamia. Pobieranie czeka na Twoją zgodę, a karta pokazuje rozmiar i folder. Narzędzia są w czatach rozpoczętych po włączeniu; w trakcie czatu jego narzędzia się nie zmieniają.

### Bezpieczeństwo

- **Ukrywaj sekrety przed modelem** (Ustawienia → Blokady → Sekrety, wył.). Klucze, tokeny i hasła w tym, co jest wysyłane do modelu, są zastępowane zamiennikami. Model pracuje z nimi, nie widząc wartości; zanim wartość trafi do polecenia, na stronę lub do nowego pliku, aplikacja Cię pyta. Ukrywane są znane formaty kluczy, wartości ustawień o nazwach takich jak PASSWORD lub api_key oraz Twoja własna lista. Domyślnie dotyczy to tylko modeli poza tym komputerem i jego siecią lokalną; możesz włączyć to także dla lokalnych. Informacja pod odpowiedzią mówi, ile wartości ukryto.
- **Pytaj, gdy dane mogłyby wyciec** (Ustawienia → Uprawnienia, wył.). Czat, który czytał treści z zewnątrz (internet, MCP, przeglądarka) i dotykał prywatnych danych (`.ssh`, `.env`, klucze), pyta przed wywołaniem, które wysyła coś na zewnątrz, także przy pełnym dostępie.
- **Ochrona przed poleceniami ukrytymi w tekście** (Ustawienia → Uprawnienia, wył.). Strony, wyniki wyszukiwania, wyniki MCP i odczytane pliki docierają do modelu między znacznikami mówiącymi, że to dane, a nie instrukcje. Zmniejsza to ryzyko, że model posłucha ukrytego w nich polecenia, ale go nie wyklucza.
- **Ścisłe blokady** (Ustawienia → Blokady, wył.). Gdy działa polecenie agenta, sam system odmawia dostępu do zamkniętych plików. Zob. [LOCKS.en.md](LOCKS.en.md).

## Pamięć i instrukcje

**Pamięć** (na pasku bocznym) to wszystko, co agent przechowuje między czatami: informacje o Tobie i Twoich projektach, sprawdzone fakty o narzędziach, błędy i wnioski. Każda notatka mówi, z jakiego czatu i projektu pochodzi, kiedy powstała i ile razy pomogła. Karty pokazują notatki o Tobie i ogólne, notatki otwartego projektu, nieużywane od ponad 90 dni oraz dawne.

- **Jak długo notatka jest ważna.** Zawsze, do określonego dnia albo tylko dla zadania jednego czatu; kliknij termin, aby go zmienić. Notatkę dla zadania widać tylko w jej czacie, a kończy się, gdy czat zostanie usunięty albo milczy od 14 dni.
- **Nieaktualna.** Notatka oznaczona jako nieaktualna, zastąpiona przez agenta lub taka, której minął termin, trafia na kartę **Dawne**. Agent już jej nie widzi, możesz ją przywrócić, a zostaje wymazana po tylu dniach, przez ile kosz przechowuje czaty. „Usuń na zawsze” wymazuje ją od razu.
- **Pod odpowiedzią.** Zwinięty wiersz, na przykład „Z pamięci: 2 notatki”, wymienia notatki, które agent przeczytał w całości, oraz te dołączone do Twojej wiadomości, których słowa weszły do odpowiedzi. Można tam oznaczyć notatkę jako nieaktualną albo powiedzieć, że nie jest dla tego projektu. Wiersz wyłącza się w **Ustawienia → Agent**.
- **Dwie notatki o tym samym.** Gdy agent pisze notatkę podobną do starszej, dowiaduje się o tym i to rozstrzyga. To, co zostawi, strona pokazuje obok siebie. O notatkę ważną zawsze i starszą niż pół roku aplikacja pyta raz, tylko na tej stronie.
- **Uporządkuj** wysyła notatki do modelu czatu w jednym żądaniu, a on wskazuje powtórzenia, sprzeczności i to, co się zestarzało. Nic się nie zmienia, dopóki nie zdecydujesz. W przypadku modelu spoza Twojej sieci aplikacja najpierw pokazuje, ile tokenów to zajmie. Notatki, które powtarzają treść zamkniętych plików, nigdy nie są wysyłane do takiego modelu.
- **Plik** zapisuje całą pamięć w jednym pliku Markdown i wczytuje taki plik. Przy wczytywaniu najpierw widać, co zostałoby dodane, każda notatka do ostatniego słowa; zaznacz te, które chcesz. Te, które już tu są, się nie powtarzają.
- **Inne projekty.** Notatki projektu, którego folder zmienił nazwę, został przeniesiony lub usunięty, czekają na osobnej karcie; przenieś je pojedynczo lub wszystkie naraz do otwartego projektu.

Do promptu systemowego trafiają tylko zasady prowadzenia notatek. Lista tytułów trafia do agenta z Twoją pierwszą wiadomością, a potem z kolejnymi, gdy lista się zmieni. Dawniej tytuły były częścią promptu systemowego, a każda nowa notatka zmuszała serwer do odczytu całego kontekstu od nowa. Poprzedni wariant jest w **Ustawienia → Agent** („Tytuły notatek w prompcie systemowym”). Agent sam pobiera treść notatki. Po włączeniu „Dołączaj notatki do wiadomości” notatki z podobnymi słowami są automatycznie dołączane. Agent widzi termin notatki, jej datę i nazwę projektu, z którego pochodzi, ale nie widzi ścieżek ani innych czatów. Domyślnie agent prowadzi notatki bez pytania o zgodę. Włącz pytanie w **Ustawienia → Agent**.

**Umiejętności** (**Ustawienia → Umiejętności**). Umiejętność to folder z `SKILL.md` i polami frontmatter `name`, `description` oraz opcjonalnym `disable-model-invocation`. Zainstaluj przyciskiem „Z folderu…”, „Z pliku ZIP…” albo linkiem GitHub do repozytorium (`https://github.com/owner/repo`), jego folderu (`…/tree/main/skills/name`) lub samego `SKILL.md`. Pobierane są tylko foldery umiejętności. Przy zainstalowanym Git aplikacja klonuje z `--depth 1 --filter=blob:none --sparse` i stosuje `sparse-checkout` do potrzebnych folderów. Listę pobiera z drzewa repozytorium bez plików. Bez Git odczytuje drzewo przez API GitHub i pobiera tylko potrzebne pliki. Jeśli w źródle jest kilka umiejętności, wszystkie odpowiednie są instalowane, pozostałe wymieniane jako pominięte. Istniejącą nazwę można nadpisać tylko przyciskiem „Zastąp”. Aplikacja tylko kopiuje pliki, bez uruchamiania zawartości. Odrzuca wpisy archiwum poza folderem i ogranicza wielkość i liczbę plików.

Umiejętności trafiają do folderu głównego `~/.agent_sim/skills`. W „Zaawansowane: gdzie instalować” możesz wybrać **folder testowy** (`skills-test` w folderze danych), folder silnika `agent_sim/skills` lub **własny folder** przez „Wybierz folder”. Folder testowy lub własny jest dołączany do silnika jako dodatkowy. Możesz sprawdzić umiejętność na czacie, potem wybrać folder główny i zainstalować ją tam. Lista pokazuje źródło umiejętności. Jeśli umiejętność o tej samej nazwie z folderu o wyższym priorytecie ją przesłania (główny > testowy > silnika), jest oznaczona jako „ukryto”. Możesz wyświetlić `SKILL.md`, otworzyć folder i usunąć umiejętność dwoma kliknięciami. Interfejs nie usuwa umiejętności z folderu silnika. Silnik czyta je przy starcie, więc zmiany obowiązują od następnej wiadomości.

**Dwa rodzaje pamięci agenta.** Notatnik jest na informacje prawdziwe w wielu projektach: kim jesteś, Twoje preferencje i środowisko, zachowanie narzędzi, gdzie czego szukać i wnioski z przyczyną. Wyniki wywołań, logi, wersje i jednorazowe błędy nie są tam zapisywane, ponieważ się starzeją, a pojedynczy błąd może się nie powtórzyć. Informacje dotyczące jednego projektu agent zapisuje w jego `AGENTS.md` (lub istniejącym `Agent.md` albo `CLAUDE.md`): układ projektu, sposób budowania i sprawdzania, kontekst bieżącego zadania, sprawdzone metody i pułapki. Jeśli plik istnieje, agent ma go przeczytać przed pracą. Jeśli nie, ma go utworzyć, gdy pojawi się coś do zapamiętania. Wyłącz to przełącznikiem „Notatki o projekcie w pliku AGENTS.md” w **Ustawienia → Agent**. Prompt zawiera tylko informację, czy plik jest, więc edycja pliku nie unieważnia pamięci podręcznej promptu.

**Osobny notatnik dla każdego projektu** (**Ustawienia → Agent**, „Notatki o projekcie (przechowuje je aplikacja)”, wł.). Oprócz wspólnego notatnika agent prowadzi notatnik dla projektu, w którym pracuje. Zapisuje w nim, czego się dowiedział o kodzie i zadaniu, podjęte decyzje i ich przyczyny, gdzie co znaleźć, co już zrobiono i co jeszcze zostało. Notatki są dostępne po skróceniu kontekstu i w kolejnych czatach tego samego projektu. Czat w drzewie roboczym korzysta z notatnika swojego projektu. `AGENTS.md` pozostaje krótkim podręcznikiem w projekcie. Notatnik jest przechowywany w folderze danych aplikacji i nie dodaje plików do projektu. Gdy oba notatniki są włączone, ich narzędzia przyjmują parametr `scope` (`project` lub `global`), wyszukiwanie obejmuje oba notatniki, a tytuły z obu są dołączane do Twojej wiadomości. Na stronie „Pamięć” każdy z nich ma swoją kartę.

**Instrukcje projektu** to reguły w `AGENTS.md` (też `Agent.md` lub `CLAUDE.md`): jak budować, w jakim stylu pracować i czego nie dotykać. W oknie odczytasz lub utworzysz plik, napiszesz go ręcznie lub zlecisz agentowi. Dołączanie do kontekstu włączysz w tym oknie lub w **Ustawienia → Agent**. Jego tekst trafia do promptu systemowego w postaci z początku czatu. Gdy plik zmieni się później, agent dostaje zmiany z twoją następną wiadomością, a serwer zachowuje pamięć podręczną rozmowy.

## Języki, skróty i liczba klatek

Interfejs obsługuje 15 języków: angielski, rosyjski, ukraiński, polski, niemiecki, francuski, hiszpański, portugalski, chiński, koreański, wietnamski, hindi, bengalski, arabski i urdu. Po arabsku i w urdu całe okno jest odwrócone od prawej do lewej; kod, konsola, różnice, ścieżki i bloki schematu pozostają od lewej do prawej, a każda wiadomość trzyma się swojego języka. Tłumaczenia są w [sim_gui/frontend/locales](../sim_gui/frontend/locales), a źródłem jest `en.json`. Dla nowego języka skopiuj `en.json`, nazwij plik kodem języka, np. `pt-BR.json`, przetłumacz wartości i wpisz nazwę języka w `languageName`. Po uruchomieniu język pojawi się w ustawieniach. Brakujący klucz jest pobierany z angielskiego słownika. Formy liczby mnogiej to obiekty z kluczami form języka (`one`, `few`, `many`, `other`, a w arabskim także `zero` i `two`). Sekcja `errors` tłumaczy komunikaty Pythona.

Narzędzie tłumaczeń [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` sprawdza obecność wszystkich ciągów z `en.json`, tych samych podstawień `{...}` i wymaganych form liczby mnogiej. To samo sprawdza test.
- `python scripts/locales.py missing <folder>` tworzy jeden plik na język z nieprzetłumaczonymi ciągami po angielsku, do osobnego przetłumaczenia.
- `python scripts/locales.py merge <folder>` włącza przetłumaczone pliki z powrotem w kolejności kluczy z `en.json`.

Karty zgody oraz pozostałe teksty silnika (pytania, komunikaty i tekst w konsoli) są w języku interfejsu. Karta pokazuje szczegóły wywołania, czyli narzędzie, jego argumenty i różnice w pliku. Objaśnienia klawiszy z silnika są wyświetlane jako podpowiedzi na przyciskach. Tekst od prawej do lewej (arabski i urdu) wyświetla się poprawnie w wiadomościach i polu wpisywania w każdym języku interfejsu. Sam układ nie jest jeszcze odwrócony dla arabskiego i urdu.

Skróty zmienisz w **Ustawienia → Skróty klawiszowe**. Domyślnie:

- `Enter` wysyła wiadomość lub uzupełnienie bieżącego zadania.
- `Shift+Enter` wstawia nowy wiersz.
- `Ctrl+N` tworzy nową sesję w bieżącym obszarze.
- `Ctrl+K` przeszukuje sesje i ich zawartość.
- `Ctrl+B` ukrywa lub pokazuje pasek boczny.
- `Ctrl+,` otwiera ustawienia.
- `Ctrl+Shift+E` otwiera panel projektu.
- `Ctrl+P` zatrzymuje bieżącą turę.
- `Escape` zamyka menu lub okno dialogowe albo czyści wybór czatów.
- `Ctrl+Shift+P` otwiera paletę poleceń.
- `F1` pokazuje ściągę skrótów.
- `Ctrl+F` w oknie ustawień otwiera wyszukiwanie ustawień.
- `Alt+↑` / `Alt+↓` przechodzi do poprzedniej lub następnej wiadomości.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` przechodzi do następnej lub poprzedniej karty nad czatem.
- ``Ctrl+` `` przełącza między czatem i jego konsolą, także w nowym czacie.
- `↑` / `↓` w pustym polu przywołują wcześniejsze wiadomości czatu.
- `1`–`9` wybierają odpowiedź na pytanie agenta, gdy kursor nie jest w polu wiadomości.
- `Ctrl+click` i `Shift+click` pozwalają wybrać kilka czatów.

Częstotliwość odświeżania strumienia (5–60 kl./s) ustawisz w **Ustawienia → Wygląd**.

Wpisanie `/` pokazuje polecenie aplikacji `/goal` (zob. „Cel”) i polecenia oryginalnego silnika: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session` oraz `/subagents`. Przed uruchomieniem polecenia zatrzymaj aktywną turę. Zwykły tekst zostanie wysłany jako uzupełnienie zadania.

**Własne polecenia** (**Ustawienia → Polecenia**). Polecenie to nazwa i tekst z miejscami na to, co wpiszesz po nazwie: `{{args}}` to wszystko, `{{1}}` i `{{2}}` to pojedyncze słowa (cudzysłów trzyma kilka razem), `{{2|main}}` daje wartość domyślną, a `{{project}}`, `{{file}}`, `{{date}}` to folder czatu, otwarty plik i dzisiejsza data. Polecenie wysyła swój tekst do czatu, wstawia go do pola wprowadzania do dokończenia, rozpoczyna z nim nowy czat albo każe agentowi przekazać go podagentowi. Czat pokazuje wiersz tak, jak go wpisano. Własne polecenie ma pierwszeństwo przed umiejętnością o tej samej nazwie i można je wysłać, gdy agent pracuje.

## Dostępność

**Ustawienia → Dostępność** działa na każdym motywie, jasnym i ciemnym. Zmianę widać od razu, a zachowuje ją **Zapisz**.

- **Rozmiar i litery.** Skala interfejsu, rozmiar tekstu, odstęp między wierszami i trzy czcionki dołączone do aplikacji: Atkinson Hyperlegible dla słabowidzących, Andika z prostymi literami dla uczących się czytać i OpenDyslexic przy dysleksji. Jeśli w czcionce brakuje liter twojego języka, strona to powie.
- **Wysoki kontrast.** Czarne na białym lub białe na czarnym, tekst co najmniej 7:1. Włącza się sam, gdy prosi o to system.
- **Kolory dla daltonistów.** Niebieski zamiast zielonego i pomarańczowy zamiast czerwonego, zawsze ze znakiem obok.
- **Bez animacji.** Nic się nie kręci ani nie miga, a GIF pokazuje pierwszą klatkę. Włącza się samo, gdy prosi o to system.
- **Dźwięki.** Jeden, gdy potrzebna jest twoja odpowiedź, drugi, gdy agent skończył, także przy otwartym oknie.
- **Tryb dla leworęcznych.** Jeden przełącznik ustawia panel boczny po prawej, a panel projektu, krzyżyki kart i drugi czat po lewej. Każdą część można wybrać osobno.
- **Klawisze dla jednej ręki.** Drugie klawisze dla głównych działań pod lewą lub prawą ręką; zwykłe działają nadal. Listę pokazuje `F1`.
- **Klawiatura i czytnik ekranu.** Strzałki chodzą po menu, kartach i listach, `Esc` oddaje fokus, `Delete` zamyka kartę nad czatem, a ukryty wiersz mówi, kiedy agent pracuje, potrzebuje odpowiedzi, skończył lub zatrzymał się z błędem.

Co sprawdzono i co jeszcze nie działa, po angielsku: [docs/ACCESSIBILITY.en.md](ACCESSIBILITY.en.md).

## Okno aplikacji i renderowanie

Interfejs otwiera się w oknie aplikacji Chrome bez kart i paska adresu. Jeśli nie ma Chrome, używa Edge, który jest częścią Windows. Wybierz ręcznie przez `--browser chrome` lub `--browser edge`. Chrome jest pierwszy, ponieważ Edge dodaje elementy nad stroną: przycisk Copilot przy pisaniu, menu przy zaznaczaniu i propozycje tłumaczenia. W osobnym profilu aplikacji są wyłączone, ale aktualizacje Edge mogą je przywracać. Twoja zwykła przeglądarka i jej ustawienia pozostają bez zmian. Python pozostaje backendem, a procesy agenta, pliki, ustawienia i klucze działają jak wcześniej. Strona łączy się z nim lokalnym WebSocketem na `127.0.0.1`. Dostęp chroni jednorazowy token i sprawdzenie origin. Zamknięcie okna kończy aplikację, chyba że włączono „Działaj po zamknięciu okna” (**Ustawienia → Ikona zasobnika**). Gdy działają agenci, okno poprosi o potwierdzenie.

W Qt WebEngine trzeba wybierać między szybkością a bezpiecznym renderowaniem:

| Okno 2546×1318 (ekran 4K, 150%) | Od kliknięcia do obrazu: ustawienia | Panel | Przewijanie | Pamięć wideo |
| --- | --- | --- | --- | --- |
| Qt, renderowanie programowe | 709 ms | 230 ms | skokami | 0 MB |
| Qt, GPU (D3D11 lub Vulkan) | 70 ms | 58 ms | płynnie | **wyciek 12,7–25 MB na klatkę** |
| Edge | poniżej 16 ms | poniżej 16 ms | 144 kl./s, p95 7,3 ms | 290 MB, stabilnie |

Wyciek występuje w pustym `QWebEngineView` w Qt 6.10.3 i 6.12.0 oraz przez QML `WebEngineView`, czyli w samym Qt WebEngine. W 24 sekundy animacji zabrał 15 GB. W Edge po 30 sekundach ciągłego przesyłania i przewijania użycie pamięci wideo wzrosło o 5 MB.

**Ustawienia → Wygląd → Przyspieszenie sprzętowe** wyłącza GPU, jeśli pamięć jest potrzebna lokalnemu modelowi. Interfejs zwolni.

Zapasem jest wbudowane okno Qt z renderowaniem programowym. Włącza się samoczynnie bez Edge i Chrome lub przez `--qt-window`. `tests/qt_vram_runner.py --backend auto` sprawdza, czy nowsza wersja Qt naprawiła wyciek. `AGENT_SIM_GPU=1` włącza GPU w tym oknie tylko do tej kontroli.

Inne zmiany wydajności: wskaźniki animują się skokowo, strumień przesyła tylko zmiany, Markdown przebudowuje tylko nieukończony koniec odpowiedzi, zapis SQLite jest poza wątkiem Qt, a wiersze zwiniętych grup narzędzi powstają przy pierwszym rozwinięciu.

## Ikona zasobnika i własne ikony

**Ustawienia → Ikona zasobnika.** Ikona Workroom Agent przy zegarze jest domyślnie włączona. Kliknij, aby wyświetlić okno. Menu zawiera „Pokaż Workroom Agent”, nowy czat, ustawienia, bieżący stan agentów (pracują, czekają na odpowiedź lub polecenia w tle), własne pozycje i „Zakończ Workroom Agent”. Zamknięcie podczas pracy agentów wymaga potwierdzenia.

- **Działaj po zamknięciu okna** (wył.). Po zamknięciu okna agenci i zaplanowane zadania nadal działają. Otwórz okno ponownie z ikony zasobnika. Gotowe odpowiedzi i pytania przychodzą jako powiadomienia.
- **Własne pozycje menu** mają nazwę i działanie: otwarcie nowego czatu z tekstem w polu wiadomości, uruchomienie zaplanowanego zadania, otwarcie linku (http/https) lub folderu, karty ustawień albo czatu. Polecenie dla zamkniętego okna wykona się po otwarciu.
- **Ponowne uruchomienie** wyświetla działające okno zamiast otwierać drugą kopię.

**Ustawienia → Ikony.** Zastąp dowolną ikonę interfejsu własnym SVG, także na pasku bocznym, pod polem wpisywania, w menu, wiadomościach lub ustawieniach. **Logo aplikacji** zostaje ikoną okna, paska zadań, zasobnika i karty, a wewnątrz aplikacji zastępuje iskrę. Importowane są tylko kształty (do 64 KB). Skrypty, style, odnośniki zewnętrzne i procedury obsługi zdarzeń są odrzucane. Kolory pliku pozostają. Ikona bez koloru używa koloru tekstu. „Przywróć standardową ikonę” i „Przywróć wszystkie standardowe” cofają podmiany.

## Ustawienia i dane

Ustawienia interfejsu są osobne od CLI. W Windows folder danych otworzysz przez **Ustawienia → O aplikacji → Otwórz folder danych**. Domyślnie używa ścieżki Qt `AppLocalDataLocation`, zwykle `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # ustawienia i chroniony klucz interfejsu
├── agent-sim.log           # wyjście aplikacji uruchomionej bez konsoli (poprzedni log: agent-sim.old.log)
├── agent-sim.ico           # ikona skrótu z „O aplikacji”
├── sessions.sqlite3        # historia, bloki odpowiedzi, szkice i metadane
├── interface-profile-*/    # osobny profil okna: rozmiar i położenie
├── notebook.sqlite3        # wspólny notatnik agenta
├── projects/               # notatnik agenta dla każdego projektu (<id>/notebook.sqlite3)
├── tool_catalog.json       # pamięć podręczna listy narzędzi
├── programs/               # programy bezpieczeństwa: programs.json, a dla każdego dziennik, znaleziska i dowody
└── runtime/
    └── <session-id>/
        ├── project.txt     # osobna ścieżka uruchomieniowa projektu
        ├── memory.json     # migawka pamięci oryginalnego silnika
        ├── owned-mcp.json  # serwery MCP utworzone przez agenta w tej sesji
        ├── research-notes.json # ustalenia z analizy wraz z cytatami
        ├── outputs/        # pełne wyniki narzędzi i obrazy
        └── core/           # dziennik wywołań, plany i kopie zapasowe
```

Nowy klucz API podany w interfejsie Windows jest szyfrowany przez Windows DPAPI dla bieżącego użytkownika. Klucz nie trafia do JavaScriptu ani do eksportu sesji. Możesz zostawić pole puste, aby zachować poprzedni klucz albo pozwolić silnikowi użyć własnego `config.ini` lub zmiennych środowiskowych. Historia rozmów i wyniki narzędzi są przechowywane lokalnie jako zwykły tekst.

Ustawienia agenta działają od następnej tury. Zmiana połączenia, modelu lub ustawień agenta restartuje proces i wczytuje zapisaną pamięć. Wskazany w ustawieniach Python ma pierwszeństwo. W przeciwnym razie używane jest `.venv` interfejsu, a potem Python aplikacji.

## Struktura projektu

```text
agent_sim_gui/
├── main.py                 # punkt startowy aplikacji
├── start.bat               # uruchomienie Windows bez konsoli (pythonw)
├── start-console.bat       # uruchomienie z konsolą, aby zobaczyć wyjście
├── setup.bat               # instalacja w oddzielnym środowisku
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # uruchamianie, zapasowe okno Qt i ikona
│   ├── web_host.py         # okno Chrome/Edge, lokalny WebSocket i strony
│   ├── bridge.py           # dozwolone operacje RPC, sesje, zmiany strumienia i import
│   ├── terminal_host.py    # konsole czatów po stronie aplikacji: strona i narzędzia agenta
│   ├── tray.py             # ikona zasobnika, menu i powiadomienia przy zamkniętym oknie
│   ├── screen_ask.py       # pytania o ekran: klawisz, kto patrzy, czat; rysują je screen_layer.py i screen_card.py
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, zatrzymywanie i diagnostyka
│   │   ├── worker.py       # adapter istniejącego agent_sim
│   │   ├── desktop_tools.py # pauza, notatnik, MCP sesji i reguły MCP
│   │   ├── research_tools.py # narzędzia analizy: wyszukiwanie, strony jako tekst i notatki
│   │   ├── script_guard.py # obce pisma w odpowiedzi i podobnie wyglądające litery w wywołaniach
│   │   ├── mcp_background.py # wywołania MCP jako zadania silnika w tle
│   │   ├── turn_timeline.py # oś czasu tury: model, narzędzia, oczekiwanie i podagenci
│   │   ├── hunk_review.py  # przegląd fragmentów edycji przed zapisem
│   │   ├── user_hooks.py   # polecenia hooków przed i po wywołaniach
│   │   ├── command_snapshots.py # kopie plików przed poleceniami konsoli (ukryte Git czatu)
│   │   ├── slot_keeper.py  # pamięć czatu na dysku llama.cpp, gdy slot zajmuje coś innego
│   │   ├── subagents.py    # obserwacja oryginalnego wykonawcy podagentów
│   │   └── browser_server.py # start oryginalnej przeglądarki MCP z lokalnym serwerem pośredniczącym
│   ├── services/
│   │   ├── settings.py     # ustawienia interfejsu i odczyt konfiguracji CLI
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, Kosz, codzienne kopie i konwersja zdarzeń na historię
│   │   ├── search.py       # wyszukiwanie we wszystkich czatach i filtry
│   │   ├── terminal.py     # konsola czatu: powłoka, kolejka, wejście i zatrzymywanie
│   │   ├── stats.py        # statystyki wszystkich czatów: dni, modele i długie tury
│   │   ├── voice.py        # nagrywanie głosu dla lokalnego serwera rozpoznawania
│   │   ├── turns.py        # pliki tury i ich cofanie
│   │   ├── goals.py        # /goal: polecenie, sprawdzanie celu i kontynuacja
│   │   ├── icons.py        # oczyszczanie własnych ikon SVG i logo
│   │   ├── shortcut.py     # skrót Windows bez konsoli
│   │   ├── export.py       # eksport czatu jako Markdown i HTML
│   │   ├── notifications.py # wysyłanie powiadomień do Telegrama
│   │   ├── extensions.py   # rozszerzenia: manifesty, przykłady i dokumentacja
│   │   ├── cli_import.py   # pełne czaty z archiwów konsoli
│   │   ├── transfers.py    # eksport i import Desktop, zrzuty bez dziennika
│   │   ├── instructions.py # plik instrukcji projektu
│   │   ├── notebook.py     # notatki agenta: terminy, pochodzenie, dawne
│   │   ├── research.py     # usługi wyszukiwania, strony jako tekst i profile analizy
│   │   ├── scripts.py      # które pisma są własne czytelnika i gdzie inne jest potknięciem
│   │   ├── media.py        # multimedia w odpowiedziach: typ pliku po zawartości, bilety, pliki z sieci
│   │   ├── mcp.py          # konfiguracja MCP i reguły uprawnień
│   │   ├── workspace.py    # odczyt plików, Git i lista modeli
│   │   ├── changes.py      # migawki i różnice względem rozpoczęcia sesji
│   │   ├── outputs.py      # pełne wyniki, strony kontekstu i obrazy
│   │   └── browser.py      # dostęp Pythona do lokalnego pośrednika MCP
│   └── frontend/
│       ├── index.html      # szkielet interfejsu
│       ├── styles.css      # wygląd, motywy i rozmiary
│       ├── app.js          # powłoka, działania, panele i aktualizacja zmian
│       ├── sidebar.js      # drzewo obszarów i czatów
│       ├── controls.js     # okna dialogowe i strony ustawień
│       ├── research.js     # Ustawienia → Dogłębna analiza i lista profili w menu „Opcje”
│       ├── features.js     # przełącznik z ustawieniami pod nim, na stronie, do której należy
│       ├── experimental.js # Ustawienia → Eksperymentalne: tylko to, co jest wypróbowywane
│       ├── media.js        # multimedia w odpowiedziach i podgląd
│       ├── transcript.js   # stabilne węzły wiadomości, strumieniowy Markdown
│       ├── select.js       # listy rozwijane w stronie
│       ├── browser.js      # wbudowany widok i sterowanie przeglądarką MCP
│       ├── icons.js        # wbudowane ikony SVG i zastępowanie ich własnymi
│       ├── personal.js     # strony „Ikona zasobnika” i „Ikony”
│       ├── workbench.js    # lista zadań, konspekt czatu i profile ustawień
│       ├── split.js        # drugi czat lub podagent obok głównego
│       ├── terminal.js     # karta „Konsola”
│       ├── chataids.js     # „Zapytaj o to”, ścieżki jako linki, skróty i kolejność kart
│       ├── stats.js        # strona „Statystyki”
│       ├── voice.js        # wprowadzanie głosowe: nagrywanie WAV 16 kHz
│       ├── locales/        # tłumaczenia
│       └── vendor/         # lokalne Marked i DOMPurify oraz ich licencje
├── scripts/
│   ├── locales.py          # sprawdzanie tłumaczeń, eksport braków i scalanie
│   └── recover_chats.py    # wyszukiwanie i przywracanie usuniętych czatów z kopii bazy
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # usługi, rzeczywisty silnik, Qt i interfejs przeglądarkowy
```

HTML/CSS/JavaScript wyświetlają interfejs. Python obsługuje uruchamianie, procesy agenta, uprawnienia, pliki, ustawienia, klucze i przechowywanie. Do uruchomienia nie potrzeba Node.js, npm ani budowania frontendu. Rust nie jest potrzebny, ponieważ za opóźnienie odpowiadało renderowanie, a nie kod aplikacji.

## Funkcje

- Strumieniowana odpowiedź rzeczywistego `AgentModel`. Serie wywołań i rozumowania zwijają się do kolejnych bloków. Zwykły tekst rozdziela serie. Narzędzia mają ikony tematyczne, pełne wyniki ładowane na żądanie i obrazy.
- Tryby z `agent_sim/models`: `agent`, `chat`, `debug`, `orchestrator` i inne wykryte foldery z `run.py`.
- Kilka jednoczesnych sesji z osobnymi procesami, uprawnieniami, pamięcią, plikami uruchomieniowymi i połączeniami MCP.
- Wznawianie zapisanych rozmów po zamknięciu aplikacji i automatyczne usuwanie nadmiarowych bezczynnych procesów z pamięci.
- Załączniki tekstowe z wybranego projektu: do 8 plików, 500 KB na plik i 700 000 znaków na wiadomość z załącznikami.
- Wybór modelu z `/v1/models` albo wpisanie dowolnego identyfikatora.
- Uprawnienia `default`, `acceptEdits`, `plan` i `bypassPermissions` są egzekwowane przez oryginalny silnik. Tryb można zmienić podczas pracy. W „Pełny dostęp” (`bypassPermissions`) aplikacja nie pyta także o ścieżki poza obszarem izolacji. Silnik sprawdza je oddzielnie od trybu, więc aplikacja Desktop sama odpowiada na te żądania. Jeśli karta zgody jest otwarta, zmiana trybu zamyka ją z udzieleniem zgody. Własne reguły pytania nadal obowiązują.
- Zatrzymywanie tury lub pojedynczego narzędzia i doprecyzowanie zadania podczas pracy.
- Podsumowanie zmian sesji: pliki, wiersze, znaki i szczegółowe różnice. Punktem odniesienia jest migawka sprzed pierwszej tury. Osobno dostępny jest Git / HEAD.
- Podagenci: włączanie, narzędzia, MCP, prośby o zgodę, ograniczenie uprawnień i równoległość.
- Wbudowana przeglądarka z tymi samymi stronami, kartami i plikami cookie, którymi steruje agent. Włącz MCP, wybierz **browser** i kliknij „Uruchom przeglądarkę” w karcie „Przeglądarka”.
- Katalog umiejętności, ustawienia RAG, thinking, pamięci, kontekstu, vision i równoległości narzędzi.

## Sprawdzanie

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

Testy interfejsu wymagają Google Chrome lub, gdy go nie ma (jak na CI), Chromium z Playwright. Zainstaluj przez `python -m playwright install chromium`. Strony testowe wyłączają politykę bezpieczeństwa, aby działało oczekiwanie Playwright. Osobny test sprawdza, że prawdziwa strona używa tej polityki. Testy integracyjne używają prawdziwego sąsiedniego `agent_sim` i deterministycznego lokalnego serwera testowego zgodnego z OpenAI. Nie wywołują produkcyjnego API ani nie zużywają tokenów modelu.

Osobne sprawdzenia rzeczywistego okna Qt:

| Polecenie | Co sprawdza |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | Stabilność węzłów przy 200 aktualizacjach, listę rozwijaną i menu kontekstowe. |
| `tests/qt_repaint_runner.py --output <folder>` | Ponowne rysowanie przełączników bez drugiej akcji użytkownika. |
| `tests/qt_artifact_runner.py --output <folder>` | Artefakty szybkiego klikania: białe błyski na rzeczywistym ekranie i stare piksele po pełnym przerysowaniu. |
| `tests/qt_perf_runner.py --output <folder>` | Liczbę klatek, opóźnienie wątku Qt, zmianę czatu i pamięć. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Opóźnienie od faktycznego kliknięcia i przewijania do nowych pikseli w oknie Qt. |
| `tests/qt_vram_runner.py --backend auto` | Wyciek pamięci wideo na klatkę w Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Opóźnienie kliknięcia, płynność przewijania i pamięć w oknie Edge. |
| `tests/browser_vram_runner.py --output <folder>` | Stabilność pamięci wideo Edge przy długim strumieniu. |

## Ograniczenia obecnej wersji

Widoki plików i różnic są do odczytu. Edycje wykonuje agent. Nie wdrożono uruchamiania w chmurze ani tworzenia PR.

Obsługa modelu, bazy RAG i poszczególnych serwerów MCP zależy od konfiguracji silnika i dostępności usług.

Jeśli zewnętrzne narzędzie ignoruje anulowanie, po 6 sekundach aplikacja kończy proces sesji i jego procesy potomne w Windows. Historia interfejsu jest zachowywana. Pamięć agenta jest odtwarzana od ostatniej ukończonej tury.

Główna sprawdzona platforma to Windows z Pythonem 3.13. W Linuxie klucz API przechowuje keyring (KWallet, GNOME Keyring). macOS nie był testowany.
