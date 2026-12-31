<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Aplikacja komputerowa dla agentów AI działających na Twoim GPU.**

Agent do pracy z kodem na lokalnych modelach i przez API w chmurze, od jednego czatu po schematy z wieloma agentami.<br>
Czyta Twój kod, edytuje go za Twoją zgodą i wykonuje polecenia.<br>
Utrzymuje pamięć podręczną promptów, dzięki czemu długi czat pozostaje szybki na Twoim GPU i tani w chmurze.

**Gotowe ustawienia:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — lub dowolny adres OpenAI-compatible.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · **Polski** · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Pobierz](#download) · [Co potrafi](#what-it-does) · [Zobacz w akcji](#see-it-work) · [Wszystkie funkcje](#all-features) · [FAQ](#faq)

</div>

<br>

![Jedna wiadomość: agent planuje, edytuje za zgodą, uruchamia testy i podaje wynik](docs/media/hero.webp)

<sub>Jedna wiadomość: plan na podstawie rzeczywistego kodu, lista zadań, edycja z autoryzacją na całą sesję, podgląd każdego polecenia przed uruchomieniem, zaliczone testy i osobna karta dla każdej zmiany. Nagranie pochodzi z aplikacji. Tylko odpowiedzi modelu są przygotowane z góry, żeby film był krótki ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Co potrafi

- **Lokalnie.** Czaty, ustawienia i klucze API są zapisywane na Twoim dysku. Aplikacja łączy się tylko z wybranym przez Ciebie serwerem modelu (llama.cpp, Ollama, Strata lub dowolne API zgodne z OpenAI) i z usługami, które sam włączysz, na przykład z powiadomieniami. Jeśli poprosisz o własny model, aplikacja pobierze też silnik z GitHub i model z Hugging Face, i to dopiero po naciśnięciu przycisku, który podaje ich rozmiar.
- **Szybko na jednym GPU.** Agenci często zmuszają serwer modelu do ponownego czytania całej rozmowy. Workroom Agent utrzymuje ten sam początek promptu w kolejnych zapytaniach: etap planowania go współdzieli, lista narzędzi się nie zmienia, a historia przechowuje każdą wiadomość tak, jak przeczytał ją serwer. llama.cpp i Strata korzystają z pamięci podręcznej, a każda odpowiedź pokazuje, ile tokenów z niej pochodziło.
- **99% z pamięci podręcznej, zmierzone na OpenRouter.** Sprawdzone 16 grudnia 2026 roku: z 617 mln tokenów wejściowych wysłanych jednego dnia 611 mln pochodziło z pamięci podręcznej, a tylko 6,13 mln przeczytano od nowa. Powód jest ten sam co w przypadku modeli lokalnych: historia przechowuje każdą wiadomość tak, jak przeczytał ją dostawca, a prompt systemowy się nie zmienia. Ponadto każdy czat wysyła do OpenRouter własny `session_id`, dzięki któremu zostaje u dostawcy, który ma jego pamięć podręczną. Claude oraz Qwen u Alibaby korzystają z pamięci podręcznej tylko wtedy, gdy prosi o to zapytanie; aplikacja prosi o to sama.
- **99,4% z pamięci podręcznej, także w API samego Anthropic.** Zmierzone na Claude Fable 5.2 w ciągu godziny pracy 15 grudnia 2026 roku: z 32,6 mln tokenów wejściowych 32,4 mln (99,4%) przeczytano z pamięci podręcznej, 0,2 mln (0,6%) było nowych i zapisano je w niej dla następnego zapytania, a tylko 118 tokenów (0,0004%) przeczytano bez pamięci podręcznej. Aplikacja stawia znacznik pamięci podręcznej Claude na końcu każdego zapytania, więc następne znajduje tam wszystko, co było przed nim.
- **Zgody i cofanie.** Edycje i polecenia mogą czekać na Twoją zgodę. Możesz przeglądać zmiany fragment po fragmencie, cofnąć całą turę (razem z tym, co zmieniły jej polecenia) albo wyłączyć jedną prośbę i zachować wszystko, co było po niej. Reguły dla każdego narzędzia mówią, co jest dozwolone, o co pytać i czego odmówić.
- **W oknie albo w terminalu.** `workroom` otwiera te same czaty w Twoim terminalu, także przez SSH, a `workroom run` wykonuje jedno zadanie dla skryptu. Czat zaczęty w jednym miejscu trwa dalej w drugim.
- **Zamknięte znaczy zamknięte.** Pliki, foldery i całe projekty możesz zamknąć przed modelami AI. Hasło lub token ma nazwę, a model widzi nazwę, nigdy wartość ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Także na innych Twoich komputerach, razem z ekranem.** Serwer przez SSH, laptop po porównaniu sześciu cyfr, telefon: agent wykonuje polecenia na jednym z nich albo od razu na całej grupie i przenosi pliki. Otwórz mu ekran komputera, a zobaczy go i będzie tam używał myszy i klawiatury, a na tamtym ekranie przez cały czas widać tabliczkę z przyciskiem zatrzymania.
- **Do dopasowania.** Motywy, ikony, rozszerzenia z własnymi kartami i panelami oraz hooki przed wywołaniami narzędzi i po nich. Interfejs jest dostępny w 15 językach.
- **Powiadomienia.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, e-mail, Lark, Feishu, Mattermost lub webhook. Na prośby o zgodę i pytania możesz odpowiedzieć z ntfy, Matrix, Zulip, Telegrama albo z własnego serwera. Nowa usługa to jeden plik w Pythonie.
- **Automatyzacja.** Webhooki uruchamiają agenta z CI, crona lub dowolnego skryptu. Schematy łączą kilku agentów w jeden przepływ, na przykład programistę i recenzenta na innym modelu. Webhook może uruchomić cały schemat, w którym zgłoszenie błędu serwera prowadzi do poprawki, a ta zostaje zrecenzowana, sprawdzona, wypchnięta i wdrożona, kiedy śpisz. Czujki dają znać, gdy zmieni się strona, folder lub serwer, a to, co raz pokażesz w przeglądarce, jest powtarzane bez modelu. `--server` uruchamia wszystko bez okna.

<a name="see-it-work"></a>
## Zobacz w akcji

### Gotowość w pół minuty

Przy pierwszym uruchomieniu wybierasz język i wygląd, model oraz folder roboczy. Aplikacja proponuje model pasujący do Twojego komputera, pobiera go i uruchamia jednym przyciskiem. Albo wykrywa llama.cpp, Strata, Ollama, LM Studio, vLLM lub Jan, które już na nim działają. Albo łączy się z usługą w chmurze (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral i inne) za pomocą Twojego klucza, który sprawdza przed zapisaniem.

![Pierwsze uruchomienie: język, rozmiar, model wybrany dla tego komputera, wykryty na nim serwer i pierwsze zadanie](docs/media/setup.webp)

### Serwer modelu uruchamiany przez aplikację

Wybierz silnik i gotowe ustawienie: jeden czat z całym kontekstem, kilka czatów i podagenci, mało pamięci wideo albo tylko procesor. Aplikacja znajduje program, pokazuje modele, które już są na komputerze (modele samej Strata, Ollama, pliki GGUF z LM Studio, Hugging Face i twoich folderów, każdy z plikiem analizy obrazów), i pisze polecenie, które uruchomi. Uruchamia serwer, czeka, aż odpowie, i zatrzymuje go przy zamknięciu aplikacji.

![Serwer modelu: gotowe ustawienie, model z tego komputera, jego nazwa w Strata, uruchomienie](docs/media/servers.webp)

### Twój własny model i chmura, jedno kliknięcie od siebie

Zapisz każde połączenie pod nazwą: model na Twoim komputerze, OpenRouter, Claude. Jedno kliknięcie przełącza aplikację na inne. Albo weź model z innego połączenia tylko do jednego czatu: menu mówi, ile z tego czatu będzie musiał najpierw przeczytać, a pozostałe czaty zachowują swój. Każde połączenie pamięta własny model, rozmiar kontekstu i ustawienia generowania, a klucz trafia tylko do swojego serwera.

![Trzy zapisane połączenia przełączane kliknięciem, potem model z chmury tylko w jednym czacie, a pozostałe czaty bez zmian](docs/media/connections.webp)

### Wspólna konsola agenta i użytkownika

Każdy czat ma własną powłokę (PowerShell w Windows, bash w Linuxie), nawet nowy czat przed pierwszą wiadomością. Uruchom polecenie, a agent zobaczy je z następną wiadomością. Jego polecenia trafiają do tej samej powłoki i możesz je obserwować na bieżąco.

![Uruchamiasz polecenie, a agent kontynuuje w tej samej konsoli](docs/media/console.webp)

### Te same czaty w Twoim terminalu

Wpisz `workroom` w folderze projektu albo `workroom "czego potrzebujesz"`. To ta sama aplikacja, tylko bez okna: te same czaty, modele, narzędzia, uprawnienia i pamięć. Czat zaczęty w terminalu jest też w oknie, a to, co piszesz w jednym, od razu widać w drugim. Zanim coś zmieni, agent pyta, a odpowiada tylko cyfra: słowa, które właśnie piszesz, nie pozwolą przypadkiem na polecenie.

`/` otwiera polecenia. Kilka słów znajdzie właściwe po tym, co robi, albo ustawienie: są tam wszystkie, a zmienione w terminalu zmienia się też w oknie.

Przez SSH jest tak samo. Gdy połączenie zerwie się w środku zadania, agent pracuje dalej, a `workroom continue` prowadzi z powrotem do niego. `workroom serve` pokazuje pełne okno serwera w Twojej przeglądarce, a `workroom run "..."` wykonuje jedno zadanie dla skryptu: odpowiedź trafia na stdout, a kod wyjścia mówi, jak się skończyło.

![Prośba wpisana po poleceniu workroom; agent czyta, zmienia, pyta przed uruchomieniem testów i odpowiada. Potem ten sam czat w oknie i napisana tam wiadomość, która pojawia się w terminalu](docs/media/terminal.webp)

### Zapytaj o cokolwiek na ekranie

Naciśnij `Ctrl+Alt+S` w dowolnym programie. Ekran trochę ciemnieje: kliknij okno albo obrysuj część ekranu, zadaj pytanie, a odpowiedź pojawi się na małej karcie obok. **Kontynuuj w czacie** robi z tego czat. Aplikacja patrzy na ekran tylko w tej chwili, a zanim obraz po raz pierwszy trafi na jakiś serwer, karta pyta o zgodę.

![Komunikat o błędzie kliknięty na przyciemnionym ekranie, pytanie na karcie obok, odpowiedź w tym samym miejscu i ta sama rozmowa otwarta jako czat](docs/media/screen.webp)

### Działa też na innych Twoich komputerach, razem z ekranem

Dodaj serwer przez SSH albo laptopa w pokoju obok: jedno polecenie na nim i sześć cyfr do porównania. Agent wykonuje tam polecenia, na jednym komputerze albo od razu na całej grupie, i przenosi pliki w obie strony. Otwórz mu ekran urządzenia, a zobaczy go i będzie tam używał myszy i klawiatury tak, jak potrafi na tym komputerze: przeczyta, co mówi program, i naciśnie przycisk, którego nie naciśnie żadne polecenie. Działa to także przez SSH: na tamtym komputerze wystarczy Python. W pełni działa w Windows i w Linuksie z X11. Dla Waylanda (tylko patrzenie, potrzebny jest `grim`) i dla Maca jest napisane, ale jeszcze nie wypróbowane na prawdziwym komputerze.

- **Zamknięte, dopóki nie otworzysz**, dla każdego urządzenia osobno: tylko patrzenie albo także sterowanie. Karta z pytaniem pokazuje na zdjęciu, gdzie dokładnie kliknie mysz, dopóki nie pozwolisz na więcej.
- **Osoba przy tamtym ekranie jest ważniejsza.** Dopóki agent patrzy, widać tam tabliczkę z przyciskiem, który od razu wszystko zatrzymuje; dopóki ktoś używa myszy lub klawiatury, agent czeka.
- **Widzisz to, co on.** Zdjęcie jest w odpowiedzi. Trafia do modelu czatu i zostaje w czacie na Twoim komputerze, a nie na tamtym.

![Program do faktur na laptopie się nie otwiera: agent patrzy na jego ekran, poleceniem uruchamia zatrzymaną bazę i naciska tam Retry](docs/media/devices.webp)

### Agent rysuje to, czego nie da się wyrazić słowami

Poproś o opcje, a agent narysuje je bezpośrednio w odpowiedzi, w kolorach Twojego motywu. Może narysować makietę, diagram lub mały wykres albo pokazać warianty obok siebie. Przycisk na rysunku wstawia wybraną opcję do pola wiadomości, aby można ją było wysłać. Rysunek działa w piaskownicy bez dostępu do aplikacji ani internetu. Kod można wyświetlić jednym kliknięciem.

![Dwa układy tabeli narysowane w odpowiedzi. Kliknięcie jednego wstawia wybór do pola wiadomości](docs/media/visuals.webp)

### Wskaż, co ma się zmienić

Otwórz swoją stronę w przeglądarce agenta, kliknij **Wskaż**, a potem to, co ma być inne: przycisk, nagłówek, odstęp. Napisz, co zmienić w każdym miejscu, na jednej stronie lub na kilku, i wyślij wszystko jedną wiadomością. Agent wie, który to element i gdzie zapisano jego styl. Pod odpowiedzią widzisz każde miejsce przed zmianą i po niej, a jeden przycisk przywraca wszystko.

![Dwa miejsca wskazane na stronie, przy każdym kilka słów; agent zmienia kod, a każde miejsce widać przed zmianą i po niej](docs/media/point.webp)

### Pokaż raz, a powtórzy

Kliknij **Nagraj** w przeglądarce agenta i zrób coś tak jak zwykle: zaloguj się, wybierz miesiąc, pobierz fakturę. Aplikacja zapisuje to krokami, prostymi słowami, pomija chybione kliknięcia, a hasło bierze z działu „Sekrety”, zamiast je nagrywać. Od tej chwili robi to sama, bez modelu: po naciśnięciu przycisku, według harmonogramu albo na sygnał czujki. Przed krokiem, który płaci, wysyła lub usuwa, oraz wtedy, gdy strona się zmieniła, pyta.

![Pobieranie nagrane raz na stronie, jego kroki opisane słowami, a potem powtórzone przez aplikację; faktura jest w projekcie](docs/media/actions.webp)

### Analiza, która najpierw pokazuje plan

Włącz analizę i zadaj pytanie, które wymaga źródeł. Przed wyszukiwaniem agent pokazuje plan: jak zrozumiał pytanie, co ustali i gdzie będzie szukać. Możesz zacząć, wybrać inną szczegółowość albo napisać, co zmienić. Potem wysyła kilka zapytań naraz, do wbudowanych usług, Twojego SearXNG lub płatnego API, czyta strony jako tekst, zapisuje ustalenia z cytatami, które aplikacja sprawdza na stronie, i odpowiada, powołując się na to, co przeczytał.

![Pytanie, plan analizy, kilka zapytań naraz, przeczytane strony i odpowiedź ze źródłami](docs/media/research.webp)

### Pamięć, którą można otworzyć

Notatki agenta to strona, którą możesz czytać i zmieniać. Każda mówi, skąd pochodzi, jak długo jest ważna i ile razy pomogła. To, co się zestarzało, trafia na kartę „Dawne”, a dwie notatki, które sobie przeczą, stoją obok siebie i czekają na Twój wybór. Pod odpowiedzią zwinięty wiersz wymienia notatki, na których naprawdę się opierała.

![Odpowiedź z wierszem, który wymienia dwie użyte notatki, potem strona „Pamięć”: dwie sprzeczne notatki, jedna z nich wybrana, a nieaktualne na karcie „Dawne”](docs/media/memory.webp)

### Każdy podagent we własnej karcie

Przekazuj części zadania podagentom. Każdy ma własną rozmowę we własnej karcie. Możesz śledzić, jak czyta i analizuje, gdy główny agent czeka, albo pozwolić mu działać w tle. Główny agent zbiera wyniki. Gdy w llama.cpp są włączone sloty, podagent zajmuje wolny slot lub pamięć podręczna czatu zostaje na ten czas zapisana na dysku serwera. Dzięki temu nie trzeba ponownie przetwarzać czatu.

Podagent, który utknie, najpierw pyta głównego agenta. Ten odpowiada na podstawie czatu. Do Ciebie trafiają tylko pytania, których nie zdoła rozstrzygnąć. Podagent może też pracować na innym modelu z **Ustawienia → Inne modele**, na innym serwerze lub u innego dostawcy, w takiej samej osobnej karcie.

![Dwóch podagentów sprawdza pracę: jeden uzyskuje odpowiedź od głównego agenta, a drugi pracuje na modelu innego dostawcy](docs/media/agents.webp)

### Czaty piszą do siebie

Dwa projekty dzielą jeden komputer i jeden czat zaraz przeszkodzi drugiemu. Powiedz mu: „poproś czat gry, żeby nie zaczynał nowych kompilacji, aktualizuję sterownik karty graficznej”. Napisze do agenta tamtego czatu i pokaże odpowiedź. Prośba stoi w obu czatach, dopóki nie naciśniesz **Wszystko gotowe**, także po ponownym uruchomieniu komputera. Jeśli mimo to poprosisz czekający czat o kompilację, najpierw Ci o tej prośbie przypomni, a gdy sterownik będzie gotowy, sam pójdzie dalej. Dla drugiego czatu to prośba agenta, nigdy Twoje pozwolenie, a przed pierwszą wiadomością aplikacja zapyta Ciebie.

![Jeden czat prosi drugi, żeby nie zaczynał kompilacji podczas aktualizacji sterownika karty graficznej: odpowiedź, przypomnienie i kompilacja, która rusza sama po „Wszystko gotowe”](docs/media/chats.webp)

### Schematy: narysuj zespół agentów

Rysuj bloki planowania, pisania kodu i sprawdzania. Każdy może mieć własny prompt systemowy, narzędzia (wszystkie, tylko do odczytu, wybrane lub żadne), MCP i podagentów. W ustawieniach zaawansowanych bloku wybierzesz też model i dostawcę, poziom rozumowania, temperaturę i inne parametry, serwery i narzędzia MCP oraz liczbę dozwolonych podagentów. Połącz bloki i opisz własnymi słowami, kiedy praca ma przebiegać danym połączeniem, na przykład „testy nie przechodzą” lub „układ się zmienił”. Blok odczytuje warunek i wybiera drogę. Możesz też użyć szablonu: zawsze, gdy pewny, gdy niepewny lub gdy coś się pojawia w tekście. Główny blok porównuje wynik z kryteriami ukończenia i odsyła pracę do poprawek, aż te kryteria zostaną spełnione. Może wznowić rozmowę bloku albo zacząć ją od nowa. Karta „Meta” na schemacie określa warunki ukończenia, sprawdzenia przed zakończeniem i kolejne działania: powiadomienie, commit, wypchnięcie zmian lub wdrożenie. Nieudane sprawdzenie, na przykład test, wraca wraz z wynikiem do wybranego bloku.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Schemat: warunek połączenia zapisany własnymi słowami, sprawdzanie na osobnym modelu i przebieg ukończony po jednej poprawce](docs/media/schemes.webp)

