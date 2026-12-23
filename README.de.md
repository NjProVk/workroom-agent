<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Eine Desktop-App für KI-Agenten, die auf Ihrer eigenen GPU laufen.**

Ein Coding-Agent für lokale Modelle: Er liest Ihren Code, ändert ihn mit Ihrer Genehmigung und führt Befehle aus.<br>
Er hält den Prompt-Cache von llama.cpp warm, damit auch lange Chats schnell bleiben.

**Fertige Voreinstellungen:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — oder eine beliebige OpenAI-compatible Adresse.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-11%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · **Deutsch** · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Herunterladen](#download) · [Was es kann](#what-it-does) · [In Aktion](#see-it-work) · [Alle Funktionen](#all-features) · [FAQ](#faq)

</div>

<br>

![Eine Nachricht: Der Agent plant, bearbeitet mit Genehmigung, führt die Tests aus und meldet das Ergebnis](docs/media/hero.gif)

<sub>Eine Nachricht: ein Plan auf Grundlage des echten Codes, eine Aufgabenliste, eine für die Sitzung genehmigte Änderung, jeder Befehl vor der Ausführung, erfolgreiche Tests und ein eigener Tab für jede Änderung. Die Aufnahme stammt aus der App. Nur die Modellantworten sind vorgegeben, damit der Clip kurz bleibt ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Was es kann

- **Lokal.** Chats, Einstellungen und API-Schlüssel liegen auf Ihrer Festplatte. Die App verbindet sich nur mit dem Modellserver Ihrer Wahl (llama.cpp, Ollama, Strata oder jede OpenAI-kompatible API) und mit Diensten, die Sie selbst einschalten, etwa Benachrichtigungen. Wenn Sie ein eigenes Modell möchten, lädt die App zusätzlich eine Engine von GitHub und ein Modell von Hugging Face herunter, und zwar erst, nachdem Sie auf die Schaltfläche geklickt haben, die deren Größe nennt.
- **Schnell auf einer GPU.** Agenten lassen den Modellserver oft das ganze Gespräch neu lesen. Workroom Agent hält den Anfang des Prompts von Anfrage zu Anfrage gleich: Der Planungsschritt nutzt denselben Anfang, die Werkzeugliste ändert sich nicht, und der Verlauf behält jede Nachricht so, wie der Server sie gelesen hat. llama.cpp und Strata nutzen ihren Cache, und jede Antwort zeigt, wie viele Tokens daraus kamen.
- **99 % aus dem Cache, gemessen auf OpenRouter.** Geprüft am 16. Dezember 2026: Von 617 Mio. Eingabe-Tokens an einem Tag kamen 611 Mio. aus dem Cache, nur 6,13 Mio. wurden neu gelesen. Der Grund ist derselbe wie bei lokalen Modellen: Der Verlauf behält jede Nachricht so, wie der Anbieter sie gelesen hat, und der Systemprompt bleibt gleich. Außerdem sendet jeder Chat OpenRouter eine eigene `session_id`, die den Chat bei dem Anbieter hält, der seinen Cache hat. Claude und Qwen bei Alibaba cachen nur, wenn die Anfrage es verlangt; die App verlangt es von selbst.
- **99,4 % aus dem Cache, auch auf der eigenen API von Anthropic.** Gemessen mit Claude Fable 5.2 in einer Arbeitsstunde am 15. Dezember 2026: Von 32,6 Mio. Eingabe-Tokens kamen 32,4 Mio. (99,4 %) aus dem Cache, 0,2 Mio. (0,6 %) waren neu und wurden für die nächste Anfrage in den Cache geschrieben, nur 118 Tokens (0,0004 %) wurden ohne Cache gelesen. Die App setzt die Cache-Markierung für Claude ans Ende jeder Anfrage, sodass die nächste dort alles Vorherige findet.
- **Genehmigungen und Rückgängig.** Änderungen und Befehle können auf Ihre Genehmigung warten. Sie können Änderungen Abschnitt für Abschnitt prüfen, einen ganzen Zug rückgängig machen (samt dem, was seine Befehle geändert haben) und je Werkzeug Regeln festlegen: erlauben, fragen oder verbieten.
- **Anpassbar.** Designs, Symbole, Erweiterungen mit eigenen Tabs und Panels sowie Hooks vor und nach Werkzeugaufrufen. Die Oberfläche gibt es in 15 Sprachen.
- **Benachrichtigungen.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, E-Mail, Lark, Feishu, Mattermost oder ein Webhook. Genehmigungen und Fragen lassen sich aus ntfy, Matrix, Zulip, Telegram oder von Ihrem eigenen Server beantworten. Ein weiterer Dienst ist eine Python-Datei.
- **Automatisierung.** Webhooks starten den Agenten aus CI, cron oder jedem Skript. Abläufe verbinden mehrere Agenten zu einem Workflow, zum Beispiel einen Entwickler und einen Prüfer auf einem anderen Modell. Ein Webhook kann einen ganzen Ablauf starten, der aus einer Fehlermeldung des Servers eine Korrektur macht, sie prüfen lässt, testet, pusht und bereitstellt, während Sie schlafen. `--server` führt alles ohne Fenster aus.

<a name="see-it-work"></a>
## In Aktion

### In einer halben Minute startklar

Beim ersten Start wählen Sie Sprache und Aussehen, das Modell und den Arbeitsordner. Die App erkennt llama.cpp, Strata, Ollama, LM Studio, vLLM oder Jan auf Ihrem Rechner. Sie kann sich auch mit einem Cloud-Dienst wie OpenRouter, Claude, OpenAI, DeepSeek, Groq oder Mistral verbinden und prüft Ihren Schlüssel vor dem Speichern.

![Erster Start: Sprache, erkannter Modellserver auf diesem Rechner, Ordner und erste Aufgabe](docs/media/setup.gif)

### Ihr Modellserver, gestartet von der App

Wählen Sie die Engine und eine fertige Einstellung: ein Chat mit dem ganzen Kontext, mehrere Chats und Unteragenten, wenig Videospeicher oder nur der Prozessor. Die App findet das Programm, listet die Modelle auf, die schon auf Ihrem Computer liegen (die von Strata selbst, die von Ollama, GGUF-Dateien aus LM Studio, Hugging Face und Ihren Ordnern, jeweils mit der Bilddatei), und schreibt den Befehl, den sie ausführt. Sie startet den Server, wartet, bis er antwortet, und beendet ihn, wenn die App schließt.

![Ein Modellserver: eine fertige Einstellung, ein Modell von diesem Computer, sein Name in Strata, gestartet](docs/media/servers.gif)

### Eine gemeinsame Konsole für Sie und den Agenten

Jeder Chat hat eine eigene Shell (PowerShell unter Windows, bash unter Linux), auch ein neuer Chat vor der ersten Nachricht. Wenn Sie etwas ausführen, sieht der Agent es mit Ihrer nächsten Nachricht. Er führt seine Befehle in derselben Shell aus, und Sie sehen sie direkt.

![Sie führen einen Befehl aus, und der Agent arbeitet in derselben Konsole weiter](docs/media/console.gif)

### Der Agent zeichnet, was Worte nicht ausdrücken können

Bitten Sie um Optionen, zeichnet der Agent sie direkt in seiner Antwort in den Farben Ihres Designs. Er zeigt etwa einen Entwurf, Varianten nebeneinander, ein Schaubild oder ein kleines Diagramm. Eine Schaltfläche in der Darstellung fügt Ihre Auswahl ins Eingabefeld ein, damit Sie sie absenden können. Die Darstellung läuft in einer Sandbox ohne Zugriff auf die App oder das Internet. Den Code können Sie mit einem Klick anzeigen.

![Zwei Tabellenlayouts in der Antwort. Ein Klick auf eines fügt die Auswahl ins Eingabefeld ein](docs/media/visuals.gif)

### Recherche, die zuerst ihren Plan zeigt

Schalten Sie die Recherche ein und stellen Sie eine Frage, die Quellen braucht. Vor der Suche zeigt der Agent einen Rechercheplan: wie er die Frage verstanden hat, was er klären will und wo er sucht. Sie können starten, eine andere Tiefe wählen oder schreiben, was geändert werden soll. Danach stellt er mehrere Suchanfragen gleichzeitig – an die integrierten Dienste, an Ihr eigenes SearXNG oder eine kostenpflichtige API –, liest die Seiten als Text, hält Funde mit Zitaten fest, die die App mit der Seite abgleicht, und antwortet mit Verweisen auf das Gelesene.

![Eine Frage, der Rechercheplan, mehrere Suchanfragen gleichzeitig, gelesene Seiten und eine Antwort mit Quellen](docs/media/research.gif)

### Jeder Unteragent hat einen eigenen Tab

Verteilen Sie Teile einer Aufgabe an Unteragenten. Jeder hat seinen eigenen Chat in einem eigenen Tab. Beobachten Sie, wie er liest und nachdenkt, während der Hauptagent wartet, oder lassen Sie ihn im Hintergrund arbeiten. Der Hauptagent sammelt die Ergebnisse. Sind Slots in llama.cpp aktiviert, nimmt der Unteragent einen freien Slot oder der Chat-Cache wird vorübergehend auf dem Serverlaufwerk gespeichert. Danach muss der Chat nicht erneut eingelesen werden.

Wenn ein Unteragent nicht weiterkommt, fragt er zuerst den Hauptagenten. Dieser antwortet aus dem Chat. Nur Fragen, die er nicht klären kann, gehen an Sie. Ein Unteragent kann auch ein Modell aus **Einstellungen → Andere Modelle** verwenden, etwa auf einem anderen Server oder bei einem anderen Anbieter, ebenfalls in einem eigenen Tab.

![Zwei Unteragenten bei der Prüfung: Einer fragt den Hauptagenten, der andere nutzt das Modell eines anderen Anbieters](docs/media/agents.gif)

### Abläufe: Zeichnen Sie Ihr Agententeam

Zeichnen Sie Blöcke für Planung, Programmierung und Prüfung. Jeder Block hat einen eigenen Systemprompt, eigene Werkzeuge (alle, nur lesende, ausgewählte oder keine), MCP und Unteragenten. In den erweiterten Einstellungen wählen Sie Modell und Anbieter, Schlussfolgerungstiefe, Temperatur und weitere Parameter, MCP-Server und Werkzeuge sowie die erlaubte Anzahl von Unteragenten. Verbinden Sie die Blöcke und beschreiben Sie in eigenen Worten, wann die Arbeit einer Verbindung folgt, etwa „die Tests schlagen fehl“ oder „das Layout hat sich geändert“. Der Block liest die Bedingung und wählt seinen Weg. Alternativ gibt es Vorlagen: immer, wenn sicher, wenn unsicher oder wenn etwas erwähnt wird. Der Hauptblock prüft die Abschlusskriterien und schickt die Arbeit zur nächsten Runde zurück, bis sie erfüllt sind. Dabei setzt er das Gespräch des Blocks fort oder startet es neu. Die Karte „Ziel“ legt die Abschlusskriterien, vorherige Prüfungen und die anschließenden Schritte fest: benachrichtigen, committen, pushen oder bereitstellen. Schlägt etwa ein Test fehl, geht seine Ausgabe an den gewählten Block.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Ein Ablauf mit einer Bedingung in eigenen Worten, einer Prüfung auf einem eigenen Modell und einem Durchlauf, der nach einer Nachbesserung fertig ist](docs/media/schemes.gif)

