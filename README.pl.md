<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Aplikacja komputerowa dla agentów AI działających na Twoim GPU.**

Agent do pracy z kodem na lokalnych modelach: czyta Twój kod, edytuje go za Twoją zgodą i wykonuje polecenia.<br>
Utrzymuje pamięć podręczną promptów llama.cpp, dzięki czemu nawet długi czat działa szybko.

**Gotowe ustawienia:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — lub dowolny adres OpenAI-compatible.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-11%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · **Polski** · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Pobierz](#download) · [Co potrafi](#what-it-does) · [Zobacz w akcji](#see-it-work) · [Wszystkie funkcje](#all-features) · [FAQ](#faq)

</div>

<br>

![Jedna wiadomość: agent planuje, edytuje za zgodą, uruchamia testy i podaje wynik](docs/media/hero.gif)

<sub>Jedna wiadomość: plan na podstawie rzeczywistego kodu, lista zadań, edycja z autoryzacją na całą sesję, podgląd każdego polecenia przed uruchomieniem, zaliczone testy i osobna karta dla każdej zmiany. Nagranie pochodzi z aplikacji. Tylko odpowiedzi modelu są przygotowane z góry, żeby film był krótki ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Co potrafi

- **Lokalnie.** Czaty, ustawienia i klucze API są zapisywane na Twoim dysku. Aplikacja łączy się tylko z wybranym przez Ciebie serwerem modelu (llama.cpp, Ollama, Strata lub dowolne API zgodne z OpenAI) i z usługami, które sam włączysz, na przykład z powiadomieniami. Jeśli poprosisz o własny model, aplikacja pobierze też silnik z GitHub i model z Hugging Face, i to dopiero po naciśnięciu przycisku, który podaje ich rozmiar.
- **Szybko na jednym GPU.** Agenci często zmuszają serwer modelu do ponownego czytania całej rozmowy. Workroom Agent utrzymuje ten sam początek promptu w kolejnych zapytaniach: etap planowania go współdzieli, lista narzędzi się nie zmienia, a historia przechowuje każdą wiadomość tak, jak przeczytał ją serwer. llama.cpp i Strata korzystają z pamięci podręcznej, a każda odpowiedź pokazuje, ile tokenów z niej pochodziło.
- **99% z pamięci podręcznej, zmierzone na OpenRouter.** Sprawdzone 16 grudnia 2026 roku: z 617 mln tokenów wejściowych wysłanych jednego dnia 611 mln pochodziło z pamięci podręcznej, a tylko 6,13 mln przeczytano od nowa. Powód jest ten sam co w przypadku modeli lokalnych: historia przechowuje każdą wiadomość tak, jak przeczytał ją dostawca, a prompt systemowy się nie zmienia. Ponadto każdy czat wysyła do OpenRouter własny `session_id`, dzięki któremu zostaje u dostawcy, który ma jego pamięć podręczną. Claude oraz Qwen u Alibaby korzystają z pamięci podręcznej tylko wtedy, gdy prosi o to zapytanie; aplikacja prosi o to sama.
- **99,4% z pamięci podręcznej, także w API samego Anthropic.** Zmierzone na Claude Fable 5.2 w ciągu godziny pracy 15 grudnia 2026 roku: z 32,6 mln tokenów wejściowych 32,4 mln (99,4%) przeczytano z pamięci podręcznej, 0,2 mln (0,6%) było nowych i zapisano je w niej dla następnego zapytania, a tylko 118 tokenów (0,0004%) przeczytano bez pamięci podręcznej. Aplikacja stawia znacznik pamięci podręcznej Claude na końcu każdego zapytania, więc następne znajduje tam wszystko, co było przed nim.
- **Zgody i cofanie.** Edycje i polecenia mogą czekać na Twoją zgodę. Możesz przeglądać zmiany fragment po fragmencie, cofnąć całą turę (razem z tym, co zmieniły jej polecenia) i ustawić reguły dla każdego narzędzia: zezwalaj, pytaj lub odmawiaj.
- **Do dopasowania.** Motywy, ikony, rozszerzenia z własnymi kartami i panelami oraz hooki przed wywołaniami narzędzi i po nich. Interfejs jest dostępny w 15 językach.
- **Powiadomienia.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, e-mail, Lark, Feishu, Mattermost lub webhook. Na prośby o zgodę i pytania możesz odpowiedzieć z ntfy, Matrix, Zulip, Telegrama albo z własnego serwera. Nowa usługa to jeden plik w Pythonie.
- **Automatyzacja.** Webhooki uruchamiają agenta z CI, crona lub dowolnego skryptu. Schematy łączą kilku agentów w jeden przepływ, na przykład programistę i recenzenta na innym modelu. Webhook może uruchomić cały schemat, w którym zgłoszenie błędu serwera prowadzi do poprawki, a ta zostaje zrecenzowana, sprawdzona, wypchnięta i wdrożona, kiedy śpisz. `--server` uruchamia wszystko bez okna.

<a name="see-it-work"></a>
## Zobacz w akcji

### Gotowość w pół minuty

Przy pierwszym uruchomieniu wybierasz język i wygląd, model oraz folder roboczy. Aplikacja wykrywa llama.cpp, Strata, Ollama, LM Studio, vLLM lub Jan uruchomione na Twoim komputerze. Może też połączyć się z usługą w chmurze (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral i inne). Sprawdza wtedy Twój klucz przed zapisaniem.

![Pierwsze uruchomienie: język, serwer modelu wykryty na komputerze, folder i pierwsze zadanie](docs/media/setup.gif)

### Serwer modelu uruchamiany przez aplikację

Wybierz silnik i gotowe ustawienie: jeden czat z całym kontekstem, kilka czatów i podagenci, mało pamięci wideo albo tylko procesor. Aplikacja znajduje program, pokazuje modele, które już są na komputerze (modele samej Strata, Ollama, pliki GGUF z LM Studio, Hugging Face i twoich folderów, każdy z plikiem analizy obrazów), i pisze polecenie, które uruchomi. Uruchamia serwer, czeka, aż odpowie, i zatrzymuje go przy zamknięciu aplikacji.

![Serwer modelu: gotowe ustawienie, model z tego komputera, jego nazwa w Strata, uruchomienie](docs/media/servers.gif)

### Wspólna konsola agenta i użytkownika

Każdy czat ma własną powłokę (PowerShell w Windows, bash w Linuxie), nawet nowy czat przed pierwszą wiadomością. Uruchom polecenie, a agent zobaczy je z następną wiadomością. Jego polecenia trafiają do tej samej powłoki i możesz je obserwować na bieżąco.

![Uruchamiasz polecenie, a agent kontynuuje w tej samej konsoli](docs/media/console.gif)

### Agent rysuje to, czego nie da się wyrazić słowami

Poproś o opcje, a agent narysuje je bezpośrednio w odpowiedzi, w kolorach Twojego motywu. Może narysować makietę, diagram lub mały wykres albo pokazać warianty obok siebie. Przycisk na rysunku wstawia wybraną opcję do pola wiadomości, aby można ją było wysłać. Rysunek działa w piaskownicy bez dostępu do aplikacji ani internetu. Kod można wyświetlić jednym kliknięciem.

![Dwa układy tabeli narysowane w odpowiedzi. Kliknięcie jednego wstawia wybór do pola wiadomości](docs/media/visuals.gif)

### Analiza, która najpierw pokazuje plan

Włącz analizę i zadaj pytanie, które wymaga źródeł. Przed wyszukiwaniem agent pokazuje plan: jak zrozumiał pytanie, co ustali i gdzie będzie szukać. Możesz zacząć, wybrać inną szczegółowość albo napisać, co zmienić. Potem wysyła kilka zapytań naraz, do wbudowanych usług, Twojego SearXNG lub płatnego API, czyta strony jako tekst, zapisuje ustalenia z cytatami, które aplikacja sprawdza na stronie, i odpowiada, powołując się na to, co przeczytał.

![Pytanie, plan analizy, kilka zapytań naraz, przeczytane strony i odpowiedź ze źródłami](docs/media/research.gif)

### Każdy podagent we własnej karcie

Przekazuj części zadania podagentom. Każdy ma własną rozmowę we własnej karcie. Możesz śledzić, jak czyta i analizuje, gdy główny agent czeka, albo pozwolić mu działać w tle. Główny agent zbiera wyniki. Gdy w llama.cpp są włączone sloty, podagent zajmuje wolny slot lub pamięć podręczna czatu zostaje na ten czas zapisana na dysku serwera. Dzięki temu nie trzeba ponownie przetwarzać czatu.

Podagent, który utknie, najpierw pyta głównego agenta. Ten odpowiada na podstawie czatu. Do Ciebie trafiają tylko pytania, których nie zdoła rozstrzygnąć. Podagent może też pracować na innym modelu z **Ustawienia → Inne modele**, na innym serwerze lub u innego dostawcy, w takiej samej osobnej karcie.

![Dwóch podagentów sprawdza pracę: jeden uzyskuje odpowiedź od głównego agenta, a drugi pracuje na modelu innego dostawcy](docs/media/agents.gif)

### Schematy: narysuj zespół agentów

Rysuj bloki planowania, pisania kodu i sprawdzania. Każdy może mieć własny prompt systemowy, narzędzia (wszystkie, tylko do odczytu, wybrane lub żadne), MCP i podagentów. W ustawieniach zaawansowanych bloku wybierzesz też model i dostawcę, poziom rozumowania, temperaturę i inne parametry, serwery i narzędzia MCP oraz liczbę dozwolonych podagentów. Połącz bloki i opisz własnymi słowami, kiedy praca ma przebiegać danym połączeniem, na przykład „testy nie przechodzą” lub „układ się zmienił”. Blok odczytuje warunek i wybiera drogę. Możesz też użyć szablonu: zawsze, gdy pewny, gdy niepewny lub gdy coś się pojawia w tekście. Główny blok porównuje wynik z kryteriami ukończenia i odsyła pracę do poprawek, aż te kryteria zostaną spełnione. Może wznowić rozmowę bloku albo zacząć ją od nowa. Karta „Meta” na schemacie określa warunki ukończenia, sprawdzenia przed zakończeniem i kolejne działania: powiadomienie, commit, wypchnięcie zmian lub wdrożenie. Nieudane sprawdzenie, na przykład test, wraca wraz z wynikiem do wybranego bloku.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Schemat: warunek połączenia zapisany własnymi słowami, sprawdzanie na osobnym modelu i przebieg ukończony po jednej poprawce](docs/media/schemes.gif)