### Każdy agent dostaje tylko to, czego potrzebuje

W schemacie każdy blok ma własne narzędzia, serwery MCP, model i uprawnienia. W tym przykładzie agent wyszukujący informacje ma dostęp do internetu przez serwer network. Z narzędzi tego serwera ma dostęp tylko do `http_request`. Za jego pomocą czyta aktualną dokumentację usługi. Agent piszący kod nie ma dostępu do internetu ani do MCP. Korzysta wyłącznie z przydzielonych narzędzi do pracy z plikami. Gdy potrzebuje czegoś z sieci, pyta agenta wyszukującego informacje, który znajduje odpowiedź i ją przekazuje. W ten sam sposób możesz zezwolić na wysyłanie danych na zewnątrz tylko blokowi, który sprawdza, czy można je bezpiecznie wysłać.

![Agent wyszukujący informacje ma dostęp do internetu, a agent piszący kod go nie ma. Ten drugi pyta, a pierwszy czyta aktualną dokumentację i odpowiada](docs/media/access.webp)

<sub>Na potrzeby nagrania strona z dokumentacją jest udostępniana z tego komputera. Żądanie pobrania strony przechodzi przez serwer network dołączony do aplikacji.</sub>

### Webhooki: agent na wezwanie

Webhook ma własny adres i token, folder oraz instrukcje. Wyślij na jego adres wiadomość i pliki przez `curl`, CI lub procedurę obsługi błędów skryptu, a agent zacznie pracę. Po zakończeniu aplikacja może utworzyć commit i wypchnąć zmiany, wykonać polecenie i powiadomić Cię na telefonie. Prośby o zgodę w trakcie pracy trafiają do kanałów dwukierunkowych. Na serwerze `main.py --server` działa bez okna. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Nieudane nocne zadanie wywołuje webhook, agent naprawia kod, a przed edycją i wypchnięciem zmian pyta na telefonie przez ntfy](docs/media/automation.webp)