### Jeder Agent erhält nur, was er braucht

In einem Ablauf hat jeder Block eigene Werkzeuge, MCP-Server, ein eigenes Modell und eigene Berechtigungen. In diesem Beispiel hat der Recherche-Agent über den Server network Zugriff auf das Internet. Von den Werkzeugen des Servers steht ihm nur `http_request` zur Verfügung. Damit liest er die aktuelle Dokumentation des Dienstes. Der Programmier-Agent hat keinen Zugriff auf das Internet oder auf MCP. Ihm stehen nur die ihm zugewiesenen Dateiwerkzeuge zur Verfügung. Braucht er etwas aus dem Web, fragt er den Recherche-Agenten. Dieser sucht die Information und antwortet. Ebenso können Sie das Senden von Daten nach außen auf den Block beschränken, der prüft, ob das Senden sicher ist.

![Der Recherche-Agent hat Internetzugriff, der Programmier-Agent nicht. Der Programmier-Agent fragt, der Recherche-Agent liest die aktuelle Dokumentation und antwortet](docs/media/access.gif)

<sub>Für den Clip wird die Dokumentationsseite auf diesem Computer bereitgestellt. Die Anfrage läuft über den Server network, der mit der App geliefert wird.</sub>

### Webhooks: Den Agenten auf Abruf starten