### Każdy agent dostaje tylko to, czego potrzebuje

W schemacie każdy blok ma własne narzędzia, serwery MCP, model i uprawnienia. W tym przykładzie agent wyszukujący informacje ma dostęp do internetu przez serwer network. Z narzędzi tego serwera ma dostęp tylko do `http_request`. Za jego pomocą czyta aktualną dokumentację usługi. Agent piszący kod nie ma dostępu do internetu ani do MCP. Korzysta wyłącznie z przydzielonych narzędzi do pracy z plikami. Gdy potrzebuje czegoś z sieci, pyta agenta wyszukującego informacje, który znajduje odpowiedź i ją przekazuje. W ten sam sposób możesz zezwolić na wysyłanie danych na zewnątrz tylko blokowi, który sprawdza, czy można je bezpiecznie wysłać.

![Agent wyszukujący informacje ma dostęp do internetu, a agent piszący kod go nie ma. Ten drugi pyta, a pierwszy czyta aktualną dokumentację i odpowiada](docs/media/access.gif)

<sub>Na potrzeby nagrania strona z dokumentacją jest udostępniana z tego komputera. Żądanie pobrania strony przechodzi przez serwer network dołączony do aplikacji.</sub>

### Webhooki: agent na wezwanie

Webhook ma własny adres i token, folder oraz instrukcje. Wyślij na jego adres wiadomość i pliki przez `curl`, CI lub procedurę obsługi błędów skryptu, a agent zacznie pracę. Po zakończeniu aplikacja może utworzyć commit i wypchnąć zmiany, wykonać polecenie i powiadomić Cię na telefonie. Prośby o zgodę w trakcie pracy trafiają do kanałów dwukierunkowych. Na serwerze `main.py --server` działa bez okna. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Nieudane nocne zadanie wywołuje webhook, agent naprawia kod, a przed edycją i wypchnięciem zmian pyta na telefonie przez ntfy](docs/media/automation.gif)