<sub>Telefon jest nałożony na nagranie. Pokazuje dane wysłane przez aplikację na lokalny serwer ntfy. Odpowiedzi z przycisków przechodzą przez ten sam serwer, tak jak w aplikacji ntfy.</sub>

### Serwer, który sam się naprawia: webhook uruchamia schemat

Webhook może uruchomić schemat zamiast pojedynczego agenta. O 3 nad ranem parser na Twoim serwerze przestaje działać, a procedura obsługi błędów wysyła jego log do webhooka. Schemat przejmuje zadanie i pracuje we własnym folderze. Agent odpowiedzialny za poprawkę znajduje przyczynę w logu i naprawia kod. Główny blok sprawdza poprawkę, a uruchomienie parsera służy za test. Jeśli test się nie powiedzie, zadanie wraca do agenta odpowiedzialnego za poprawkę wraz z danymi wyjściowymi parsera. Następnie schemat wypycha poprawkę, ponownie wdraża parser na serwerze i powiadamia Cię na telefonie, co się zepsuło i jakie działania podjął. Nikt nie musi czuwać. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Parser na serwerze przestaje działać i wysyła swój log. Schemat naprawia kod, sprawdza poprawkę, uruchamia parser, wypycha i wdraża zmiany oraz wysyła powiadomienie na telefon](docs/media/oncall.webp)