Ein Webhook hat eine eigene Adresse und ein Token, einen Ordner und Anweisungen. Senden Sie ihm eine Nachricht und Dateien mit `curl`, aus der CI oder aus der Fehlerbehandlung eines Skripts. Der Agent beginnt dann mit der Arbeit. Danach kann die App committen und pushen, einen Befehl ausführen und Ihr Handy benachrichtigen. Genehmigungsanfragen während des Laufs erreichen Ihre Kanäle mit Antwortfunktion. Auf einem Server läuft `main.py --server` ohne Fenster. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Ein fehlgeschlagener Nachtlauf ruft den Webhook auf. Der Agent behebt den Fehler und fragt vor Änderung und Push über ntfy auf dem Handy nach](docs/media/automation.gif)

<sub>Das Handy wurde in den Clip eingeblendet. Es zeigt, was die App an einen lokalen ntfy-Server gesendet hat. Die Schaltflächen antworten über denselben Server, wie in der ntfy-App.</sub>

### Ein Server, der sich selbst repariert: Ein Webhook startet einen Ablauf

Ein Webhook kann statt eines einzelnen Agenten einen Ablauf starten. Um 3 Uhr morgens fällt der Parser auf Ihrem Server aus, und seine Fehlerbehandlung sendet das Protokoll an den Webhook. Der Ablauf übernimmt die Arbeit in seinem eigenen Ordner. Der Agent für die Korrektur findet die Ursache im Protokoll und korrigiert den Code. Der Hauptblock prüft die Korrektur, anschließend läuft der Parser zur Kontrolle. Schlägt die Kontrolle fehl, geht die Aufgabe mit der Ausgabe zurück an den Agenten für die Korrektur. Danach pusht der Ablauf die Korrektur, stellt den Parser wieder auf dem Server bereit und meldet Ihrem Handy, was ausgefallen ist und was er unternommen hat. Dafür muss niemand wach sein. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Ein Parser auf einem Server fällt aus und sendet sein Protokoll. Ein Ablauf korrigiert den Code, prüft die Korrektur, führt den Parser aus, pusht und stellt die Änderung bereit und benachrichtigt das Handy](docs/media/oncall.gif)

<sub>Das Serverterminal und das Handy wurden in den Clip eingeblendet. Zu sehen sind die tatsächliche Ausgabe des Parsers vor und nach der Korrektur sowie das, was die App an einen lokalen ntfy-Server gesendet hat.</sub>

### Anders entschieden? Die ganze Runde rückgängig machen

Für jede Runde werden Kopien der betroffenen Dateien aufbewahrt. Sehen Sie sich die Änderungen an und stellen Sie mit zwei Klicks den vorherigen Stand wieder her. Spätere Runden werden ebenfalls rückgängig gemacht. Der Agent erfährt, dass die Dateien wiederhergestellt wurden.

![Dateien einer Runde, ein Diff und die rückgängig gemachte Runde](docs/media/undo.gif)

### Alle Änderungen im Blick

Sehen Sie zeilenweise, welche Dateien sich in einer Runde gegenüber dem Chatbeginn oder Git geändert haben. Genehmigen Sie Änderungen einzeln, nach Abschnitten oder für die gesamte Sitzung.