<sub>Telefon jest nałożony na nagranie. Pokazuje dane wysłane przez aplikację na lokalny serwer ntfy. Odpowiedzi z przycisków przechodzą przez ten sam serwer, tak jak w aplikacji ntfy.</sub>

### Serwer, który sam się naprawia: webhook uruchamia schemat

Webhook może uruchomić schemat zamiast pojedynczego agenta. O 3 nad ranem parser na Twoim serwerze przestaje działać, a procedura obsługi błędów wysyła jego log do webhooka. Schemat przejmuje zadanie i pracuje we własnym folderze. Agent odpowiedzialny za poprawkę znajduje przyczynę w logu i naprawia kod. Główny blok sprawdza poprawkę, a uruchomienie parsera służy za test. Jeśli test się nie powiedzie, zadanie wraca do agenta odpowiedzialnego za poprawkę wraz z danymi wyjściowymi parsera. Następnie schemat wypycha poprawkę, ponownie wdraża parser na serwerze i powiadamia Cię na telefonie, co się zepsuło i jakie działania podjął. Nikt nie musi czuwać. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Parser na serwerze przestaje działać i wysyła swój log. Schemat naprawia kod, sprawdza poprawkę, uruchamia parser, wypycha i wdraża zmiany oraz wysyła powiadomienie na telefon](docs/media/oncall.gif)

<sub>Terminal serwera i telefon nałożono na nagranie. Widać na nich rzeczywiste dane wyjściowe parsera przed poprawką i po niej oraz to, co aplikacja wysłała na lokalny serwer ntfy.</sub>

### Zmiana zdania? Cofnij całą turę

Każda tura zachowuje kopie plików, które zmieniła. Przejrzyj zmiany i przywróć poprzedni stan dwoma kliknięciami. Późniejsze tury też zostaną cofnięte, a agent otrzyma informację o przywróceniu plików.

![Pliki tury, różnice w pliku i cofnięta tura](docs/media/undo.gif)

### Wszystkie zmiany na widoku

Przeglądaj zmienione w danej turze pliki wiersz po wierszu, względem początku czatu lub Git. Zatwierdzaj edycje pojedynczo, fragmentami lub dla całej sesji.

![Zmiany sesji i różnice w pliku](docs/media/changes.png)