<sub>Terminal serwera i telefon nałożono na nagranie. Widać na nich rzeczywiste dane wyjściowe parsera przed poprawką i po niej oraz to, co aplikacja wysłała na lokalny serwer ntfy.</sub>

### Pilnuje różnych rzeczy za Ciebie

Wskaż aplikacji stronę, kanał wiadomości, folder, serwer lub polecenie i powiedz, kiedy to ważne: cena spada poniżej progu, pojawia się coś nowego, serwer milknie. Patrzy i porównuje zwykły kod; model jest pytany tylko tam, gdzie chcesz. Gdy to się stanie, aplikacja da znać, w oknie lub na telefonie, a agent może już mieć gotowy następny krok. Każda czujka prowadzi dziennik. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Czujka pilnuje ceny na stronie, cena spada poniżej progu, a szkic agenta jest gotowy](docs/media/watchers.webp)

### Naucz się czegoś nowego

Napisz, czego chcesz się nauczyć, „matematyka do egzaminu” albo „gitara od zera”, i do jakiego dnia. Jeden model układa plan, drugi objaśnia i odpowiada na Twoje pytania, trzeci pisze zadania, a czwarty rozwiązuje je, nie widząc odpowiedzi; co nie przejdzie sprawdzenia, nigdy do Ciebie nie trafi. Sam kurs prowadzi aplikacja: przelicza od nowa wszystko, co da się policzyć, pamięta, co Ci się myliło, i przywraca każdą rzecz, zanim ją zapomnisz.

Coś już umiesz? Najwyżej dziesięć krótkich zadań sprawdzi, ile, a plan zacznie się tam, gdzie jesteś. Krótko czy dokładnie, decydujesz Ty: dla całego kursu albo dla jednego tematu. Dodaj własny podręcznik, a lekcje pójdą za nim i podadzą stronę. Wszystko to działa zarówno na Twoim własnym modelu, jak i na modelu w chmurze.

Kilka kursów, na których to już wypróbowano, i co się w nich robi:

- **Język:** „Angielski na wyjazd: hotel, kawiarnia, droga”. Ustawiasz w kolejności rozmowę w recepcji, budujesz zdania z kawałków i piszesz, co sam byś powiedział; objaśnienia pozostają w Twoim języku.
- **Język programowania:** „Małe programy w Pythonie”, „JavaScript na stronie internetowej”. Mówisz, co wypisze program, uzupełniasz to, czego brakuje, ustawiasz jego wiersze i piszesz własny.
- **Cyberobrona:** „Od zera: jak się włamują i jak się przed tym bronić”. Znajdujesz, co zdradza wiadomość phishingową, i wybierasz, co bezpiecznie zrobić; dalej odnośniki, hasła, logowanie dwuetapowe i pierwsze kroki po włamaniu.
- **Rozmowa o pracę:** „Przygotowanie do rozmowy na testera”. Szukasz błędnego kroku w przypadku testowym, piszesz zgłoszenie błędu i rozróżniasz rodzaje testów.
- **Szkoła i hobby:** chemia z ósmej klasy, stolice Europy, dobre zdjęcia telefonem, gitara od zera.