![Die Änderungen der Sitzung und das Diff einer Datei](docs/media/changes.png)

### Wofür ging die Zeit drauf?

Die Zeitleiste des Durchlaufs sagt es zuerst in Worten: worauf der Durchlauf am längsten wartete und welcher Schritt am meisten Zeit nahm. Dann listet sie die Schritte des Durchlaufs auf, jeden mit seiner Dauer und seiner Stelle in der Zeit; kurze Schritte und Unteragenten öffnen sich per Klick. Die ausführliche Ansicht, die Sie in den Einstellungen wählen, zeigt mehr Zahlen: einen Streifen für den Agenten und für jeden Unteragenten, Vergrößern bis zum einzelnen Schritt und den Servercache für jeden von ihnen.

![Zeitleiste des Durchlaufs: das längste Warten in Worten, die Anteile der Zeit und die Schritte des Durchlaufs, jeder an seiner Stelle in der Zeit](docs/media/timeline.png)

### Aussehen nach Wunsch

Wechseln Sie Themes mit einem Klick und beobachten Sie den Chat hinter den Einstellungen. Fügen Sie eine eigene SVG-, GIF- oder WebP-Animation für die Zeit hinzu, in der das Modell nachdenkt oder ein Werkzeug läuft.

![Mehrere Themes im Wechsel, gefolgt von einer eigenen Animation fürs Nachdenken](docs/media/customize.gif)

### In Ihrer Sprache

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt und 中文.

![Die Oberfläche nacheinander in allen fünfzehn Sprachen](docs/media/languages.gif)

<a name="download"></a>
## Herunterladen