### Na co poszedł czas?

Oś czasu tury najpierw mówi to słowami: na co tura czekała najdłużej i który krok zajął najwięcej czasu. Potem wymienia kroki tury, każdy z czasem trwania i miejscem na osi czasu; krótkie kroki i podagenci otwierają się kliknięciem. Widok szczegółowy, który wybierasz w ustawieniach, ma więcej liczb: osobny pasek dla agenta i każdego podagenta, powiększenie do pojedynczego kroku i pamięć podręczną serwera dla każdego z nich.

![Oś czasu tury: najdłuższe czekanie opisane słowami, podział czasu i kroki tury, każdy w swoim miejscu na osi czasu](docs/media/timeline.png)

### Wygląd dopasowany do Ciebie

Zmieniaj motywy jednym kliknięciem i obserwuj czat za oknem ustawień. Dodaj własną animację SVG, GIF lub WebP na czas rozumowania modelu lub pracy narzędzia.

![Przegląd motywów, a po nim własna animacja rozumowania](docs/media/customize.gif)

### Interfejs w Twoim języku

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt i 中文.

![Interfejs kolejno we wszystkich piętnastu językach](docs/media/languages.gif)

<a name="download"></a>
## Pobierz

Gotowe pakiety są na **[stronie wydań](https://github.com/NjProVk/workroom-agent/releases/latest)**. Zawierają Pythona i wszystkie składniki potrzebne aplikacji.

| System | Plik | Uruchomienie |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Zainstaluj na swoim koncie bez praw administratora. Aplikacja pojawi się w menu Start i aktualizuje się w miejscu. |
| Windows bez instalacji | `WorkroomAgent-<version>-windows-x64-portable.zip` | Rozpakuj w dowolnym miejscu i uruchom `Workroom Agent.exe`. |
| macOS 11+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Przeciągnij *Workroom Agent* do folderu Programy. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Nadaj uprawnienie do wykonania przez `chmod +x` i uruchom. |
| Linux x64, folder | `WorkroomAgent-<version>-linux-x64.tar.gz` | Rozpakuj i uruchom `./workroom-agent`. `./install-desktop-entry.sh` dodaje aplikację do menu. |
| Dowolny system, lekki pakiet | `WorkroomAgent-<version>-source.zip` | Około 2 MB. Wymaga Pythona 3.11+. Uruchom `setup`, a potem `start` w `app/`. |

Plik `SHA256SUMS.txt` obok pakietów zawiera sumy kontrolne wszystkich plików. Pakiety nie są jeszcze podpisane. Windows może wyświetlić komunikat *System Windows ochronił ten komputer* (**Więcej informacji → Uruchom mimo to**). W macOS przy pierwszym uruchomieniu kliknij aplikację prawym przyciskiem i wybierz **Otwórz**.

Każdy plik ma też poświadczenie pochodzenia od GitHuba: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` potwierdza, że zbudował go workflow wydań tego repozytorium.

**Potrzebujesz też** Google Chrome lub Microsoft Edge, ponieważ okno aplikacji otwiera się w jednej z tych przeglądarek. Jeśli nie ma żadnej z nich, aplikacja używa wbudowanego okna. Potrzebny jest też model: `llama-server` z [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio lub dowolne API zgodne z OpenAI.

**Przy pierwszym uruchomieniu** kreator pyta o język i wygląd, wykrywa serwer modelu na komputerze lub łączy się z chmurą z użyciem Twojego klucza i pyta o folder roboczy. Możesz wrócić do kreatora przez **Ustawienia → Połączenie**. Aplikacja codziennie sprawdza, czy w GitHub Releases jest nowa wersja. Tę funkcję możesz wyłączyć w **Ustawienia → O aplikacji**. Instalator Windows aktualizuje aplikację w miejscu, zachowując czaty i ustawienia. **Ustawienia → Profile** pozwalają wyeksportować ustawienia do jednego pliku bez kluczy, aby przenieść je na inny komputer.

<details>
<summary><b>Uruchomienie z kodu źródłowego</b></summary>

Silnik jest częścią repozytorium (`agent_sim/`), więc jeden klon zawiera wszystko.

W Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # tworzy .venv i instaluje zależności aplikacji oraz silnika
.\start.bat      # otwiera Workroom Agent
```

W macOS lub Linuxie:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # tworzy .venv z Pythonem 3.11+ (na Macu najpierw brew install python@3.12)
./start.sh       # otwiera Workroom Agent
```

Na Macu **Ustawienia → O aplikacji → Utwórz skrót** umieszcza *Workroom Agent.app* w folderze Programy, gdzie znajdą go Launchpad i Spotlight. W skrótach klawiszowych ⌘ pełni rolę Ctrl. W Windows ten sam przycisk dodaje aplikację do menu Start.

```powershell
.\start-console.bat    # uruchamia z oknem konsoli, aby wyświetlać dane wyjściowe
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # wbudowane okno Qt zamiast Chrome/Edge
```

Pliki wydań są budowane poleceniem `python packaging/build_bundle.py full` na każdym systemie. Dla lekkiego archiwum używane jest `source`. Plik `.github/workflows/release.yml` buduje wszystkie warianty po dodaniu tagu wersji.

</details>

<details>
<summary><b>Konsola bez okna</b></summary>

Ta sama instalacja może działać jako agent terminalowy. `--cli` uruchamia konsolę silnika w bieżącym terminalu, w folderze, z którego wydano polecenie. Qt się nie ładuje.

```powershell
.\start-cli.bat                 # z klonu (./start-cli.sh na macOS i Linuxie)
.\start-cli.bat --mode chat     # wszystkie argumenty trafiają do konsoli. --help wyświetla ich listę
workroom-cli.cmd                # w pakietach Windows obok Workroom Agent.exe
```

W pakietach dla macOS i Linuxa uruchom aplikację z `--cli` (`./workroom-agent --cli` lub `Workroom Agent.app/Contents/MacOS/Workroom Agent --cli`). Konsola czyta dane połączenia z `agent_sim/config.ini` lub `~/.agent_sim/config.ini`. Aby utworzyć konfigurację, skopiuj `agent_sim/config.ini.example`. Przy gotowym pakiecie używaj `~/.agent_sim/config.ini`, ponieważ aktualizacja zastępuje folder aplikacji.

</details>

<a name="all-features"></a>
## Wszystkie funkcje

<details>
<summary><b>Czaty i obszary robocze</b></summary>

- Obszary robocze z nazwą, co najmniej jednym folderem i czatami, wyświetlane w drzewie.
- Wiele czatów naraz, każdy z własnym procesem silnika, uprawnieniami, pamięcią i połączeniami MCP.
- Dwa czaty obok siebie, spis treści długiego czatu, zakładki i wyszukiwanie we wszystkich czatach z filtrami.
- Edycja, usuwanie i ponowne wysyłanie wiadomości. Rozgałęzianie czatu od dowolnej wiadomości. Ponowne generowanie odpowiedzi z zachowaniem wcześniejszych wariantów.
- „Zapytaj o to”: zaznacz fragment odpowiedzi, aby zacytować go w następnej wiadomości.
- Wizualizacje w odpowiedziach, w tym makiety, diagramy i małe wykresy w kolorach Twojego motywu, z przyciskami wstawiającymi odpowiedź do pola wiadomości.
- Multimedia w odpowiedziach: obraz, GIF, wideo lub dźwięk, które agent wskazuje ścieżką albo linkiem, są pokazywane w czacie i otwierają się większe po kliknięciu. GIF-y mogą stać w miejscu do chwili otwarcia; plik z sieci jest pobierany tylko wtedy, gdy na to pozwolisz.
- Ścieżki w odpowiedziach są linkami. Otwierają plik w odpowiednim wierszu lub widok zmian.
- Przeciąganie i wklejanie obrazów oraz plików.
- Import sesji z terminala silnika i eksport czatu w Markdown lub HTML.
- Usunięte czaty trafiają do kosza. Baza jest kopiowana codziennie.

</details>

<details>
<summary><b>Praca agenta</b></summary>

- Tryby uprawnień: pytanie przed zmianami, akceptowanie edycji, tylko planowanie lub pełny dostęp. Reguły zezwalania, pytania i odmawiania.
- Krótki opis celu każdego polecenia napisany przez agenta, widoczny nad poleceniem w czacie, na liście poleceń w tle i na karcie zgody.
- Etap planowania przed każdą turą, w którym agent może czytać projekt. Można włączać go dla poszczególnych wiadomości.
- Aktualizowana na bieżąco lista zadań agenta nad polem wiadomości.
- `/goal <condition>` prowadzi pracę tura po turze, aż weryfikacja potwierdzi spełnienie warunku.
- Podagenci w tle lub po kolei, każdy we własnej karcie i z własną rozmową. Do podagenta można pisać, gdy pracuje: pod jego rozmową jest pole, a wiadomość przeczyta, gdy skończy bieżący krok.
- Wiadomości wysyłane podczas pracy agenta czekają na koniec jego kroku. Przycisk **Wyślij teraz** wysyła je od razu.
- „Zatrzymaj rozumowanie” dla modelu, który analizuje zbyt długo. Model kontynuuje na podstawie dotychczasowych ustaleń.
- Umiejętności: `/skill-name task` uruchamia zainstalowaną umiejętność z Twoją wiadomością, a `/skills` wyświetla listę.
- Własne polecenia z ukośnikiem (Ustawienia → Polecenia): nazwa i tekst z miejscami na to, co wpiszesz po nim. Polecenie wysyła tekst, wstawia go do pola wiadomości, zaczyna z nim nowy czat albo przekazuje go podagentowi.
- Serwery MCP, w tym dostęp do internetu (strony WWW jako oczyszczony tekst, API i DNS) oraz przeglądarka sterowana przez agenta. Możesz obserwować pracę przeglądarki i przejąć sterowanie.
- Hooki uruchamiają Twoje skrypty przed wywołaniami narzędzi lub po nich, by sprawdzić lub odrzucić wywołanie, zmienić argumenty albo uruchomić linter.
- Cofanie tury przywraca pliki zapisane przez agenta i te zmienione przez jego polecenia. Ukryte repozytorium Git każdego czatu przechowuje kopie. `.git` Twojego projektu pozostaje nietknięty.
- Wspólny notatnik agenta dla wszystkich czatów, osobny notatnik dla każdego projektu oraz instrukcje projektu w `AGENTS.md`.
- Analiza: agent wysyła kilka zapytań jednocześnie, czyta strony, zapisuje notatki z cytatami sprawdzanymi przez aplikację i powołuje się na przeczytane źródła. Dostępne są profile do pytań technicznych, naukowych, bieżących wiadomości i innych tematów, wbudowane wyszukiwarki (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) oraz własne usługi, takie jak Twoja instancja SearXNG lub płatne API. Przed pierwszym wyszukiwaniem agent pokazuje plan (jak zrozumiał pytanie i co ustali) i czeka na Twoją odpowiedź.
- Funkcje eksperymentalne (Ustawienia → Eksperymentalne), każda wyłączona, dopóki jej nie włączysz: obce pisma usuwane z odpowiedzi już w trakcie ich spływania (chińskie lub cyrylickie słowo, które model lokalny wtrąca w innym języku), a wywołanie, którego nazwa pliku lub polecenie zawiera podobnie wyglądające litery innego alfabetu, jest raz wstrzymywane; kolejka zadań, które agent wykonuje jedno po drugim, z podsumowaniem; tablica czatów według tego, co robią; własna kontrola projektu (linter, testy, budowanie) na końcu tury, a to, co nie przeszło, wraca do agenta; wiersz pod odpowiedzią mówiący, co sprawdzono po ostatniej zmianie, co nie przeszło i czego nie zrobiono, według zapisów samej aplikacji, bez pytania modelu; biblioteka projektu z PDF, Word, Markdown i stron WWW, którą agent przeszukuje i cytuje; strona dla telefonu w twojej sieci; klucze i hasła ukryte przed modelami spoza komputera; podsumowanie przy kompresji pisane we własnym zapytaniu czatu z pamięci podręcznej; czytanie stron, które potrzebują JavaScriptu, przez ukryty Chrome, przy czym każde zapytanie strony jest sprawdzane jak zapytania samego agenta.
- Zaplanowane zadania i powiadomienia na pulpicie.

</details>

<details>
<summary><b>Powiadomienia, webhooki i schematy</b></summary>

- Kanały powiadomień: Telegram, ntfy, Gotify, Pushover, Slack, Discord, poczta elektroniczna (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip i uniwersalny webhook JSON z własnym szablonem treści żądania. Dla każdego kanału można wybrać zdarzenia: ukończenie lub błąd tury, prośba o zgodę, pytanie, wiadomość agenta, zadanie webhooka lub schemat.
- Kanały dwukierunkowe przekazują agentowi odpowiedzi: ntfy (przyciski), Matrix (słowa lub 👍 / 👎), Zulip (słowa), Telegram (przyciski i odpowiedzi) oraz Twój serwer (przez uniwersalny webhook). Kanały jednokierunkowe tylko odbierają. Liczy się pierwsza odpowiedź z dowolnego kanału.
- Własny kanał to plik w Pythonie w folderze kanałów. Jego pola tworzą formularz w ustawieniach ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). „Skopiuj przewodnik dla AI” przygotowuje instrukcję, z której AI może napisać plik.
- Webhooki z własnym tokenem, folderem, instrukcjami i trybem uprawnień. Po wykonaniu można utworzyć commit Git lub wypchnąć zmiany, uruchomić polecenie i wysłać powiadomienie. Dostępny jest adres statusu i `--server` dla maszyny bez ekranu ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Schematy łączą warunkami bloki z własnymi promptami, narzędziami, MCP i podagentami. Główny blok sprawdza wynik i odsyła pracę do poprawek. Można ustawić limit kroków oraz działania po zakończeniu ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Modele lokalne</b></summary>

- Własny model jednym kliknięciem: aplikacja dobiera wersję silnika i model do karty graficznej i pamięci tego komputera, pobiera je (przerwa ani pauza nic nie tracą), sprawdza ich SHA-256, uruchamia model i prosi go o odpowiedź oraz wywołanie narzędzia. Silnik, jego wersję, model, foldery i lustro Hugging Face można zmienić.
- Serwery modeli uruchamiane przez aplikację (Ustawienia → Serwery modeli): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM albo własne polecenie, z gotowymi ustawieniami. Program i modele są wyszukiwane na tym komputerze, plik analizy obrazów modelu trafia razem z nim, a serwer jest sprawdzany, aż odpowie.
- Żądanie planowania powtarza żądanie wykonania, więc oba korzystają z tej samej pamięci podręcznej serwera.
- Historia przechowuje każdą wiadomość tak, jak przeczytał ją serwer, z planem i notatkami roboczymi, więc kolejne zapytanie zaczyna się od poprzedniego. Serwery, które trzymają pamięć podręczną tylko tam, gdzie skończyło się zapytanie (Strata, llama.cpp z modelami hybrydowymi), czytają tylko to, co nowe.
- Tryb uprawnień i lista narzędzi wymagających zgody są przesyłane z wiadomością. Odroczone narzędzia są wywoływane przez jedno stałe narzędzie, więc lista narzędzi w prompcie pozostaje stała.
- Sloty llama.cpp: każdy czat zachowuje własny slot, a podagenci zajmują wolne. Z `--slot-save-path` pamięć podręczna czatu jest zapisywana na dysku serwera na czas zajęcia slotu i potem wczytywana.
- Wskaźnik kontekstu korzysta z danych podawanych przez serwer. Kontekst można skracać automatycznie. Jeśli model przestanie odpowiadać, aplikacja przestaje czekać. Po zerwaniu połączenia tura jest ponawiana, w razie potrzeby na modelu zapasowym.
- Kompresja, którą możesz kierować: twoja stała wskazówka, co ma zostać w podsumowaniu, przypięte wiadomości zachowane słowo w słowo i zastąpione wiadomości zapisane w całości w folderze czatu, aby agent mógł do nich zajrzeć.
- Statystyki wszystkich czatów: tokeny, czas i użycie pamięci podręcznej według dni i modeli oraz najdłuższe tury.

</details>

<details>
<summary><b>Interfejs</b></summary>

- 15 języków oraz jasne, ciemne i własne motywy. Możesz wkleić JSON przygotowany przez AI według wbudowanego opisu formatu.
- Własne ikony, logo i animacje (SVG, GIF, WebP lub PNG podczas rozumowania modelu lub pracy narzędzia).
- Rozszerzenia: małe bloki działające w izolacji, z kartą, panelem lub wierszem pod polem wiadomości ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Wprowadzanie głosowe przez własny serwer rozpoznawania mowy (whisper.cpp lub zgodny z OpenAI).
- Odpowiedzi czytane na głos głosami systemu albo przez własny serwer mowy; kod, linki i tabele są pomijane.
- Skróty klawiszowe do wszystkich działań, paleta poleceń i ikona w zasobniku systemowym.

Każdą funkcję zmieniającą działanie agenta możesz wyłączyć w ustawieniach.

</details>

<a name="faq"></a>
## FAQ

**Jakie modele działają?** Dowolne za API zgodnym z OpenAI. Aplikacja jest dostosowana do `llama-server` z llama.cpp i obsługuje jego pamięć promptu, sloty i liczniki tokenów. Ollama, OpenRouter i inne zgodne serwery też działają. Najlepiej sprawdzają się modele, które dobrze wywołują narzędzia, ponieważ agent za ich pomocą edytuje pliki i wykonuje polecenia.

**Gdzie trafia mój kod?** Tylko do skonfigurowanego serwera modelu. Przy lokalnym llama.cpp dane zostają na Twoim komputerze.

**Dlaczego silnik jest osobny?** Silnik (`agent_sim/` w tym repozytorium) może też pracować samodzielnie jako agent konsolowy (`--cli`). Aplikacja uruchamia po jednym procesie silnika na czat i pozostawia jego konfigurację bez zmian.

**Gdzie są moje dane?** W folderze danych aplikacji, który otworzysz przez **Ustawienia → O aplikacji**. Zawiera czaty w SQLite, ustawienia, notatnik i załączniki. Klucz API jest chroniony przez Windows DPAPI lub systemowy pęk kluczy w Linuxie. `scripts/recover_chats.py` wyszukuje czaty usunięte z bazy w kopii folderu.

**A macOS?** Aplikacja działa z `./setup.sh` i `./start.sh` i tworzy własną aplikację w folderze Programy. Nie była jeszcze testowana na prawdziwym Macu, więc informacje o wynikach są mile widziane.

**Czy mogę odpowiadać agentowi z telefonu?** Tak. Po skonfigurowaniu Telegrama, ntfy, Matrixa lub Zulipa w „Ustawienia → Powiadomienia” otrzymasz tam prośby o zgodę i pytania agenta, na które możesz odpowiedzieć. Telefon w twojej sieci może też otworzyć własną stronę (Ustawienia → Eksperymentalne, „Strona dla telefonu”): czaty, potwierdzenia, wiadomość do agenta i zmienione pliki; wchodzi kodem pokazanym na komputerze.

**Czy aplikację testowano z prawdziwym modelem?** Tak, na razie raz. W grudniu 2026 roku uruchomiono ją z lokalnym Qwen4 35B-A3B (Q6, przez Strata na jednej karcie graficznej, około 100 tokenów na sekundę): 23 scenariusze, około stu tur agenta, od zwykłego czatu po zadania z kodem i zgodami, podagentów, serwery MCP, schematy i analizę. Nic się nie wysypało, ale test wykrył 13 błędów. Wszystkie są naprawione. Dwanaście poprawek sprawdzono potem na tym samym modelu. Trzynasta ma tylko test automatyczny. Inne modele, Linux, macOS, kanały powiadomień, webhooki, strona dla telefonu, MCP przeglądarki i głos nie były częścią tego testu. Poza tym autor korzysta z Workroom Agent codziennie, z lokalnymi modelami.

## Znane ograniczenia

- Układ interfejsu nie jest jeszcze odwrócony dla arabskiego i urdu. Tekst wiadomości czyta się od prawej do lewej.
- Zapisywanie pamięci podręcznej czatu na dysk wymaga uruchomienia llama.cpp z `--slot-save-path`. Długie rozmowy zajmują od setek MB do kilku GB.
- Pliki i różnice są tylko do odczytu. Edytuje je agent.
- Schemat wykonuje po jednym bloku naraz. Równoległe gałęzie nie są jeszcze dostępne.
- Obsługa macOS jest przygotowana, ale nie była testowana na prawdziwym Macu.

## Prace nad aplikacją

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # tylko gdy Chrome nie jest zainstalowany
.\.venv\Scripts\python.exe -m pytest -q tests
```

Testy korzystają z rzeczywistego silnika (`agent_sim/`) oraz lokalnego serwera zgodnego z OpenAI z ustalonymi odpowiedziami. Nie wywołują prawdziwego modelu. `scripts/demo/record.py` nagrywa powyższe GIF-y w ten sam sposób i wymaga ffmpeg. Testy silnika: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Przebieg z prawdziwym modelem jest opisany w [FAQ](#faq).

Przed każdym commitem działa sprawdzenie `scripts/check_private.py`. Hook włącza `setup`, a ręcznie można go włączyć poleceniem `git config core.hooksPath .githooks`. Kontrola blokuje umiejętności, narzędzia MCP, `config.ini`, czaty i klucze z folderu silnika oraz pliki zawierające nazwę Twojego folderu domowego.

```text
workroom-agent/
├── main.py                 # punkt wejścia: okno albo --cli dla konsoli (sim_gui/launch.py)
├── agent_sim/              # silnik: agent, jego narzędzia, MCP, umiejętności, podagenci i konsola
├── sim_gui/
│   ├── app.py              # uruchamianie i zapasowe okno Qt
│   ├── web_host.py         # okno Chrome/Edge, lokalny WebSocket i strony
│   ├── bridge.py           # żądania strony, czaty i przesyłanie strumieniowe
│   ├── channel_hub.py      # działanie kanałów powiadomień: karty i odpowiedzi
│   ├── webhooks.py         # serwer webhooków i jego uruchomienia
│   ├── schemes.py          # schematy: bloki, połączenia i główny blok
│   ├── terminal_host.py    # konsole czatów
│   ├── engine/             # proces silnika: worker, kolejka modelu, sloty, hooki, przegląd zmian…
│   ├── services/           # ustawienia, dane, wyszukiwanie, umiejętności, statystyki, głos, konsola, kanały…
│   ├── frontend/           # HTML, CSS i JavaScript interfejsu, tłumaczenia
│   └── builtin_extensions/ # oś czasu tury
├── scripts/                # tłumaczenia, odzyskiwanie czatów, nagrywanie demonstracji, sprawdzanie prywatnych plików
├── docs/                   # przewodnik, formaty rozszerzeń i motywów, architektura, multimedia
├── packaging/              # pakiety wydań na Windows, macOS i Linux
└── tests/
```

HTML, CSS i JavaScript wyświetlają interfejs. Procesy, uprawnienia, pliki, ustawienia, klucze i przechowywanie danych działają w Pythonie. Aplikacja nie wymaga Node.js ani budowania frontendu.

## Tłumaczenia

Teksty interfejsu są w [sim_gui/frontend/locales](sim_gui/frontend/locales), a źródłem jest `en.json`. Aby dodać język, skopiuj `en.json`, nadaj plikowi nazwę zgodną z kodem języka (`pt-BR.json`), przetłumacz wartości i ustaw `languageName`. [scripts/locales.py](scripts/locales.py) dba o kompletność wszystkich języków:

```powershell
python scripts/locales.py check            # sprawdza, czy wszystkie języki mają wszystkie teksty i te same {placeholders}
python scripts/locales.py missing todo     # brakujące teksty po angielsku, plik na każdy język
python scripts/locales.py merge todo       # scala przetłumaczone pliki
```

Szczegółowy przewodnik po wszystkich częściach aplikacji znajdziesz w [docs/GUIDE.pl.md](docs/GUIDE.pl.md).

## Licencja

[Licencja Apache 2.0](LICENSE). Używaj, zmieniaj i udostępniaj, także komercyjnie; zachowaj informacje o prawach autorskich i licencji.