![Wpisany cel, plan na tygodnie, zdanie zbudowane z błędem, który zostaje wyjaśniony, i pytanie do Nauczyciela](docs/media/learning.webp)

### Model nie widzi Twoich kluczy

Zamknij `.env` raz, a żaden model w chmurze nie zobaczy jego zawartości, bez względu na to, jakiego narzędzia lub polecenia spróbuje; Twój własny tylko za Twoją zgodą. Mimo to agent może przenieść tam klucz z Twojego kodu: karta pokazuje wiersz, który chce dodać, reszta pliku pozostaje zamknięta i nic nie zostanie zapisane bez Twojej zgody. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Klucz przechodzi z kodu do zamkniętego pliku .env: karta z wierszem do dodania, a potem kod, który go stamtąd czyta](docs/media/envline.webp)

### Zmiana zdania? Cofnij całą turę

Każda tura zachowuje kopie plików, które zmieniła. Przejrzyj zmiany i przywróć poprzedni stan dwoma kliknięciami. Późniejsze tury też zostaną cofnięte, a agent otrzyma informację o przywróceniu plików.

![Pliki tury, różnice w pliku i cofnięta tura](docs/media/undo.webp)

### Albo zamknij oko przy jednej prośbie

Pod każdą odpowiedzią, która zmieniła pliki, stoi Twoja prośba z okiem. Zamknij je, a wiersze tej prośby znikną z kodu, podczas gdy wszystko, co było później, zostanie. Otwórz je, a wrócą. Nie potrzeba do tego modelu ani Gita, a Twoje własne zmiany z edytora pozostają nietknięte.

Starą prośbę można też powiedzieć inaczej: agent zmienia tylko to, co zrobiła ta prośba, i nic późniejszego nie ginie. Jeśli opierają się na niej późniejsze, bo używają dodanej przez nią funkcji, aplikacja mówi, które i dlaczego, a Ty wybierasz: agent wyjmuje tylko tę albo znikają razem.

![Trzy prośby dotyczące jednej strony. Druga zostaje wyłączona i ze strony znika tylko jej wiersz; wraca, a potem zostaje powiedziana inaczej](docs/media/layers.webp)

### Wszystkie zmiany na widoku

Przeglądaj zmienione w danej turze pliki wiersz po wierszu, względem początku czatu lub Git. Zatwierdzaj edycje pojedynczo, fragmentami lub dla całej sesji. Obrazy stoją obok siebie, przed i po, a `.csv` to tabela z oznaczonymi zmienionymi komórkami.

![Zmiany sesji i różnice w pliku](docs/media/changes.png)

### Na co poszedł czas?

Oś czasu tury najpierw mówi to słowami: na co tura czekała najdłużej i który krok zajął najwięcej czasu. Potem wymienia kroki tury, każdy z czasem trwania i miejscem na osi czasu; krótkie kroki i podagenci otwierają się kliknięciem. Widok szczegółowy, który wybierasz w ustawieniach, ma więcej liczb: osobny pasek dla agenta i każdego podagenta, powiększenie do pojedynczego kroku i pamięć podręczną serwera dla każdego z nich.

![Oś czasu tury: najdłuższe czekanie opisane słowami, podział czasu i kroki tury, każdy w swoim miejscu na osi czasu](docs/media/timeline.png)

### Wygląd dopasowany do Ciebie

Zmieniaj motywy jednym kliknięciem i obserwuj czat za oknem ustawień. Dodaj własną animację SVG, GIF lub WebP na czas rozumowania modelu lub pracy narzędzia.

![Przegląd motywów, a po nim własna animacja rozumowania](docs/media/customize.webp)

### Interfejs w Twoim języku

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt i 中文.

![Interfejs kolejno we wszystkich piętnastu językach](docs/media/languages.webp)

### Bez przypadkowych chińskich znaków w odpowiedziach

Mały model pisze po polsku, angielsku albo niemiecku i nagle wtrąca chińskie słowo, wyraz cyrylicą albo szeroki przecinek. Włącz **Ustawienia → Generowanie → Usuwaj z odpowiedzi przypadkowe obce litery** i wybierz „Usuwaj”: odpowiedź zostaje ucięta tuż przed takim słowem, a model pisze dalej od tego miejsca, więc słowo nie trafia ani do czatu, ani do jego historii. Pisma, których używasz, zostają, podobnie jak cytaty, tłumaczenia i kod. Polecenie lub nazwa pliku z literą, która tylko przypomina właściwą (`соnfig.py` z cyrylickim „о”), jest raz wstrzymywane.

![W angielskiej odpowiedzi stoi chińskie słowo; po jednym przełączniku w ustawieniach ta sama odpowiedź przychodzi bez niego](docs/media/letters.webp)

<a name="download"></a>
## Pobierz