Startfertige Pakete finden Sie auf der **[Releases-Seite](https://github.com/NjProVk/workroom-agent/releases/latest)**. Python und alles Nötige sind enthalten.

| System | Datei | Anleitung |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Installation für Ihr Benutzerkonto ohne Administratorrechte. Eintrag im Startmenü und Updates über die bestehende Installation. |
| Windows, ohne Installation | `WorkroomAgent-<version>-windows-x64-portable.zip` | An einem beliebigen Ort entpacken und `Workroom Agent.exe` starten. |
| macOS 11+ (Apple Silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | *Workroom Agent* in den Ordner „Programme“ ziehen. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Mit `chmod +x` ausführbar machen und starten. |
| Linux x64, Ordner | `WorkroomAgent-<version>-linux-x64.tar.gz` | Entpacken und `./workroom-agent` starten. `./install-desktop-entry.sh` fügt die App zum Menü hinzu. |
| Beliebiges System, kleines Paket | `WorkroomAgent-<version>-source.zip` | Etwa 2 MB. Benötigt Python 3.11+. In `app/` erst `setup`, dann `start` ausführen. |

Die Datei `SHA256SUMS.txt` neben den Paketen enthält alle Prüfsummen. Die Pakete sind noch nicht signiert. Windows kann *Der Computer wurde durch Windows geschützt* anzeigen (**Weitere Informationen → Trotzdem ausführen**). Unter macOS klicken Sie beim ersten Start mit der rechten Maustaste auf die App und wählen **Öffnen**.

Jede Datei trägt außerdem GitHubs Herkunftsnachweis: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` bestätigt, dass sie aus diesem Repository von seinem Release-Workflow gebaut wurde.

**Außerdem benötigen Sie** Google Chrome oder Microsoft Edge. Das Fenster öffnet sich als App-Fenster eines dieser Browser. Fehlen beide, nutzt die App ein eingebautes Fenster. Sie brauchen auch ein Modell: `llama-server` von [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio oder eine OpenAI-kompatible API.

**Beim ersten Start** fragt die Einrichtung nach Sprache und Aussehen, findet einen Modellserver auf Ihrem Rechner oder verbindet sich mit Ihrem Schlüssel mit einem Cloud-Dienst und fragt nach dem Arbeitsordner. Über **Einstellungen → Verbindung** können Sie die Einrichtung erneut öffnen. Einmal am Tag prüft die App GitHub Releases auf eine neue Version. Das lässt sich unter **Einstellungen → Über die App** abschalten. Das Windows-Installationsprogramm aktualisiert die App und behält Chats und Einstellungen. Unter **Einstellungen → Profile** exportieren Sie Ihre Einstellungen ohne Schlüssel in eine Datei für einen anderen Rechner.

<details>
<summary><b>Aus dem Quellcode starten</b></summary>

Die Engine gehört zu diesem Repository (`agent_sim/`). Ein Klon enthält alles.

Unter Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # erstellt .venv und installiert die Abhängigkeiten der App und der Engine
.\start.bat      # öffnet Workroom Agent
```

Unter macOS oder Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # erstellt .venv mit Python 3.11+ (auf dem Mac zuerst brew install python@3.12 ausführen)
./start.sh       # öffnet Workroom Agent
```

Auf dem Mac legt **Einstellungen → Über die App → Verknüpfung erstellen** *Workroom Agent.app* im Ordner „Programme“ ab. Launchpad und Spotlight finden die App dort. In Tastenkürzeln übernimmt ⌘ die Rolle von Ctrl. Unter Windows fügt dieselbe Schaltfläche die App zum Startmenü hinzu.

```powershell
.\start-console.bat    # mit Konsolenfenster für die Ausgabe der App
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # eingebautes Qt-Fenster anstelle von Chrome/Edge
```

Die Release-Dateien werden auf jedem System mit `python packaging/build_bundle.py full` erstellt. Für das kleine Archiv wird `source` verwendet. Bei einem Versions-Tag erstellt `.github/workflows/release.yml` alle Pakete.

</details>

<details>
<summary><b>Die Konsole ohne Fenster</b></summary>

Dieselbe Installation läuft auch als Terminalagent. `--cli` öffnet die Konsole der Engine im aktuellen Terminal. Sie arbeitet in dem Ordner, in dem Sie sie starten. Qt wird dabei nicht geladen.

```powershell
.\start-cli.bat                 # aus einem Klon (./start-cli.sh unter macOS und Linux)
.\start-cli.bat --mode chat     # übergibt alle Argumente an die Konsole. --help zeigt sie an
workroom-cli.cmd                # in Windows-Paketen neben Workroom Agent.exe
```

Starten Sie in den Paketen für macOS und Linux den Launcher mit `--cli` (`./workroom-agent --cli` oder `Workroom Agent.app/Contents/MacOS/Workroom Agent --cli`). Die Konsole liest die Verbindungseinstellungen aus `agent_sim/config.ini` oder `~/.agent_sim/config.ini`. Kopieren Sie zum Einrichten `agent_sim/config.ini.example`. Verwenden Sie bei einem fertigen Paket `~/.agent_sim/config.ini`, weil ein Update den App-Ordner ersetzt.

</details>

<a name="all-features"></a>
## Alle Funktionen

<details>
<summary><b>Chats und Arbeitsbereiche</b></summary>

- Arbeitsbereiche mit Namen, einem oder mehreren Ordnern und ihren Chats in einer Baumansicht.
- Mehrere Chats gleichzeitig, jeweils mit eigenem Engine-Prozess, Berechtigungen, Speicher und MCP-Verbindungen.
- Zwei Chats nebeneinander, eine Übersicht für lange Chats, Lesezeichen und eine Suche mit Filtern über alle Chats.
- Nachrichten bearbeiten, löschen oder erneut senden. Von jeder Nachricht einen neuen Chat abzweigen. Antworten neu erstellen und frühere Varianten behalten.
- „Dazu fragen“: Markieren Sie Text in einer Antwort, um ihn in Ihrer nächsten Nachricht zu zitieren.
- Visualisierungen in Antworten mit Entwürfen, Schaubildern und kleinen Diagrammen in den Farben Ihres Designs und mit Schaltflächen, die eine Antwort ins Eingabefeld einfügen.
- Medien in Antworten: Ein Bild, ein GIF, ein Video oder eine Audiodatei, die der Agent per Pfad oder Link nennt, wird im Chat gezeigt und per Klick größer geöffnet. GIFs können bis zum Öffnen stillstehen; eine Datei aus dem Web wird nur geladen, wenn Sie es erlauben.
- Dateipfade in Antworten sind anklickbar. Sie öffnen die Zeile in der Datei oder ihre Änderungen.
- Bilder und Dateien per Drag-and-drop oder Einfügen anhängen.
- Sitzungen aus der Engine-Konsole importieren. Chats als Markdown oder HTML exportieren.
- Gelöschte Chats bleiben im Papierkorb. Die Datenbank wird täglich kopiert.

</details>

<details>
<summary><b>Der Agent bei der Arbeit</b></summary>

- Berechtigungsmodi (vor Änderungen nachfragen, Änderungen annehmen, nur planen oder Vollzugriff) und Regeln zum Erlauben, Nachfragen und Verweigern.
- Eine kurze Beschreibung des Agenten zum Zweck jedes Befehls, die im Chat, in der Liste der Hintergrundbefehle und auf der Freigabekarte über dem Befehl steht.
- Ein Planungsschritt vor jeder Runde, der das Projekt lesen darf und pro Nachricht ein- oder ausgeschaltet werden kann.
- Aktuelle Aufgabenliste des Agenten direkt über dem Eingabefeld.
- `/goal <condition>` lässt den Chat Runde für Runde weiterarbeiten, bis eine Prüfung bestätigt, dass die Bedingung erfüllt ist.
- Unteragenten im Hintergrund oder einer nach dem anderen, jeweils mit eigenem Tab und Chat. Einem Unteragenten können Sie schreiben, während er arbeitet: Unter seinem Verlauf steht ein Feld, und er liest die Nachricht, sobald sein aktueller Schritt endet.
- Nachrichten, die Sie während der Arbeit senden, warten auf den aktuellen Schritt. Mit **Jetzt senden** gehen sie sofort an den Agenten.
- „Nachdenken stoppen“ für ein Modell, das zu lange nachdenkt. Danach arbeitet es auf Grundlage seiner bisherigen Erkenntnisse weiter.
- Skills: `/skill-name task` startet einen installierten Skill mit Ihrer Nachricht. `/skills` listet die verfügbaren Skills.
- Eigene Slash-Befehle (Einstellungen → Befehle): ein Name und ein Text mit Platzhaltern für das, was Sie danach eingeben. Ein Befehl sendet den Text, setzt ihn ins Eingabefeld, startet damit einen neuen Chat oder gibt ihn an einen Unteragenten.
- MCP-Server mit Internetzugriff (Webseiten als bereinigter Text, APIs und DNS) und einem vom Agenten gesteuerten Browser, den Sie beobachten und übernehmen können.
- Hooks führen Ihre Skripte vor oder nach Werkzeugaufrufen aus, um den Aufruf zu prüfen oder abzulehnen, Argumente zu ändern oder einen Linter zu starten.
- Beim Rückgängigmachen einer Runde werden vom Agenten geschriebene und durch seine Konsolenbefehle veränderte Dateien wiederhergestellt. Ein verstecktes Git-Repository pro Chat speichert die Kopien. Das `.git` Ihres Projekts bleibt unberührt.
- Ein gemeinsames Notizbuch des Agenten für alle Chats, ein weiteres pro Projekt und Projektanweisungen in `AGENTS.md`.
- Recherche: Der Agent stellt mehrere Suchanfragen gleichzeitig, liest die Seiten, hält Zitate in Notizen fest und verweist auf die gelesenen Quellen. Die App prüft die Zitate. Es gibt Profile für technische und wissenschaftliche Fragen, Nachrichten und weitere Themen, integrierte Suchdienste (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) und eigene Dienste wie Ihre SearXNG-Instanz oder eine kostenpflichtige API. Vor der ersten Suche zeigt der Agent einen Rechercheplan – wie er die Frage verstanden hat und was er klären will – und wartet auf Ihre Antwort.
- Experimentelle Funktionen (Einstellungen → Experimentell), jede aus, bis Sie sie einschalten: fremde Schriften werden schon beim Streamen aus Antworten genommen (ein chinesisches oder kyrillisches Wort, das ein lokales Modell in eine andere Sprache einstreut), und ein Aufruf, dessen Dateiname oder Befehl ähnlich aussehende Buchstaben eines anderen Alphabets enthält, wird einmal zurückgehalten; eine Aufgabenwarteschlange, die der Agent nacheinander abarbeitet, mit Übersicht; ein Board der Chats nach dem, was sie gerade tun; die eigene Prüfung des Projekts (Linter, Tests, Build) am Ende eines Zugs, wobei Fehlgeschlagenes an den Agenten zurückgeht; eine Zeile unter der Antwort, die sagt, was nach der letzten Änderung geprüft wurde, was fehlschlug und was nicht getan wurde, nach den Aufzeichnungen der App selbst, ohne ein Modell zu fragen; eine Projektbibliothek aus PDF, Word, Markdown und Webseiten, die der Agent durchsucht und zitiert; eine Seite fürs Telefon in Ihrem Netz; Schlüssel und Passwörter, vor Modellen außerhalb Ihres Computers verborgen; eine Zusammenfassung beim Komprimieren in der eigenen zwischengespeicherten Anfrage des Chats; Websites, die JavaScript brauchen, über ein verborgenes Chrome gelesen, wobei jede Anfrage der Seite wie die des Agenten selbst geprüft wird.
- Geplante Aufgaben und Desktop-Benachrichtigungen.

</details>

<details>
<summary><b>Benachrichtigungen, Webhooks und Abläufe</b></summary>

- Benachrichtigungskanäle: Telegram, ntfy, Gotify, Pushover, Slack, Discord, E-Mail (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip und ein allgemeiner JSON-Webhook mit eigener Vorlage für den Anfrageinhalt. Legen Sie pro Kanal fest, welche Ereignisse er erhält: Abschluss oder Fehler einer Runde, Genehmigung, Frage, Nachricht des Agenten, Webhook-Aufgabe oder Ablauf.
- Kanäle mit Antwortfunktion antworten dem Agenten: ntfy (Schaltflächen), Matrix (Wörter oder 👍 / 👎), Zulip (Wörter), Telegram (Schaltflächen und Antworten) und Ihr Server (über den allgemeinen Webhook). Einwegkanäle empfangen nur. Die erste Antwort zählt, egal aus welchem Kanal.
- Ein eigener Kanal ist eine Python-Datei im Kanalordner. Das Formular in den Einstellungen entsteht aus ihren Feldern ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). „Anleitung für eine KI kopieren“ erstellt die Anleitung, mit der eine KI die Datei schreiben kann.
- Webhooks mit eigenem Token, Ordner, Anweisungen und Berechtigungsmodus. Danach sind Git-Commit oder Push, ein Befehl und eine Benachrichtigung möglich. Dazu gibt es eine Statusadresse und `--server` für Rechner ohne Bildschirm ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Abläufe verbinden Blöcke mit eigenen Prompts, Werkzeugen, MCP und Unteragenten über Bedingungen. Der Hauptblock prüft das Ergebnis und schickt Arbeit zurück. Sie können ein Schrittlimit und Aktionen nach Abschluss festlegen ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Lokale Modelle</b></summary>

- Ihr eigenes Modell mit einem Klick: Die App wählt für die Grafikkarte und den Speicher dieses Computers einen Engine-Build und ein Modell aus, lädt sie herunter (eine Unterbrechung oder Pause kostet nichts), prüft ihre SHA-256, startet das Modell und bittet es um eine Antwort und einen Werkzeugaufruf. Engine, Build, Modell, Ordner und ein Spiegelserver von Hugging Face lassen sich alle ändern.
- Modellserver, die die App startet (Einstellungen → Modellserver): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM oder ein eigener Befehl, mit fertigen Einstellungen. Programm und Modelle werden auf diesem Computer gefunden, die Bilddatei eines Modells kommt mit, und der Server wird beobachtet, bis er antwortet.
- Die Planungsanfrage wiederholt die Arbeitsanfrage, damit beide denselben Servercache nutzen.
- Der Verlauf behält jede Nachricht so, wie der Server sie gelesen hat, mit Plan und Arbeitsnotizen, sodass die nächste Anfrage mit der letzten beginnt. Server, die ihren Cache nur dort halten, wo eine Anfrage endete (Strata, llama.cpp mit hybriden Modellen), lesen nur das Neue.
- Der Berechtigungsmodus und die genehmigungspflichtigen Werkzeuge werden mit Ihrer Nachricht übermittelt. Verzögert geladene Werkzeuge laufen über ein festes Werkzeug, damit sich die Werkzeugliste nicht ändert.
- llama.cpp-Slots: Jeder Chat behält seinen Slot, und Unteragenten nehmen freie Slots. Mit `--slot-save-path` wird der Chat-Cache auf dem Serverlaufwerk gespeichert, solange der Slot anderweitig belegt ist, und danach wieder geladen.
- Die Kontextanzeige nutzt die Angaben des Servers. Der Kontext kann automatisch komprimiert werden. Wenn ein Modell nicht mehr antwortet, beendet die App das Warten. Nach einem Netzwerkabbruch versucht sie die Runde erneut, bei Bedarf mit einem Ersatzmodell.
- Steuerbares Komprimieren: Ihre feste Vorgabe, was eine Zusammenfassung behält, angeheftete Nachrichten, die wörtlich bleiben, und die ersetzten Nachrichten vollständig im Ordner des Chats, wo der Agent sie nachschlagen kann.
- Statistik über alle Chats mit Token, Zeit und Cache-Nutzung nach Tag und Modell sowie den längsten Runden.

</details>

<details>
<summary><b>Oberfläche</b></summary>

- 15 Sprachen, helle, dunkle und eigene Themes. Fügen Sie JSON ein, das eine KI anhand der integrierten Formatbeschreibung erstellt hat.
- Eigene Symbole, Logos und Animationen (SVG, GIF, WebP oder PNG beim Nachdenken oder während ein Werkzeug läuft).
- Erweiterungen: kleine isolierte Blöcke mit einem Tab, einem Bereich oder einer Zeile unter dem Eingabefeld ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Spracheingabe über Ihren eigenen Spracherkennungsserver (whisper.cpp oder OpenAI-kompatibel).
- Antworten vorlesen lassen, mit den Stimmen des Systems oder einem eigenen Sprachserver; Code, Links und Tabellen werden übersprungen.
- Tastenkürzel für alle Aktionen, eine Befehlspalette und ein Symbol im Infobereich.

Jede Funktion, die das Verhalten des Agenten ändert, lässt sich in den Einstellungen abschalten.

</details>

<a name="faq"></a>
## FAQ

**Welche Modelle funktionieren?** Alle mit einer OpenAI-kompatiblen API. Die App ist auf `llama-server` von llama.cpp und dessen Prompt-Cache, Slots und Tokenzählung abgestimmt. Ollama, OpenRouter und andere kompatible Server funktionieren ebenfalls. Am besten eignen sich Modelle, die Werkzeuge gut aufrufen können, weil der Agent damit Dateien ändert und Befehle ausführt.

**Wohin gelangt mein Code?** Nur an den konfigurierten Modellserver. Mit lokalem llama.cpp bleiben die Daten auf Ihrem Rechner.

**Warum ist die Engine separat?** Die Engine (`agent_sim/` in diesem Repository) läuft auch selbstständig als Konsolenagent (`--cli`). Die Desktop-App startet einen Engine-Prozess pro Chat und lässt die Engine-Konfiguration unverändert.

**Wo liegen meine Daten?** Im Datenordner der App, den Sie über **Einstellungen → Über die App** öffnen. Dort liegen Chats in SQLite, Einstellungen, das Notizbuch und Anhänge. Der API-Schlüssel wird von Windows DPAPI oder dem Systemschlüsselbund unter Linux geschützt. `scripts/recover_chats.py` sucht in einer Kopie des Ordners nach aus der Datenbank gelöschten Chats.

**Was ist mit macOS?** Die App läuft mit `./setup.sh` und `./start.sh` und erstellt eine eigene App im Ordner „Programme“. Sie wurde noch nicht auf einem echten Mac getestet. Erfahrungsberichte sind willkommen.

**Kann ich dem Agenten am Handy antworten?** Ja. Wenn Sie Telegram, ntfy, Matrix oder Zulip unter „Einstellungen → Benachrichtigungen“ eingerichtet haben, erhalten Sie dort Genehmigungsanfragen und Fragen des Agenten und können darauf antworten. Ein Telefon in Ihrem Netz kann auch eine eigene Seite öffnen (Einstellungen → Experimentell, „Seite fürs Telefon“): die Chats, Bestätigungen, eine Nachricht an den Agenten und die geänderten Dateien; Zugang über einen Code, den der Computer anzeigt.

**Wurde die App mit einem echten Modell getestet?** Ja, bisher einmal. Im Dezember 2026 lief sie mit einem lokalen Qwen4 35B-A3B (Q6, über Strata auf einer GPU, etwa 100 Token pro Sekunde): 23 Szenarien, rund hundert Durchläufe des Agenten, vom einfachen Chat bis zu Programmieraufgaben mit Genehmigungen, Unteragenten, MCP-Servern, Abläufen und Recherche. Abgestürzt ist nichts, aber der Lauf hat 13 Fehler gefunden. Alle sind behoben. Zwölf der Korrekturen wurden danach mit demselben Modell geprüft. Für die dreizehnte gibt es nur einen automatischen Test. Andere Modelle, Linux, macOS, Benachrichtigungskanäle, Webhooks, die Handy-Seite, das Browser-MCP und Sprache waren nicht Teil dieses Laufs. Davon abgesehen arbeitet der Autor jeden Tag mit Workroom Agent, mit lokalen Modellen.

## Bekannte Einschränkungen

- Die Oberfläche wird für Arabisch und Urdu noch nicht gespiegelt. Nachrichtentext läuft von rechts nach links.
- Das Speichern des Chat-Caches erfordert llama.cpp mit `--slot-save-path`. Bei langen Gesprächen belegen die Dateien mehrere hundert MB bis mehrere GB.
- Dateiansichten und Diffs sind schreibgeschützt. Änderungen nimmt der Agent vor.
- Ein Ablauf führt jeweils einen Block aus. Parallele Zweige sind noch nicht verfügbar.
- macOS ist vorbereitet, wurde aber noch nicht auf einem echten Mac getestet.

## Entwicklung

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # nur wenn Chrome nicht installiert ist
.\.venv\Scripts\python.exe -m pytest -q tests
```

Die Tests laufen mit der echten Engine (`agent_sim/`) und einem lokalen OpenAI-kompatiblen Server mit vorgegebenen Antworten. Sie rufen kein echtes Modell auf. `scripts/demo/record.py` zeichnet die GIFs oben auf dieselbe Weise auf und benötigt ffmpeg. Die Tests der Engine: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Ein Lauf mit einem echten Modell ist in den [FAQ](#faq) beschrieben.

Vor jedem Commit läuft `scripts/check_private.py`. `setup` aktiviert den Hook. Manuell geht das mit `git config core.hooksPath .githooks`. Die Prüfung blockiert Skills, MCP-Werkzeuge, `config.ini`, Chats und Schlüssel aus dem Engine-Ordner sowie Dateien, die Ihren Benutzerordner nennen.

```text
workroom-agent/
├── main.py                 # Einstiegspunkt: Fenster oder --cli für die Konsole (sim_gui/launch.py)
├── agent_sim/              # Engine mit Agent, Werkzeugen, MCP, Skills, Unteragenten und Konsole
├── sim_gui/
│   ├── app.py              # Start und Qt-Fenster als Ausweichlösung
│   ├── web_host.py         # Chrome/Edge-Fenster, lokaler WebSocket und Seiten
│   ├── bridge.py           # Seitenanfragen, Chats und Streaming
│   ├── channel_hub.py      # Benachrichtigungskanäle: Karten und Antworten
│   ├── webhooks.py         # Webhook-Server und seine Läufe
│   ├── schemes.py          # Abläufe: Blöcke, Verbindungen und Hauptblock
│   ├── terminal_host.py    # Konsolen der Chats
│   ├── engine/             # Engine-Prozess: Worker, Modellwarteschlange, Slots, Hooks, Prüfung…
│   ├── services/           # Einstellungen, Datenspeicherung, Suche, Skills, Statistik, Sprache, Konsole, Kanäle…
│   ├── frontend/           # HTML, CSS und JavaScript der Oberfläche, Übersetzungen
│   └── builtin_extensions/ # Zeitleiste einer Runde
├── scripts/                # Übersetzungen, Chat-Wiederherstellung, Demo-Aufnahme, Prüfung auf private Dateien
├── docs/                   # Anleitung, Erweiterungs- und Theme-Formate, Architektur, Medien
├── packaging/              # Release-Pakete für Windows, macOS und Linux
└── tests/
```

HTML, CSS und JavaScript stellen die Oberfläche dar. Prozesse, Berechtigungen, Dateien, Einstellungen, Schlüssel und Speicherung sind in Python umgesetzt. Node.js und ein Frontend-Build sind nicht erforderlich.

## Übersetzungen

Die Oberflächentexte liegen in [sim_gui/frontend/locales](sim_gui/frontend/locales). Quelle ist `en.json`. Für eine neue Sprache kopieren Sie `en.json`, benennen die Datei nach dem Sprachcode (etwa `pt-BR.json`), übersetzen die Werte und setzen `languageName`. [scripts/locales.py](scripts/locales.py) prüft, ob jede Sprache vollständig ist:

```powershell
python scripts/locales.py check            # prüft alle Zeichenfolgen und dieselben {placeholders} für jede Sprache
python scripts/locales.py missing todo     # fehlende Zeichenfolgen auf Englisch, eine Datei je Sprache
python scripts/locales.py merge todo       # fügt die übersetzten Dateien wieder zusammen
```

Eine ausführliche Anleitung für alle Bereiche der App finden Sie in [docs/GUIDE.de.md](docs/GUIDE.de.md).

## Lizenz

[Apache License 2.0](LICENSE). Nutzen, ändern und weitergeben, auch kommerziell; Copyright- und Lizenzhinweise bleiben erhalten.