Jeden wiersz w terminalu pobiera ze **[strony wydań](https://github.com/NjProVk/workroom-agent/releases/latest)** plik dla Twojego systemu, sprawdza go i instaluje na Twoim koncie. Wpisany później jeszcze raz, przynosi nowszą wersję.

Windows, w PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS i Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Z Pythonem 3.11 lub nowszym, przez [uv](https://docs.astral.sh/uv/) albo pipx. Potem `workroom-agent` otwiera okno, a `workroom` te same czaty w terminalu:

```sh
uv tool install workroom
```

W kontenerze. Z Twojego komputera agent ma wtedy tylko folder, który mu dasz ([więcej](docs/GUIDE.pl.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Albo weź gotowy plik. Zawiera Pythona i wszystkie składniki potrzebne aplikacji:

| System | Plik | Uruchomienie |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Zainstaluj na swoim koncie bez praw administratora. Aplikacja pojawi się w menu Start, polecenie `workroom` w terminalach, a aktualizacje instalują się w miejscu. |
| Windows bez instalacji | `WorkroomAgent-<version>-windows-x64-portable.zip` | Rozpakuj w dowolnym miejscu i uruchom `Workroom Agent.exe`. |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Przeciągnij *Workroom Agent* do folderu Programy. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. Dodaje aplikację do menu, a `workroom` do terminala. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Nadaj uprawnienie do wykonania przez `chmod +x` i uruchom. |
| Linux x64, folder | `WorkroomAgent-<version>-linux-x64.tar.xz` | Rozpakuj i uruchom `./workroom-agent`. `./install-desktop-entry.sh` dodaje aplikację do menu, a `workroom` do terminala. |
| Dowolny system, lekki pakiet | `WorkroomAgent-<version>-source.zip` | Około 7 MB. Wymaga Pythona 3.11+. Rozpakuj i w folderze `app/` z archiwum uruchom `setup`, a potem `start`. |

Plik `SHA256SUMS.txt` obok pakietów zawiera sumy kontrolne wszystkich plików. Pakiety nie są jeszcze podpisane. Windows może wyświetlić komunikat *System Windows ochronił ten komputer* (**Więcej informacji → Uruchom mimo to**). W macOS przy pierwszym uruchomieniu kliknij aplikację prawym przyciskiem i wybierz **Otwórz**.

Każdy plik ma też poświadczenie pochodzenia od GitHuba: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` potwierdza, że zbudował go workflow wydań tego repozytorium.

Polecenie `workroom` dla terminala dodają te wiersze, instalator Windows i `.deb`; przy każdym innym pliku naciśnij **Ustawienia → O aplikacji → Dodaj do terminala**.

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
<summary><b>W terminalu, bez okna</b></summary>

`setup` dodaje do terminali polecenie `workroom`. Za pierwszym razem pyta, z jakim modelem pracować, a potem działa w folderze, w którym je wpiszesz:

```sh
workroom                            # nowy czat w tym folderze
workroom "napraw test, który nie przechodzi"# ... z pierwszą wiadomością
workroom continue                   # ostatni czat tego folderu
workroom chats                      # wszystkie; czekającemu można odpowiedzieć od razu na liście
workroom run "..." --allow "npm *"  # jedno zadanie dla skryptu, z kodem wyjścia
workroom check                      # co jest nie tak z modelem, kluczem, folderem lub siecią
workroom serve                      # pełne okno w przeglądarce, z serwera przez SSH
workroom help
```

Na serwerze albo małym komputerze zainstaluj sam terminal: `./setup.sh --console` (`setup.bat --console`) zajmuje około 750 MB zamiast 1,6 GB, bez okna i bez bibliotek pulpitu.

Silnik ma też własną prostą konsolę, która nie potrzebuje Qt i działa tam, gdzie nie ma jego pakietów: `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` w pakietach dla Windows oraz `--cli` po programie uruchamiającym w pakietach dla macOS i Linuxa. Ma własne ustawienia w `~/.agent_sim/config.ini`. Wszystko to jest w [przewodniku](docs/GUIDE.pl.md#te-same-czaty-w-terminalu).

</details>

<a name="all-features"></a>
## Wszystkie funkcje

<details>
<summary><b>Czaty i obszary robocze</b></summary>

- Obszary robocze z nazwą, co najmniej jednym folderem i czatami, wyświetlane w drzewie.
- Wiele czatów naraz, każdy z własnym procesem silnika, uprawnieniami, pamięcią i połączeniami MCP. Lista mówi, co dzieje się w każdym: agent pracuje, trzech podagentów jest zajętych, czat czeka na Twoją odpowiedź.
- Nowy czat nazywa sam model, w pierwszym wierszu pierwszej odpowiedzi; nazwa nadana przez Ciebie nigdy nie jest ruszana.
- Dwa czaty obok siebie, spis treści długiego czatu, zakładki, własne notatki i wyszukiwanie we wszystkich czatach z filtrami.
- Edycja, usuwanie i ponowne wysyłanie wiadomości. Rozgałęzianie czatu od dowolnej wiadomości. Ponowne generowanie odpowiedzi z zachowaniem wcześniejszych wariantów.
- „Zapytaj o to”: zaznacz fragment odpowiedzi, aby zacytować go w następnej wiadomości.
- Wizualizacje w odpowiedziach, w tym makiety, diagramy i małe wykresy w kolorach Twojego motywu, z przyciskami wstawiającymi odpowiedź do pola wiadomości.
- Multimedia w odpowiedziach: obraz, GIF, wideo lub dźwięk, które agent wskazuje ścieżką albo linkiem, są pokazywane w czacie i otwierają się większe po kliknięciu. GIF-y mogą stać w miejscu do chwili otwarcia; plik z sieci jest pobierany tylko wtedy, gdy na to pozwolisz.
- Pliki projektu w karcie nad czatem: po lewej foldery, obok otwarty plik, wyszukiwanie po części nazwy. Obrazy, dźwięk, wideo, tabele (`.csv`) i tablice NumPy są pokazane takie, jakie są, a zmieniony obraz stoi obok poprzedniego.
- Kod w wiadomości stoi w osobnym bloku z numerami wierszy: wpisz trzy odwrotne apostrofy i spację albo wklej kod. Rozpoczęta lista ciągnie się dalej sama.
- Czaty, które na Ciebie czekają, stoją nad listą i widać, czego każdy chce; `F8` prowadzi do następnego.
- Wiadomość czeka, gdy serwer modelu jest wyłączony albo dopiero się ładuje, i wychodzi sama, gdy odpowie; serwer można uruchomić wprost z czatu.
- Ścieżki w odpowiedziach są linkami. Otwierają plik w odpowiednim wierszu lub widok zmian.
- Przeciąganie i wklejanie obrazów oraz plików.
- Pytania o wszystko, co jest na ekranie: `Ctrl+Alt+S` w dowolnym programie, potem okno lub część ekranu, a mała karta odpowiada obok. „Kontynuuj w czacie” robi z tego czat.
- Import sesji z terminala silnika i eksport czatu w Markdown lub HTML.
- Usunięte czaty trafiają do kosza. Baza jest kopiowana codziennie.

</details>

<details>
<summary><b>Praca agenta</b></summary>

- Tryby uprawnień: pytanie przed zmianami, akceptowanie edycji, tylko planowanie lub pełny dostęp. Reguły zezwalania, pytania i odmawiania.
- Mniej pytań: rodzaj poleceń (`npm run build *`) dopuszczasz do końca czatu albo na stałe w tym projekcie wprost na karcie, a cofasz jednym kliknięciem.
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
- Prośby wyłączane pojedynczo: oko pod odpowiedzią usuwa z plików wiersze jednej prośby i je przywraca, cokolwiek było później. Starą prośbę można przeformułować, a agent zmieni tylko jej wiersze.
- Pamięć: notatki agenta, wspólne dla wszystkich czatów i osobne dla każdego projektu; każda mówi, skąd pochodzi, jak długo jest ważna i ile razy pomogła. Wiersz pod odpowiedzią wymienia te, z których skorzystała; instrukcje projektu są w `AGENTS.md`.
- Pokaż raz: nagraj w panelu przeglądarki, co robisz na stronie, a aplikacja powtórzy to sama, bez modelu, po naciśnięciu przycisku, według harmonogramu lub dla czujki. Hasła nie są nagrywane, a przed płatnością, wysłaniem lub usunięciem aplikacja pyta.
- Czujki: aplikacja pilnuje strony, kanału wiadomości, wartości, folderu, serwera lub polecenia, a gdy stanie się to, o co prosisz, daje znać Tobie albo zadanie agentowi ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Czaty piszą do siebie: agent jednego prosi inny o zaczekanie, pyta go o coś albo przekazuje, co znalazł. Przed pierwszą wiadomością pytanie trafi do Ciebie, a prośba o zaczekanie przetrwa ponowne uruchomienie komputera.
- Nauka: kurs do każdego celu. Modele, które wybierzesz, układają plan, objaśniają i piszą zadania; aplikacja ustala, co już umiesz, sprawdza każde zadanie, zanim je zobaczysz, pilnuje tempa i przywraca to, co się zapomina. Każdy temat możesz przejść krótko albo dokładnie.
- Pomoc silniejszego modelu: gdy z zapisów samej aplikacji wynika, że model czatu utknął, karta proponuje zapytać inny, z przybliżoną ceną i dokładnym tekstem, który zostanie wysłany.
- Twoje inne komputery, serwery i telefony (Ustawienia → Urządzenia): agent wykonuje na nich polecenia, przenosi pliki, widzi otwarty mu ekran i używa tam myszy i klawiatury, a każde wywołanie pyta o zgodę, z dokładnymi urządzeniami na karcie.
- Analiza: agent wysyła kilka zapytań jednocześnie, czyta strony, zapisuje notatki z cytatami sprawdzanymi przez aplikację i powołuje się na przeczytane źródła. Dostępne są profile do pytań technicznych, naukowych, bieżących wiadomości i innych tematów, wbudowane wyszukiwarki (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) oraz własne usługi, takie jak Twoja instancja SearXNG lub płatne API. Przed pierwszym wyszukiwaniem agent pokazuje plan (jak zrozumiał pytanie i co ustali) i czeka na Twoją odpowiedź.
- Obce pisma są usuwane z odpowiedzi już w trakcie ich spływania: chińskie lub cyrylickie słowo, które model lokalny wtrąca w innym języku. Wywołanie, którego nazwa pliku lub polecenie zawiera podobnie wyglądające litery innego alfabetu, jest raz wstrzymywane.
- Kolejka zadań, które agent wykonuje jedno po drugim, z podsumowaniem, oraz tablica czatów według tego, co robią.
- Własna kontrola projektu (linter, testy, budowanie) na końcu tury; to, co nie przeszło, wraca do agenta.
- Wiersz pod odpowiedzią: co sprawdzono po ostatniej zmianie, co nie przeszło i czego nie zrobiono, według zapisów samej aplikacji i bez pytania modelu.
- Biblioteka projektu: PDF, Word, Markdown i strony WWW, które agent przeszukuje i cytuje.
- Strony, które potrzebują JavaScriptu, są czytane przez ukryty Chrome, a każde zapytanie strony jest sprawdzane jak zapytania samego agenta.
- Strona dla telefonu w Twojej sieci.
- Zaplanowane zadania i powiadomienia na pulpicie.
- Komputer nie zasypia, gdy agent pracuje, a po wszystkim może sam się uśpić albo wyłączyć.

</details>

<details>
<summary><b>Co pozostaje Twoje</b></summary>

- Blokady: pliki, foldery, wzorce i całe projekty zamknięte przed modelami AI. Ich treść jest wycinana z każdego żądania tuż przed wysłaniem; własnym modelom możesz pozwolić je czytać ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Nazwane sekrety: hasło lub token zapisujesz raz, a model widzi zamiast niego `[[SECRET:name]]`. Wartość jest wstawiana dopiero przy uruchomieniu narzędzia, po pytaniu, które mówi, jaki to sekret i dokąd trafi.
- Agent może dodać wiersz do zamkniętego pliku `.env`, nie widząc jego zawartości.
- Klucze i hasła napotkane podczas pracy, nazwane lub nie, są ukryte przed modelami spoza komputera.
- Commit lub push, który zabrałby ze sobą klucz, najpierw pyta, z plikami i wierszami na karcie.
- Narzędzie MCP, które serwer zmienił, odkąd zostało Ci pokazane, jest wstrzymywane, dopóki nie zobaczysz, co się zmieniło.
- Zasada dwóch: czat, który czytał treści z zewnątrz i dotykał prywatnych danych, pyta, zanim cokolwiek wyśle na zewnątrz.
- Programy bezpieczeństwa: ramy dla dozwolonych testów bezpieczeństwa, z celami, tempem i dziennikiem każdego żądania ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: tarcza przy każdej firmie mówi, co robi ona z Twoimi zapytaniami, a jeden przełącznik zostawia tylko te, które niczego nie przechowują.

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
- Zapisane połączenia: model na Twoim komputerze i inny w chmurze, obok siebie, jedno kliknięcie od siebie, a każdy czat zachowuje swoje.
- Serwery modeli uruchamiane przez aplikację (Ustawienia → Serwery modeli): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM albo własne polecenie, z gotowymi ustawieniami. Program i modele są wyszukiwane na tym komputerze, plik analizy obrazów modelu trafia razem z nim, a serwer jest sprawdzany, aż odpowie.
- Żądanie planowania powtarza żądanie wykonania, więc oba korzystają z tej samej pamięci podręcznej serwera.
- Historia przechowuje każdą wiadomość tak, jak przeczytał ją serwer, z planem i notatkami roboczymi, więc kolejne zapytanie zaczyna się od poprzedniego. Serwery, które trzymają pamięć podręczną tylko tam, gdzie skończyło się zapytanie (Strata, llama.cpp z modelami hybrydowymi), czytają tylko to, co nowe.
- Tryb uprawnień i lista narzędzi wymagających zgody są przesyłane z wiadomością. Odroczone narzędzia są wywoływane przez jedno stałe narzędzie, więc lista narzędzi w prompcie pozostaje stała.
- Sloty llama.cpp: każdy czat zachowuje własny slot, a podagenci zajmują wolne. Z `--slot-save-path` pamięć podręczna czatu jest zapisywana na dysku serwera na czas zajęcia slotu i potem wczytywana.
- Wskaźnik kontekstu korzysta z danych podawanych przez serwer. Kontekst można skracać automatycznie. Jeśli model przestanie odpowiadać, aplikacja przestaje czekać. Po zerwaniu połączenia tura jest ponawiana, w razie potrzeby na modelu zapasowym.
- Kompresja, którą możesz kierować: twoja stała wskazówka, co ma zostać w podsumowaniu, przypięte wiadomości zachowane słowo w słowo i zastąpione wiadomości zapisane w całości w folderze czatu, aby agent mógł do nich zajrzeć. Samo podsumowanie powstaje we własnym zapytaniu czatu z pamięci podręcznej.
- Statystyki wszystkich czatów: tokeny, czas i użycie pamięci podręcznej według dni i modeli oraz najdłuższe tury.

</details>

<details>
<summary><b>Interfejs</b></summary>

- 15 języków, a dla arabskiego i urdu całe okno jest odbite lustrzanie; jasne, ciemne i własne motywy. Możesz wkleić JSON przygotowany przez AI według wbudowanego opisu formatu.
- Dostępność: skala interfejsu i rozmiar tekstu, łatwiejsze do czytania czcionki, wysoki kontrast, kolory przy zaburzeniach widzenia barw, układ dla osób leworęcznych, klawisze dla jednej ręki i czytniki ekranu ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Własne ikony, logo i animacje (SVG, GIF, WebP lub PNG podczas rozumowania modelu lub pracy narzędzia).
- Rozszerzenia: małe bloki działające w izolacji, z kartą, panelem lub wierszem pod polem wiadomości ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Wprowadzanie głosowe przez własny serwer rozpoznawania mowy (whisper.cpp lub zgodny z OpenAI).
- Odpowiedzi czytane na głos głosami systemu albo przez własny serwer mowy; kod, linki i tabele są pomijane.
- Skróty klawiszowe do wszystkich działań, paleta poleceń i ikona w zasobniku systemowym.
- Własne klawisze: dowolne polecenie palety, ustawienie, czat, folder, link, schemat, zaplanowane zadanie albo Twój tekst. Zajęty klawisz mówi, przez co jest zajęty, i proponuje wolne w pobliżu.

Każdą funkcję zmieniającą działanie agenta możesz wyłączyć w ustawieniach.

</details>

<a name="faq"></a>
## FAQ

**Jakie modele działają?** Dowolne za API zgodnym z OpenAI. Aplikacja jest dostosowana do `llama-server` z llama.cpp i obsługuje jego pamięć promptu, sloty i liczniki tokenów. Ollama, OpenRouter i inne zgodne serwery też działają. Najlepiej sprawdzają się modele, które dobrze wywołują narzędzia, ponieważ agent za ich pomocą edytuje pliki i wykonuje polecenia.

**Gdzie trafia mój kod?** Tylko do skonfigurowanego serwera modelu. Przy lokalnym llama.cpp dane zostają na Twoim komputerze.

**Dlaczego silnik jest osobny?** Silnik (`agent_sim/` w tym repozytorium) może też pracować samodzielnie jako agent konsolowy (`--cli`). Aplikacja uruchamia po jednym procesie silnika na czat i pozostawia jego konfigurację bez zmian.

**Gdzie są moje dane?** W folderze danych aplikacji, który otworzysz przez **Ustawienia → O aplikacji**. Zawiera czaty w SQLite, ustawienia, notatnik i załączniki. Klucz API jest chroniony przez Windows DPAPI lub systemowy pęk kluczy w Linuxie. `scripts/recover_chats.py` wyszukuje czaty usunięte z bazy w kopii folderu.

**A macOS?** Tak, od wersji 13, z Apple silicon i z procesorem Intela: aplikacja trafia do folderu Programy jak każda inna, a kopia źródeł działa z `./setup.sh` i `./start.sh`. Każde wydanie przed publikacją jest instalowane i otwierane na obu rodzajach Maców, na maszynach GitHuba. Nikt jeszcze nie pracował tam w nim dłużej, więc informacje o wynikach są mile widziane.

**Czy mogę odpowiadać agentowi z telefonu?** Tak. Po skonfigurowaniu Telegrama, ntfy, Matrixa lub Zulipa w „Ustawienia → Powiadomienia” otrzymasz tam prośby o zgodę i pytania agenta, na które możesz odpowiedzieć. Telefon w Twojej sieci może też otworzyć własną stronę (Ustawienia → Telefon): czaty, potwierdzenia, wiadomość do agenta i zmienione pliki; wchodzi kodem pokazanym na komputerze.

**Czy aplikację testowano z prawdziwymi modelami?** Tak, dwa razy w grudniu 2026 roku, w systemie Windows, za każdym razem 23 scenariusze: od zwykłego czatu po zadania z kodem i zgodami, podagentów, serwery MCP, schematy i analizę. Najpierw z lokalnym Qwen4 35B-A3B (Q6, przez Strata na jednej karcie graficznej): nic się nie wysypało, ale test wykrył 13 błędów. Potem z DeepSeek V4.1 Flash w chmurze, przez OpenRouter, dodatkowo z webhookiem i wbudowaną przeglądarką: jeszcze cztery. Wszystkie są naprawione, a potem cały drugi zestaw przeszedł na poprawionym kodzie; wyniki sprawdzano na dysku, a nie według słów modelu. To ostatnie przejście kosztowało 0,09 $. Z modelem jeszcze nie sprawdzono: Linuksa (działają tam testy automatyczne), macOS, kanałów powiadomień, strony dla telefonu i głosu. Autor korzysta z Workroom Agent codziennie, z modelami lokalnymi i w chmurze.

## Znane ograniczenia

- Zapisywanie pamięci podręcznej czatu na dysk wymaga uruchomienia llama.cpp z `--slot-save-path`. Długie rozmowy zajmują od setek MB do kilku GB.
- Pliki i różnice są tylko do odczytu. Edytuje je agent.
- Schemat wykonuje po jednym bloku naraz. Równoległe gałęzie nie są jeszcze dostępne.
- Na Macu każde wydanie jest instalowane i otwierane automatycznie, ale nikt jeszcze nie pracował tam w nim dłużej.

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
