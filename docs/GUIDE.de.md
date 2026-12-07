# Workroom Agent — ausführliche Anleitung

Eine Kurzbeschreibung, die Installation und den ersten Start finden Sie im [README](../README.md). Diese Anleitung beschreibt die App Abschnitt für Abschnitt.

Eine lokale Python-Desktop-App für die bestehende Engine `agent_sim`. Sie hat ein helles und ein dunkles Theme, eine Seitenleiste für Arbeitsbereiche und Chats sowie einen Bereich mit Tabs. Sie nutzen Ihre eigene Engine, Ihre Modelle und Ihre API.

Die Oberfläche verwendet das Konsolenprojekt direkt. Sie enthält keine Kopie der Agentenlogik und ändert weder `config.ini`, `mcp_servers.json`, `.runtime_project` noch den Quellcode des Projekts.

![Hauptansicht von Workroom Agent](screenshots/home.png)

## Starten

Eine veröffentlichte Version starten Sie wie jede andere App. Unter Windows öffnen Sie sie über das Startmenü oder `Workroom Agent.exe`, unter macOS aus dem Ordner „Programme“. Unter Linux starten Sie das AppImage oder `./workroom-agent`. Welche Datei Sie für Ihr System herunterladen müssen, steht in der [README](../README.md#download).

Wenn Sie das Repository geklont haben, führen Sie einmal **`setup.bat`** aus (unter macOS und Linux `./setup.sh`), danach **`start.bat`** (`./start.sh`). Die Engine liegt im Ordner `agent_sim` dieses Repositorys. Weitere Downloads sind daher nicht nötig. Unter Windows öffnet die App über `pythonw.exe` ein einzelnes Fenster ohne Konsole. Das Fenster von `start.bat` erscheint kurz und schließt sich. Mit **Einstellungen → Über die App → Verknüpfung erstellen** legen Sie Verknüpfungen auf dem Desktop und im Startmenü an, die das App-Fenster direkt öffnen. Beim Start ohne Konsole schreibt die App ihre gesamte Ausgabe in `agent-sim.log` im Datenordner. Wenn der Start fehlschlägt, steht der Grund in einem Meldungsfenster und in `agent-sim-start-error.log` neben `main.py`. Um die Ausgabe sofort zu sehen, starten Sie die App mit **`start-console.bat`**.

Alternativ starten Sie die App in PowerShell aus dem Repository-Ordner.

```powershell
.\.venv\Scripts\python.exe main.py
```

Sie können die App auch mit einer anderen Engine oder einem anderen Projekt starten.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

Mit `--data-dir "D:\agent-sim-data"` wählen Sie einen eigenen Datenordner, etwa für ein unabhängiges Testprofil.

## Erste Sitzung

1. Prüfen Sie in **Einstellungen → Verbindung** den Endpunkt und die „Modell-ID“. Beim ersten Start übernimmt die Oberfläche sie aus `agent_sim/config.ini` und `AGENT_SIM_*`.
2. Erstellen Sie mit dem Ordnersymbol in der Seitenleiste einen Arbeitsbereich, oder wählen Sie unter dem Eingabefeld einen Ordner aus.
3. Wählen Sie Modell und Berechtigungsmodus, beschreiben Sie die Aufgabe und drücken Sie Enter.
4. Genehmigungsanfragen und Fragen des Agenten erscheinen direkt über dem Eingabefeld.
5. Die Schaltfläche rechts öffnet Sitzungs- und Git-Änderungen, Dateien, Statistik, Unteragenten und den integrierten MCP-Browser.

## Arbeitsbereiche

Ein Arbeitsbereich hat einen Namen, einen oder mehrere Ordner und eigene Chats. Die Seitenleiste zeigt sie als Baum. Der Pfeil klappt den Bereich ein, `+` öffnet darin einen neuen Chat und ein Rechtsklick oder `⋯` öffnet die Optionen zum Bearbeiten und Löschen.

Der erste Ordner ist der Hauptordner. Neue Chats beginnen dort. Einen anderen Ordner wählen Sie unter dem Eingabefeld. Der Agent kann auf alle Ordner des Arbeitsbereichs zugreifen. Sie werden der Engine als Arbeitsverzeichnisse hinzugefügt und im Kontext aufgeführt. Das Löschen des Arbeitsbereichs lässt Chats und Ordner auf dem Laufwerk. Chats ohne Arbeitsbereich stehen unter „Letzte Sitzungen“. Verschieben Sie einen Chat über sein Menü.

Neue Chats in einem git-Projekt können auf einem eigenen Branch arbeiten (**Einstellungen → Agent → Arbeitsort für neue Chats in einem git-Projekt**). Du kannst einen eigenen Branch pro Chat oder einen gemeinsamen Branch für die Chats eines Arbeitsbereichs wählen. Der Branch liegt in einem separaten Ordner (ein git worktree im Datenordner der App). So bleiben parallele Chats voneinander getrennt und die Arbeitskopie des Projekts bleibt so, wie du sie hinterlassen hast. Von git ignorierte Dateien wie Abhängigkeiten und `.env` fehlen in diesem Ordner. In der Kopfzeile des Chats steht der Branch. Über das Chatmenü kannst du ihn ins Projekt mergen oder mit seinem Ordner löschen. Bei einem Merge-Konflikt bleibt das Projekt unverändert. Für Abläufe und Webhooks gibt es denselben Schalter pro Lauf.

## Sitzungen aus der Konsole importieren

**Sitzung importieren** zeigt eine durchsuchbare Liste der Konsolensitzungen, sodass Sie die Dateien nicht selbst suchen müssen. **Datei auswählen…** nimmt `conversation.json`, `history.jsonl`, einen `/dump`-Dump oder einen Desktop-Export entgegen.

Beim Import wird das Schrittprotokoll `history.jsonl` gelesen, denn `conversation.json` enthält nur den komprimierten Speicher mit je einer Benutzernachricht und einer zusammengefügten Antwort pro Durchlauf. Wiederhergestellt werden das Nachdenken, Text zwischen Schritten, Werkzeugaufrufe mit allen Argumenten und Ergebnissen, Fehler, Token und Arbeitszeit. Die Blöcke werden wie in einem neuen Chat gruppiert. Bei `/dump` sucht die App automatisch im Engine-Archiv nach dem Protokoll.

Durchläufe aus einer früheren Sitzung kommen aus dem Schnappschuss und dem Protokoll `working_memory`. Dort hat die CLI die Ergebnisse auf 8.000 Zeichen gekürzt und das Nachdenken pro Durchlauf zusammengefügt. Technische Zusätze wie `[RESTORED HISTORICAL SESSIONS…]` sind in Benutzernachrichten ausgeblendet. Das Modell erhält sie weiterhin.

Nach dem Import lässt sich der Chat fortsetzen. Um Sitzungen zu aktualisieren, die eine ältere App-Version importiert hat, importieren Sie sie erneut.

## Im Chat arbeiten

- **Bearbeiten und löschen.** Zeigen Sie auf eine Nachricht, um ihre Schaltflächen zu sehen. Dieselben Aktionen stehen im Kontextmenü. Nach einer Bearbeitung wird der Kontext des nächsten Durchlaufs aus dem sichtbaren Verlauf neu aufgebaut.
- **Erneut senden.** Diese Schaltfläche beim Bearbeiten Ihrer Nachricht entfernt alles danach und startet den Durchlauf erneut.
- **Generierung fortsetzen.** Die Schaltfläche erscheint bei einer unterbrochenen Antwort, etwa nach einem Verbindungsabbruch. Die Antwort wird in derselben Nachricht fortgesetzt und behält den bereits empfangenen Teil.
- **Code.** Codeblöcke haben eine Schaltfläche zum Kopieren. `svg`- und `html`-Blöcke können gerendert angezeigt werden.
- **Bilder.** Fügen Sie Bilder mit Ctrl+V ein oder ziehen Sie sie in das Fenster. Möglich sind bis zu sechs PNG-, JPEG-, GIF- oder WebP-Dateien. Große Bilder werden auf 2048 px verkleinert. Die Datei wird im Sitzungsordner gespeichert, der Agent sieht sie mit `view_image` an und im Chat erscheint eine Miniaturansicht. Ist „Bilderkennung“ aus, wird sie automatisch aktiviert.
- **Dateien per Drag-and-drop.** Ziehen Sie Dateien aus beliebigen Ordnern ins Fenster oder fügen Sie sie mit Ctrl+V ein. Sie können bis zu acht Dateien mit je 20 MB hinzufügen, auch in Chats mit temporärem Arbeitsordner. Die Seite liest die Datei und die App kopiert sie in den Chatordner (`runtime/<id>/core/attachments`), ohne das Original zu verschieben. Textdateien mit bis zu 200.000 Zeichen gehen vollständig in die Nachricht. Bei größeren oder binären Dateien enthält die Nachricht den Pfad zur Kopie, die der Agent mit seinen Werkzeugen öffnet. Die Schaltfläche „+“ hängt weiterhin Projektdateien an.
- **Neuer Chat ab hier.** Wählen Sie die Verzweigungsschaltfläche einer Nachricht oder den entsprechenden Eintrag im Kontextmenü. Bei einer Antwort enthält der neue Chat den gesamten Verlauf bis einschließlich dieser Antwort. Bei einer eigenen Nachricht enthält er den vorhergehenden Verlauf und legt die Nachricht zum Bearbeiten und Senden ins Eingabefeld. Eine Verzweigung von der letzten Antwort übernimmt den Speicher der Engine. An einer früheren Stelle wird er aus dem sichtbaren Verlauf aufgebaut. Vollständige Werkzeugergebnisse werden kopiert. Der ursprüngliche Chat bleibt bestehen, der neue heißt „… · Abzweig“.
- **Nachrichtenzeiten.** Ihre Nachricht zeigt die Sendezeit. Eine Antwort zeigt Startzeit und Dauer („14:32 · 2 Min. 13 s“), frühere Nachrichten zusätzlich das Datum. Zeiten stehen in Markdown-/HTML-Exporten und in der Suche. Ausblenden können Sie sie in **Einstellungen → Darstellung**. Nachrichten aus älteren Versionen haben keine Zeiten.
- **Neue Antwort in einem anderen Chat.** Endet ein Durchlauf in einem gerade geschlossenen Chat, erscheint ein Punkt neben ihm in der Liste. Wenn Sie den Chat öffnen, verschwindet er. Abschalten können Sie dies in **Einstellungen → Darstellung**.
- **Token neben der Antwort.** Neben der Antwortzeit zeigt die App, wie viele Token die letzte Modellanfrage gelesen und wie viele der Durchlauf geschrieben hat, etwa „45,2K → 830 Token“, vom Server gezählt. „≈“ kennzeichnet eine Schätzung, wenn der Server keine Zahlen geliefert hat. Die Zahlen stehen auch im Export und lassen sich dort ebenfalls in den Einstellungen ausschalten.
- **Cache neben der Antwort** (**Einstellungen → Darstellung → Servercache**, an). Neben den Token zeigt „Cache 41K · neu gelesen 3,4K“, wie viel der Server bei der ersten Anfrage aus seinem Cache genommen und im gesamten Durchlauf neu gelesen hat. Der Tooltip zeigt die Werte je Anfrage. Verwirft der Server mehr als den festgelegten Teil dessen, was er nach der letzten Anfrage im Cache hatte (standardmäßig 8.000 Token), wird das Symbol hervorgehoben und nennt einen wahrscheinlichen Grund. Dazu zählen ein Wechsel von Modell, Werkzeugen, Systemprompt oder Slot, eine Komprimierung oder Bearbeitung des Verlaufs, ein anderer Chat oder Unteragent, der den Cache belegt hat, oder ein Neustart. Neue Inhalte wie Ihre Nachricht und Werkzeugergebnisse gelten nicht als Verlust. Die Zahlen kommen vom Server (`timings.cache_n`/`prompt_n` bei llama.cpp, `prompt_tokens_details.cached_tokens` bei OpenAI-kompatiblen Servern). Ohne diese Zahlen erscheint kein Symbol.
- **Unnötiges erneutes Einlesen vermeiden** (**Einstellungen → Agent → Servercache**). Ein Server mit Cache (llama.cpp mit einem Slot) liest den Chat nicht erneut, solange der Anfang der Anfrage gleich bleibt. Vier Schalter halten ihn stabil und können jeweils das frühere Verhalten wiederherstellen:
  - **Mit gleichem Prompt und Werkzeugen planen** (an). Die Planungsanfrage entspricht der Arbeitsanfrage mit demselben Systemprompt, denselben Werkzeugen und demselben Verlauf. Die Anweisung zum Planen wird nach Ihrer Nachricht angehängt. Früher las der Server wegen des eigenen Planungsprompts und der anderen Werkzeuge jeden Durchlauf zweimal. Jetzt muss er nur das Ende lesen. Die Engine-Regeln verbieten Schreiben beim Planen noch vor Hooks und Genehmigungskarten. Dateien sind lesbar, wenn „Beim Planen lesen“ an ist. Andere Aktionen bleiben gesperrt.
  - **Feste Werkzeugliste** (an, wirksam bei ausgeschalteten „Vollständige Werkzeugschemas“). Der Agent ruft per `tool_search` gefundene Werkzeuge über `use_tool(name, arguments)` auf. Die Werkzeugliste der Anfrage und die Namen der nachladbaren Werkzeuge im Systemprompt bleiben fest. Im Chat erscheint der eigentliche Werkzeugaufruf. Berechtigungen und Hooks verwenden den Namen des Werkzeugs.
  - **Berechtigungsmodus im Systemprompt** (aus). Wenn sich der Modus „Planung“ oder die Liste der genehmigungspflichtigen Werkzeuge ändert, erhält der Agent sie mit Ihrer Nachricht (`<permission_state>`). Auch eine Meldung über ausgeschaltete Planung für den aktuellen Durchlauf kommt damit. Früher stand das im Systemprompt, wodurch jeder Moduswechsel oder Klick auf „Planung“ ein erneutes Einlesen auslöste.
  - **Notiztitel im Systemprompt** (aus). Siehe „Notizbuch“.
- **Chat-Cache auf dem Serverlaufwerk** (**Einstellungen → Verbindung**, aus). Nur für llama.cpp mit `--slot-save-path FOLDER`. Bevor ein Unteragent oder ein anderer Chat den Slot belegt, speichert der Server den Chat-Cache in einer Datei (`POST /slots/<id>?action=save`, eine `agentsim-<chat>.bin` je Chat). Vor der nächsten Anfrage dieses Chats wird er geladen (`action=restore`), sodass der Server das Gespräch nicht erneut liest. Caches von Unteragenten werden nicht gespeichert. Der Mindestwert beträgt 8.000 Token und kann geändert werden. Kürzere Chats kann der Server schneller neu lesen. Die Slot-Zuordnung für alle Chats steht in `slot-cache.json` im Datenordner. Das geschieht in der gemeinsamen Warteschlange der Modellanfragen. Der Slot ist bekannt, wenn „llama.cpp-Slots“ an ist oder der Server nur einen Slot hat. Unterstützt ihn ein Server nicht, meldet die App dies und fragt nicht weiter nach. Die Dateien bleiben auf dem Server und belegen bei langen Chats Hunderte MB bis einige GB. Beim Löschen eines Chats bleibt seine Datei auf dem Server. In der Zeitleiste hat das Laden einen eigenen Balken „Chat-Cache vom Serverlaufwerk“. Der Tooltip des Cache-Symbols zeigt die geladenen Token.
- **Erneut antworten.** Die Schaltfläche bei der letzten Antwort erzeugt sie aus derselben Anfrage erneut. Die vorige Antwort bleibt als Variante erhalten (**Einstellungen → Darstellung**, „Frühere Antworten behalten“, an). Blättern Sie mit ‹ 2/3 ›. Der Chat wird mit der angezeigten Variante fortgesetzt. Der Speicher der Engine wird dafür neu aufgebaut. Dateiänderungen früherer Varianten bleiben erhalten.
- **Visualisierungen in Antworten** (**Einstellungen → Agent**, an). Der Agent kann einen Entwurf, ein Schaubild oder ein kleines Diagramm direkt in seiner Antwort zeichnen oder Optionen nebeneinander zeigen, jeweils in den Farben Ihres Designs. Schaltflächen in der Visualisierung fügen eine Antwort nach dem bereits eingegebenen Text ins Nachrichtenfeld ein. Sie senden die Antwort selbst ab. Die Visualisierung läuft in einer Sandbox und hat weder Zugriff auf die App noch auf das Internet. Über die Schaltfläche mit dem Augensymbol wechseln Sie zur Codeansicht. Pro Anfrage kommen dafür etwa 130 Token hinzu. Die Zeichenregeln werden nur mitgeschickt, wenn der Agent zeichnet.
- **Medien in Antworten** (**Einstellungen → Darstellung**, aktiviert). Nennt der Agent in seiner Antwort ein Bild, ein GIF, ein Video oder eine Audiodatei (`![was zu sehen ist](Pfad)`), zeigt der Chat die Datei an dieser Stelle. Ein Pfad ist absolut oder relativ zum Projekt. Zeigen Sie auf ein Bild, erscheint eine Lupe; ein Klick öffnet es in der Fenstermitte, und ein Klick dort, auf das Bild oder daneben, oder Esc schließt es. Eine Schaltfläche über einem Bild, das größer als das Fenster ist, zeigt es in voller Größe. Ist „GIFs im Chat abspielen“ aus, bleibt ein GIF auf dem ersten Bild stehen, bis Sie es öffnen. Eine Datei aus dem Web lädt die Seite überhaupt nicht: Die App holt sie, standardmäßig erst nach Ihrem Klick, weil eine vom Modell geschriebene Adresse Daten enthalten kann, die ihm durch eine Täuschung entlockt wurden. „Medien aus dem Web“ stellt das auf „immer“ oder „nie“. Was eine Datei ist, wird an ihrem Inhalt erkannt, nicht am Namen; gezeigt werden also nur echte Medien.
- **Aufgabenliste des Agenten.** Die einklappbare Liste über dem Eingabefeld zeigt die letzten Angaben aus `todo_write` mit einem Fortschrittsring, der aktuellen Aufgabe und Häkchen. Sie bleibt sichtbar, solange Aufgaben offen sind. Abschalten können Sie sie in denselben Einstellungen.
- **Übersicht langer Chats.** Der Streifen rechts erscheint ab sechs Nachrichten. Er zeigt Ihre Anfragen, Fehler, Lesezeichen und Ziele sowie den sichtbaren Bereich in einem Rahmen. Klicken Sie, um zur Nachricht zu springen. Abschalten können Sie ihn dort ebenfalls.
- **Zwei Chats nebeneinander** (dieselben Einstellungen, 520 px breit). Rechtsklicken Sie in der Liste auf einen Chat und wählen Sie „Daneben öffnen“. Er erscheint rechts mit eigenem Eingabefeld und Stoppfunktion. „Zum Hauptchat machen“ tauscht die Chats. Über das Kontextmenü eines Unteragenten-Tabs öffnen Sie ihn neben dem Chat.
- **„Dazu fragen“.** Markieren Sie einen Teil einer Nachricht, damit darüber eine Schaltfläche erscheint. Sie fügt die Auswahl als Zitat ins Eingabefeld ein (`> …`). Abschalten in **Einstellungen → Darstellung → Im Chat**.
- **Dateipfade sind Links.** Ein Pfad in `Code` (`src/app.py`, `src/app.py:42`, `.env`) oder ein relativer Link in einer Antwort öffnet die Datei an der richtigen Zeile im Seitenbereich. Wenn der Chat die Datei geändert hat, öffnet sich ihr Diff im Tab „Änderungen“. `console.log` und `process.env` werden keine Links. Abschalten können Sie dies dort ebenfalls.
- **Kürzel im Chat.** Mit `Alt+↑` / `Alt+↓` wechseln Sie zur vorherigen oder nächsten Nachricht, mit `Ctrl+Tab` / `Ctrl+Shift+Tab` zwischen den Tabs über dem Chat. Ändern Sie sie in **Einstellungen → Tastenkürzel** oder schalten Sie sie in **Darstellung → Im Chat** aus.
- **Reihenfolge der Tabs über dem Chat.** Ziehen Sie einen Tab in seiner Gruppe an eine andere Stelle. Gruppen sind die Randtabs, die angehefteten Tabs und die übrigen. Die App merkt sich die Reihenfolge. Abschalten können Sie dies in denselben Einstellungen.
- **Spracheingabe** (**Einstellungen → Spracheingabe**, aus). Klicken Sie auf das Mikrofon am Eingabefeld und sprechen Sie. Über der Schaltfläche läuft die Aufnahmezeit. Klicken Sie erneut, um den erkannten Text einzusetzen, oder drücken Sie `Esc` zum Abbrechen. Die Aufnahme (WAV, 16 kHz, mono) geht nur an den eingestellten Spracherkennungsserver: whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, Adresse `http://127.0.0.1:8178/inference`) oder einen OpenAI-kompatiblen Server (`…/v1/audio/transcriptions`, etwa faster-whisper-server, speaches oder LocalAI). Die Erkennung des Browsers bleibt aus, weil Edge Audio in die Microsoft-Cloud sendet. Erkannter Text kann sofort gesendet werden.
- **Lesezeichen.** Markieren Sie eine Nachricht mit dem Lesezeichen-Symbol oder über ihr Kontextmenü. Links erscheint ein Streifen. Die Schaltfläche im Chat-Kopf zeigt seine Lesezeichen. „Lesezeichen“ unten in der Seitenleiste zeigt die Lesezeichen aller Chats. Ein Klick öffnet den Chat an der Nachricht.
- **Befehlspalette** (`Ctrl+Shift+P`). Suchen Sie jede Aktion (neuer Chat, Suche, Planung, Berechtigungsmodus, Modellwechsel, Export, Archiv, Kontextkomprimierung, Papierkorb, Notizbuch usw.) und jede Einstellung. Wählen Sie per Pfeiltaste und führen Sie mit Enter aus. Die Einstellung öffnet ihren Tab und wird hervorgehoben.
- **Tastenkürzel** (`F1`). Alle Kürzel stehen auf einer Seite. Ändern Sie Kürzel für Palette und Übersicht in **Einstellungen → Tastenkürzel**. F1–F12 lassen sich ohne Ctrl nutzen.
- **Pfeil nach oben.** Bei leerem Eingabefeld ruft er frühere Nachrichten dieses Chats von neu nach alt auf. ↓ geht wie im Terminal zurück. Eingegebener Text wird nicht ersetzt. Abschalten in **Einstellungen → Allgemein**.
- **Nachdenken stoppen.** Während das Modell nachdenkt, erscheint diese Schaltfläche unter dem Eingabefeld. Unteragenten haben eine eigene Schaltfläche in ihrem Tab. Beide wirken nur auf den jeweiligen Agenten. Der Antwortstream wird unterbrochen, der Durchlauf geht weiter und die bisherigen Gedanken bleiben im Chat. Das weitere Verhalten wählen Sie in **Einstellungen → Agent → Nachdenken beenden**:
  - **Automatisch** (Standard). Verwendet „Nachdenken abschließen“, wenn das Nachdenken im Antworttext in `<think>` steht (llama.cpp), sonst „Nachricht an das Modell“.
  - **Nachdenken abschließen.** Das Modell erhält dieselbe Antwort mit geschlossenem Gedankenblock und einem letzten Satz in seiner Stimme („Der Benutzer hat mein Nachdenken gestoppt…“). Das Modell setzt die Antwort fort oder ruft ein Werkzeug auf. Der Server hat den Inhalt im Cache und muss nichts neu lesen. Voraussetzung ist, dass der Server die letzte Modellnachricht fortsetzen kann. llama.cpp kann das, sofern es ohne `--no-prefill-assistant` gestartet wurde.
  - **Nachricht an das Modell.** Am Gesprächsende wird eine Nachricht mit den bisherigen Gedanken und der Bitte angehängt, sofort zu handeln. Der Text ist in den Einstellungen änderbar. `{reasoning}` ist der Platzhalter für die Gedanken. Das bisherige Gespräch bleibt im Servercache.
  - **Nachdenken ausschalten.** Wie früher fügt die App eine Nachricht hinzu und schaltet das Nachdenken aus. Bei Servern, deren Denkstufe am Prompt-Anfang steht (Strata, gpt-oss), wurde dadurch der ganze Kontext neu gelesen. Die ersten drei Optionen ändern die Anfrageeinstellungen nicht.
- **Untersitzungen.** Der Agent kann mit `start_session` eine separate Sitzung beginnen, wie bei einer Bitte an einen Kollegen. Er verfasst eine ausführliche Aufgabe. Standard ist der Ordner des Chats oder einer der Arbeitsbereichsordner. Der Start erfordert eine Genehmigung wie andere Aktionen. In der Liste trägt die neue Sitzung das Symbol ↳. Vom Aufruf aus öffnet sie „Sitzung öffnen“. `session_status` zeigt dem Agenten den Status und die neueste Antwort.
- **Unteragenten im Hintergrund** (**Einstellungen → Unteragenten**, „Unteragenten im Hintergrund erlauben“, an). Bei ausgeschaltetem Schalter haben `delegate_task` und `continue_subagent` keinen Parameter `background`. Der Hauptagent wartet immer auf das Ergebnis, auch wenn die Agentendefinition den Hintergrund vorsieht. Bei einem lokalen Modell mit einem Slot laufen beide Streams ohnehin nacheinander. Anfragen an andere Modelle (`call_model`) gehen weiter an deren Server.
- **Chatkonsole** (**Einstellungen → Konsole**, an). Die Schaltfläche oben (oder ``Ctrl+` ``) öffnet den Tab „Konsole“. Die aktive Shell des Chats (PowerShell unter Windows, sonst pwsh oder bash) behält zwischen Befehlen Ordner, Variablen und aktivierte Umgebung. `Enter` führt aus, `Shift+Enter` fügt eine Zeile ein, `↑`/`↓` rufen frühere Befehle ab, `Ctrl+C` stoppt (die Shell startet im selben Ordner neu), `Ctrl+L` leert die Konsole. Während ein Befehl läuft, geht die Zeile an dessen Eingabe, etwa wenn das Programm etwas fragt. Der Agent:
  - sieht mit Ihrer nächsten Nachricht die seit der letzten Nachricht ausgeführten Befehle und ihre Ausgabe (`<terminal_activity>`, bis 6000 Zeichen, neueste Befehle zuerst). Das lässt sich ausschalten.
  - führt über `terminal_run` selbst Befehle aus. Jeder braucht wie bei `run_command` eine Genehmigung. Seine Befehle tragen „Agent“, und der Tab erscheint ohne Fokuswechsel. Nach höchstens 600 Sekunden startet die Konsole neu.
  - liest die ganze Konsole mit `terminal_read`.
  Die Konsole ist vor der ersten Nachricht eines neuen Chats verfügbar und öffnet sich im ausgewählten Ordner. Die erste Nachricht ordnet sie dem neuen Chat zu und sendet dem Agenten mit, was Sie darin ausgeführt haben. Agentenwerkzeuge für die Konsole lassen sich separat über „Agent darf in der Konsole arbeiten“ abschalten. Der Stopp eines Durchlaufs stoppt auch den Konsolenbefehl des Agenten. Beim Löschen des Chats schließt sich seine Konsole.
- **Rechtsklick.** In Eingabefeldern können Sie ausschneiden, kopieren, einfügen und alles auswählen. Für markierten Text ist Kopieren verfügbar.
- **Unteragenten.** Jeder hat einen Tab neben **Code**. Schließen Sie ihn mit × und holen Sie ihn über die Zeile oberhalb des Chats zurück. Bei einem Werkzeugaufruf steht im Tab-Kopf „Aktuelles Werkzeug stoppen: Name“. Nur dieser Aufruf wird gestoppt. Einen eingegebenen Grund erhält der Unteragent als Ergebnis und arbeitet ohne den Aufruf weiter. „Abbrechen“ stoppt den ganzen Unteragenten. „Jetzt antworten“ verlangt die Antwort des Subagenten sofort: Das laufende Tool wird gestoppt, weitere Tool-Aufrufe werden abgelehnt, und er schreibt seinen Bericht aus dem, was er hat. Seine Aufgabe wird nicht abgebrochen.
- **Sitzungen.** Das Kontextmenü bietet Name und Beschreibung, Anheften, Archiv, Export, Verschieben in einen Arbeitsbereich, Löschen und „Verwenden“.
- **Mehrere Chats auf einmal.** Ctrl-Klick wählt einen Chat, Shift-Klick den Bereich bis zum zuletzt ausgewählten Chat. Ist bereits etwas ausgewählt, wählt auch ein einfacher Klick weitere Chats. Über der Liste erscheint eine Leiste zum Archivieren oder Wiederherstellen aus dem Archiv, Anheften, Verschieben in einen Arbeitsbereich oder in den Papierkorb (mit Bestätigung), Auswählen aller sichtbaren Chats und Aufheben der Auswahl. Esc hebt die Auswahl ebenfalls auf. Eine Meldung erklärt, wenn ein laufender Chat deshalb im Papierkorb nicht abgelegt werden kann.
- **Papierkorb.** Eine gelöschte Sitzung kommt mit Engine-Ordner und Entwurf in den Papierkorb. Öffnen Sie ihn mit der Schaltfläche über der Sitzungsliste und stellen Sie die Sitzung mit einem Klick wieder her. Nach 30 Tagen (**Einstellungen → Allgemein**) wird sie endgültig gelöscht. Die Chatdatenbank wird täglich nach `backups` im Datenordner kopiert. Sieben Kopien bleiben erhalten. Das Papierkorbfenster zeigt für jede Kopie, welche Chats weder in der Liste noch im Papierkorb stehen, und kann sie wiederherstellen. Der Engine-Speicher wird aus ihren Nachrichten aufgebaut.
- **Export.** Wählen Sie Markdown zum Lesen oder Teilen, eine eigenständige HTML-Seite, die sich offline in jedem Browser öffnet (Markdown wird durch integriertes marked und DOMPurify angezeigt), oder JSON für den erneuten Import. Im Dokument sind Benutzer, Agent, während der Arbeit gesendete und automatische Nachrichten gekennzeichnet. Werkzeugaufrufe enthalten Argumente und Ergebnisse (lange Ergebnisse werden auf 20.000 Zeichen gekürzt). Unteragenten haben einen eigenen Abschnitt.
- **Alle Chats durchsuchen.** `Ctrl+K` sucht in Namen und Inhalten, darunter Ihre Nachrichten, Agentenantworten, Werkzeugaufrufe mit Argumenten und Ergebnissen sowie Gespräche von Unteragenten. Alle Suchwörter müssen an derselben Stelle vorkommen. Die Groß- und Kleinschreibung spielt keine Rolle. Ein Klick öffnet die Sitzung und hebt die gefundene Nachricht hervor.
- **Suchfilter.** Unter dem Suchfeld (`Ctrl+K`) zeigt „Lesezeichen“ nur markierte Nachrichten, „Werkzeugfehler“ nur Aufrufe mit Fehlern. Auch Zeitraum (heute, 7 Tage, 30 Tage) und Projektordner sind wählbar. Filter funktionieren ohne Suchtext, etwa für alle Werkzeugfehler der letzten Woche.
- **Durchlauflimit** (**Einstellungen → Agent**, aus). Nach einer festgelegten Zeit (30 Minuten) oder Anzahl von Werkzeugaufrufen des Hauptagenten (100) erscheint vor dem nächsten Aufruf eine Frage. Wählen Sie „Fortsetzen“, „Durchlauf stoppen“ oder „Jetzt ohne Werkzeuge antworten“. Die Optionen stehen auf der Karte und als Telegram-Schaltflächen. Eine Benachrichtigung wird ebenfalls gesendet. „Fortsetzen“ gewährt dasselbe Limit noch einmal. Ein eigener Text setzt ebenfalls fort und wird an den Agenten weitergegeben. In denselben Einstellungen legen Sie Wartezeit und Verhalten ohne Antwort fest.
- **Schleifenerkennung** (dort, an). Beim dritten aufeinanderfolgenden Aufruf desselben Werkzeugs mit denselben Argumenten erhält der Agent einen Hinweis, anders vorzugehen. Beim fünften pausiert der Durchlauf und fragt Sie. Antworten Sie fünf Minuten lang nicht, erfährt der Agent, dass er wahrscheinlich in einer Schleife steckt. Er beendet Werkzeugaufrufe und erklärt seine Versuche und das Hindernis. Bei einem Unteragenten wird der wiederholte Aufruf direkt blockiert. Anzahl und Wartezeit sind änderbar.
- **Ziel: `/goal condition`**. Der Agent beginnt sofort mit der Arbeit an der Bedingung und macht Durchlauf für Durchlauf weiter. Nach jedem Durchlauf prüft die App, ob das Ziel erreicht ist. Falls etwas fehlt, bekommt der Agent die Information und arbeitet selbstständig weiter. Die Nachricht ist mit „Auf das Ziel hinarbeiten“ markiert. Ein erreichtes oder unerreichbares Ziel wird aufgehoben. Der Chat zeigt den Grund und Sie erhalten eine Benachrichtigung.
  - `/goal` zeigt Bedingung, Zeit, Durchläufe, Prüfungen und das letzte Ergebnis. `/goal clear` (auch `stop`, `off`, `reset`, `none` oder `cancel`) hebt das Ziel auf. Ein neues `/goal` ersetzt das alte. Jeder Chat hat ein Ziel, das einen Neustart überdauert.
  - Der Zielbereich über dem Eingabefeld zeigt Bedingung, Status und letzte Prüfung. Klicken Sie für Einzelheiten, wählen Sie × zum Aufheben oder „Fortsetzen“ zum Aufheben der Pause.
  - Das Ziel pausiert bis zu Ihrer nächsten Nachricht, wenn ein Durchlauf stoppt oder mit Fehler abbricht, der Agent mehrere Durchläufe hintereinander (3) keine Werkzeuge aufruft, das Durchlauflimit erreicht ist (30, 0 für unbegrenzt) oder die Prüfung dreimal keine Antwort erhält. Solange Hintergrundbefehle oder Unteragenten laufen, wartet die Prüfung auf einen Durchlauf, nach dem nichts mehr läuft.
  - **Wer prüft** (**Einstellungen → Agent → Ziel**). Standardmäßig prüft das Chatmodell. Seine letzte Anfrage geht mit denselben Einstellungen und Werkzeugen erneut raus, ergänzt um die Antwort und die Frage, ob das Ziel erreicht wurde. Die JSON-Antwort nennt erreicht, nicht erreicht oder unerreichbar und den Grund. Ein Server mit dem Gespräch im Cache liest nur die Frage, die nicht im Chatspeicher landet. Alternativ erhält ein Modell aus „Andere Modelle“ den Gesprächsverlauf als Text und prüft mit frischem Blick.
  - Die Prüfung sieht nur den Chat und führt keine Befehle aus. Geben Sie daher eine Bedingung an, die sich aus der Ausgabe prüfen lässt, etwa „`npm test` läuft durch, andere Tests blieben unverändert“.
- **Aufgaben nach Zeitplan** (**Einstellungen → Zeitplan**). Ein Prompt läuft automatisch einmal zu Datum und Uhrzeit, täglich, an ausgewählten Wochentagen oder alle N Minuten (ab 5). Jeder Lauf kann einen neuen Chat im ausgewählten oder temporären Ordner öffnen oder den ausgewählten Chat nutzen. Solange dieser beschäftigt ist, wartet die Aufgabe. Die Nachricht trägt „Geplant: Name“, und der sichtbare Chat wechselt nicht. Jede Aufgabe hat einen Schalter, „Jetzt ausführen“ und den Zeitpunkt des letzten und nächsten Laufs. Der Zeitplan läuft bei geöffneter App. Verpasste Läufe werden nicht nachgeholt. Einen Hauptschalter gibt es dort ebenfalls.
- **Bereitschaft eines Hintergrundbefehls.** `run_command` akzeptiert `wait_for`, einen regulären Ausdruck für die Ausgabe des bereiten Servers (ohne Beachtung der Großschreibung, etwa `Listening on|ready in`), und `wait_timeout` (standardmäßig 60 Sekunden, höchstens 600). Der Befehl startet im Hintergrund und der Aufruf wartet auf eine passende Zeile. Er liefert `ready: true` mit der gefundenen Zeile und dem Ende der Ausgabe oder `ready: false` mit Grund, wenn der Befehl vorzeitig endete oder die Zeit ablief. Scheitert der Befehl direkt nach einem Treffer, etwa weil die Shell den Befehl im Fehlertext wiederholt, lautet das Ergebnis ebenfalls `ready: false`. Der Agent muss weder Wartezeit schätzen noch Ausgabe abfragen.
- **Hintergrundbefehle.** Solange die Sitzung Hintergrundbefehle des Agenten hat, erscheint unter dem Eingabefeld „im Hintergrund: N“. Die Liste zeigt Status, Zeit, Exitcode, Ausgabe und „Stoppen“. Der Agent erfährt vom Stopp sofort oder mit der nächsten Nachricht. Beim Beenden mit aktiven Hintergrundbefehlen fragt die App nach Bestätigung, da diese mit der Engine beendet werden. Wenn der Agent den Zweck eines Befehls in wenigen Worten beschreibt („Entwicklungsserver für die Website“), steht die Beschreibung als Überschrift des Befehls im Chat, in der Liste „Hintergrundbefehle“ und auf der Freigabekarte, wobei der Befehl selbst immer sichtbar bleibt.
- **Unbeantwortete Frage.** Wenn Sie eine Agentenfrage (`ask_user`) nicht innerhalb der gewählten Zeit beantworten (**Einstellungen → Agent**, standardmäßig zehn Minuten, mindestens eine Minute oder „Auf Antwort warten“), verschwindet die Frage und der Agent arbeitet selbstständig weiter. Am Ende nennt er seine Annahmen. Auf der Fragekarte läuft ein Countdown. Genehmigungen sind davon ausgenommen.
- **Telegram-Benachrichtigungen** (**Einstellungen → Benachrichtigungen**, standardmäßig aus). Sie brauchen Ihr Bot-Token von @BotFather und Ihre Chat-ID. Der Agent erhält `send_notification` (Text, Telegram-Markdown oder HTML, bei fehlerhaftem Markup Klartext) und die Anweisung, vor Genehmigungsanfragen, vor Fragen und nach langen Aufgaben zu schreiben. Der Hinweis nennt die aktuell genehmigungspflichtigen Werkzeuge. Hat der Agent nicht selbst vorgewarnt, meldet die App die Frage oder Genehmigungsanfrage. Die App versendet die Nachricht und verschlüsselt das Token wie einen API-Schlüssel. Es gelangt nicht zum Agenten, zur Seite oder in Chats. „Test senden“ prüft die Einrichtung.
- **Fragen mit Antworten zur Auswahl.** `ask_user` akzeptiert `options`, zwei bis sechs kurze Antworten. Sie erscheinen als Schaltflächen auf der Fragekarte und sind mit 1–9 wählbar, wenn der Cursor nicht im Eingabefeld steht. Eigene Antworten bleiben möglich. In Telegram erscheinen die Schaltflächen unter der Nachricht. Der Agent soll Optionen anbieten, wenn eine Antwort aus mehreren Möglichkeiten gewählt werden kann.
- **Antworten über Telegram** (dort, „Agentenfragen über Telegram beantworten“, an). Eine Agentenfrage (`ask_user`) kommt mit Antwortfeld oder Auswahlknöpfen. Ihre Antwort geht an den Agenten. Im Chat steht „Über Telegram beantwortet“, auf dem Handy „✅ Antwort an den Agenten gesendet“. Ist nur eine Frage offen, genügt eine normale Nachricht. `/skip` oder `-` überspringen sie, `/status` zeigt offene Fragen, `/help` (auch `/start`) die Hilfe. Befehle zählen nicht als Antworten. Nur Nachrichten aus dem angegebenen Chat werden berücksichtigt und nur bei offener Frage. Alte Nachrichten und Antworten auf geschlossene Fragen erreichen den Agenten nicht. Sie brauchen die numerische ID Ihres privaten Bot-Chats. Der Bot wird nur abgefragt, solange eine Frage offen ist.
- **Genehmigungen über Telegram** (dort, „Aktionen über Telegram genehmigen“, an). Eine Anfrage nennt Befehl, Pfad oder Werkzeug und enthält „✅ Erlauben“ und „❌ Verweigern“. Eine Schaltfläche gilt nur für ihre offene Karte und funktioniert nur, wenn Sie sie im privaten Bot-Chat drücken. Antworten in der App entfernen die Schaltflächen am Handy. Alte Schaltflächen melden, dass die Frage schon geschlossen ist. Text erteilt keine Genehmigung. Ist das App-Fenster im Vordergrund, geht die Nachricht erst nach 30 Sekunden raus und nur, wenn Sie noch nicht geantwortet haben.
- **Windows-Benachrichtigungen** (**Einstellungen → Benachrichtigungen**, an). Bei minimiertem Fenster oder im Hintergrund zeigt „Fertig: Chat“ den Antwortanfang und die Dauer. „Ihr Agent hat eine Frage“ und „Genehmigung erforderlich“ bleiben bis zum Schließen stehen. Ein Klick öffnet den Chat. Es gibt Schalter pro Art, „Mit Ton“ (aus) und „Test anzeigen“. Sie kommen von der App selbst, mit ihrem Namen und Logo, nicht vom Browser, der das Fenster zeichnet.
- **Nachricht während der Arbeit des Agenten.** Standardmäßig wartet sie auf das Ende des aktuellen Schritts, ohne das Nachdenken zu unterbrechen. Sie erreicht den Agenten nach dem nächsten Werkzeugaufruf oder sofort beim Planen. Schreibt der Agent schon die Endantwort, startet Ihre Nachricht den nächsten Durchlauf und bleibt erhalten. Das frühere sofortige Unterbrechen schalten Sie in **Einstellungen → Agent** ein.
- **Nachricht zurücknehmen.** Solange eine während der Arbeit gesendete Nachricht auf das Ende des Schritts wartet, erscheinen der Hinweis „wartet auf das Ende des Agentenschritts“ und „Nachricht zurücknehmen“. Die Schaltfläche entfernt die Nachricht aus dem Chat und holt sie ins Eingabefeld zurück. Der Agent erhält sie nicht. Hat er sie schon genommen, bleibt sie bestehen und die App meldet, dass es zu spät ist. Beide Schaltflächen, „Zurückholen“ und „Jetzt senden“, stehen auf der Nachricht selbst, und eine zurückgeholte Nachricht bringt ihre Bilder und Dateien mit.
- **Entwürfe in der Chatliste.** Ist Text in einem Chat noch nicht gesendet, erscheint ein Stift neben ihm. Beim geöffneten Chat wird er ausgeblendet. Abschalten können Sie dies in **Einstellungen → Darstellung**.
- **Dateien eines Durchlaufs und Rückgängig.** Hat der Durchlauf einer Antwort mit Schreib- oder Bearbeitungswerkzeugen Dateien geändert, auch durch Unteragenten, gibt es „Dateien dieses Durchlaufs“. Die Änderungskarte verlinkt die Dateien des letzten Durchlaufs. Das Fenster listet die Dateien mit dem Diff zum vorherigen Zustand. Drücken Sie „Diesen Durchlauf rückgängig machen“ zweimal, um die Kopien vor dem Schreiben wiederherzustellen und neu erstellte Dateien zu entfernen. Spätere Durchläufe mit Änderungen werden ebenfalls rückgängig gemacht. Das Fenster zeigt ihre Anzahl. Zuerst wird der gesamte Plan geprüft. Hat nach dem Agenten noch ein Befehl, Editor oder Benutzer die Datei bearbeitet, beginnt die Wiederherstellung nicht und nichts wird überschrieben. Änderungen durch Konsolenbefehle werden mit diesem Mechanismus nicht kopiert oder rückgängig gemacht. Der Agent erfährt von der Wiederherstellung.
- **Änderungen von Befehlen rückgängig machen** (**Einstellungen → Agent → Dateiänderungen**, „Dateien vor Konsolenbefehlen sichern“, an). Vor `run_command` speichert die App den Zustand der Projektdateien in einem versteckten Git-Repository des Chats in dessen Engine-Ordner (`runtime/<id>/core/shadow.git`). Das `.git` des Projekts bleibt unberührt. Das Projekt braucht kein eigenes Git-Repository. Nach dem Befehl speichert die App den früheren Inhalt der geänderten Dateien. „Diesen Durchlauf rückgängig machen“ macht daher auch Änderungen durch Befehle wie Formatierer, Generatoren oder `git checkout` rückgängig, entfernt neu erstellte Dateien und stellt gelöschte wieder her. Git muss installiert sein. Hintergrundbefehle werden nicht erfasst. Ordner mit mehr als 20.000 Dateien werden nicht gesichert, wobei `node_modules`, `.venv`, `build` und ähnliche Ordner nicht mitgezählt werden.
- **Änderungen abschnittsweise prüfen** (dort, aus). Vor `write_file`, `edit_file` oder `multi_edit` in einer Projektdatei zeigt eine Karte das Diff in Abschnitten. Markieren Sie Abschnitte einzeln oder entfernen Sie die Auswahl und hinterlassen Sie einen Kommentar für den Agenten. Nur akzeptierte Abschnitte werden geschrieben. Der Agent erfährt, welche Sie abgelehnt haben. „Alles akzeptieren“ übernimmt die ganze Änderung, „Alles ablehnen“ verweigert sie. Gilt nur für den Hauptagenten. Standardmäßig erscheint die Karte auch im Vollzugriff.
- **Verbindung zum Modellserver verloren** (**Einstellungen → Verbindung**, an). Bricht ein Durchlauf wegen Netzwerk oder Server ab (keine Verbindung, Verbindungsabbruch, Zeitüberschreitung oder 5xx-Fehler), wird er nach zehn Sekunden automatisch fortgesetzt, mit bis zu drei Versuchen. Anzahl und Pause sind einstellbar. Die unterbrochene Antwort zeigt jeden Versuch. Die Fertig-Benachrichtigung kommt in dieser Zeit nicht.
- **Ersatzmodell** (dort, standardmäßig „Keines“). Sind die Versuche aufgebraucht, setzt der Chat den Durchlauf mit einem Profil aus „Andere Modelle“ fort. Er nutzt Adresse, Modell, Anbieter und Schlüssel des Profils. Der Schlüssel gelangt weiterhin nicht an die Seite. Die App prüft den Hauptserver einmal pro Minute. Sobald er antwortet, läuft der nächste Durchlauf darauf und der Chat zeigt einen Hinweis.
- **Kontextaufschlüsselung** (Statistikbereich) ist die integrierte Erweiterung `context-breakdown` im Ordner `sim_gui/builtin_extensions`. Sie läuft in derselben Sandbox wie eigene Erweiterungen und sieht nur Kontext, Status und Statistik des Chats. Abschalten in **Einstellungen → Erweiterungen** („Integriert“). Ein Balken und Zeilen zeigen Nachrichten und die Anzahl der Werkzeugergebnisse darunter, Schemas integrierter und MCP-Werkzeuge, Systemprompt, Skill-Katalog, Speicherdateien (Projektanweisungen, Projektnotizen und Notizbuch), Reserve bis zur automatischen Komprimierung und freien Platz. Werkzeug- und Speicherdateilisten lassen sich aufklappen. Nachladbare Werkzeuge, die auf `tool_search` warten, stehen getrennt, weil sie nicht zum Kontext zählen. Nach jedem Durchlauf schätzt die Engine den Kontext und korrigiert den Wert anhand der Serverantworten. „Genau zählen“ verwendet den Tokenizer des Modellservers (`/tokenize` bei llama.cpp und Strata). „Jetzt komprimieren“ steht ebenfalls dort.
- **Erweiterungen** (**Einstellungen → Erweiterungen**). Die integrierten Erweiterungen „Kontextaufschlüsselung“ und „Zeitleiste des Durchlaufs“ sind anfangs eingeschaltet. Sie lassen sich per Kontrollkästchen deaktivieren und können nicht entfernt werden. Eigene Blöcke sind Ordner `extensions/<id>` im Datenordner mit `extension.json` und `block.js`. Das Manifest nennt mindestens einen Ort: `activity` für den Statistikbereich, `panel` für den Tab „Erweiterungen“ im Seitenbereich (anheftbar), `tab` für einen eigenen Tab neben **Code** oder `composer` für eine Zeile unter dem Eingabefeld. Ein Block kann das Öffnen seines Tabs anfordern (`AgentSim.openTab()`) und zeichnet nur in seinem eigenen beschrifteten Rahmen. Er läuft in einem isolierten Fenster (`extension.html`) ohne Netzwerk und ohne Zugriff auf App, Token oder Dateien. Er erhält nur die Daten aus dem Manifest (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). In den Einstellungen sehen Sie den Umfang, mit hervorgehobenem Zugriff auf den Chatverlauf. Aktivieren Sie eine neue Erweiterung mit ihrem Kontrollkästchen. Für Schaltflächen kann die App im geöffneten Chat den Kontext erneut zählen, ihn genau zählen oder ihn komprimieren. Nur die Aktionen aus dem Manifest (`actions`) sind erlaubt. Die Einstellungen zeigen sie unter „Kann: …“. Es gibt drei Beispiele (`context-bars`, `tool-usage`, `context-line`, eine Zeile unter dem Eingabefeld, die beim Klick einen eigenen Tab öffnet) und „Dokumentation für eine KI kopieren“. Das Format steht in [docs/EXTENSIONS.en.md](EXTENSIONS.en.md), damit eine andere KI einen Block schreiben kann.
- **Kontext zwischen Nachrichten beibehalten** (**Einstellungen → Agent**, aus). Im Modus `agent` bleibt nach einer Antwort normalerweise nur der Endtext im Verlauf. Werkzeugaufrufe und ihre Ergebnisse werden verworfen, wodurch der Kontext bei der nächsten Nachricht schrumpft. Bei aktivierter Einstellung wird der Durchlauf mit Aufrufen, Ergebnissen und Antwort gespeichert, ohne Nachdenken. Der Speicher überdauert einen Engine-Neustart. Der Agent kennt die Werkzeugergebnisse weiter, doch der Kontext wächst schneller. Bei langen Chats hilft Komprimierung.
- **Einstellungsfenster.** Ziehen Sie die rechte untere Ecke, um die Größe zu ändern. Eine Schaltfläche oder ein Doppelklick auf die Titelleiste maximiert. Die Größe wird gespeichert. Tabs sind nach App, Modell, Agent und Werkzeuge gruppiert.
- **Einstellungen durchsuchen.** Das Feld über den Tabs (`Ctrl+F` im Einstellungsfenster) sucht in Namen, Beschreibungen und Tabs. Wenn Sie einen Treffer wählen, öffnet und markiert die App die Einstellung. Abweichende Werte tragen „geändert“ und „zurücksetzen“. Der Tooltip zeigt den Standardwert aus der App oder der `config.ini` der Engine.
- **Tabs über dem Chat.** Browser- und Änderungs-Tabs bleiben beim Scrollen an ihrer gewählten Seite, links direkt nach **Code** oder rechts am Rand. Ändern Sie die Seite in **Einstellungen → Darstellung → Tabs über dem Chat** oder per Rechtsklick auf den Tab. Wählen Sie für einen Unteragenten- oder Erweiterungstab „Links anheften“ oder „Rechts anheften“. Er scrollt dann nicht mehr mit und verliert das Schließkreuz. „Lösen“ setzt ihn zurück. Unteragenten werden chatübergreifend nach Namen angeheftet. Die Liste und Schaltflächen zum Lösen stehen in denselben Einstellungen.
- **Änderungen im Tab.** Die gerahmte Schaltfläche im Bereich „Änderungen“ oder an einem offenen Datei-Diff öffnet einen Tab über dem Chat. Links stehen Sitzungs- oder Git-Dateien mit Zeilenzahlen, rechts das Diff der ausgewählten Datei in voller Breite. Die Liste folgt neuen Änderungen. Das offene Diff aktualisiert sich, wenn die Datei geändert wird. Ist „Änderungen in einem Tab öffnen“ (**Einstellungen → Darstellung**) eingeschaltet, öffnet auch „Änderungen ansehen“ diesen Tab. Er bleibt beim Chatwechsel offen und zeigt die Änderungen des neuen Chats.
- **Eigener KV-Cache je Chat** (**Einstellungen → Verbindung**, „llama.cpp-Slots“, aus). Jeder Chat hält einen Server-Slot (`id_slot` in der Anfrage). Unteragenten nehmen freie Slots, danach Slots von Chats, die lange nicht geöffnet wurden. Sind alle belegt, gibt der am längsten nicht geöffnete Chat seinen Slot ab. `llama-server -np 4` richtet mehrere Slots ein. Wenn der Server ohne `--kv-unified` läuft, teilt sich der Kontext auf die Slots auf (jeweils `ctx-size / np`). Die Anzahl fragt die App direkt beim Server ab (`/props` → `total_slots` oder `/slots`), ohne vom Namen des Anbieters darauf zu schließen. Server ohne gemeldete Slots wie Strata erhalten Anfragen wie bisher. Die Slot-Nummer steht in „Kontextaufschlüsselung“.
- **Fenstergröße.** Die App öffnet sich an derselben Stelle und in derselben Größe wie beim Schließen. Ein maximiertes Fenster bleibt maximiert. Die App prüft die gespeicherten Werte anhand der verbundenen Bildschirme. Das Fenster ist mindestens 640×420, höchstens so groß wie der Bildschirm und vollständig sichtbar. Bei getrenntem Bildschirm wandert es in die Mitte des Hauptbildschirms.

## Statistik und Bereiche

**Statistik für alle Chats** (**Einstellungen → Statistik**. Die Seite lässt sich in **Darstellung → Im Chat** ausschalten). Für 7, 30 oder 90 Tage sehen Sie Durchläufe, gelesene und geschriebene Token, Zeit, den Anteil der Prompts aus dem Servercache und die Cache-Verluste. Das Diagramm nach Tagen zeigt gelesene und geschriebene Token, Zeit, Durchläufe oder Cache. Balken haben Tooltips. Die Modelltabelle zeigt Durchläufe, Token, Zeit, Token/s für den gesamten Durchlauf und Cache. Eine Liste zeigt die längsten Durchläufe und Chats mit dem höchsten Tokenverbrauch. Ein Klick öffnet den Chat an der Antwort. Die Statistik zählt nur den Hauptagenten und verwendet bereits an Antworten gespeicherte Werte. Antworten von vor der Tokenzählung zählen nur zur Zeit. Seit dieser Version wird das Modell bei der Antwort gespeichert. Ältere Antworten verwenden das Chatmodell.

**Zeitleiste des Durchlaufs** ist eine integrierte Erweiterung mit eigenem Tab über dem Chat. Abschalten in **Einstellungen → Erweiterungen**. Pro Durchlauf gibt es Spuren für „Modell“ (Warten auf das Modell, Prompt-Lesen, Nachdenken, Generierung), „Werkzeuge“, „Sie“ (Warten auf Genehmigung oder Antwort) und jeden Unteragenten. Balken liegen auf der Zeitachse, parallele Aufrufe in eigenen Zeilen. Oben sind die letzten Durchläufe mit Minibalken, Summen und Anteile je Tätigkeit, „Sonstiges“ (Engine und App) und der Anteil der Prompts aus dem Servercache. Der Tooltip eines Balkens zeigt Start und Dauer. Beim Prompt-Lesen zeigt er auch die Cache-Menge und die Ursache von Verlusten. Zoomen Sie mit „−“, „An Breite anpassen“, „+“ oder Ctrl und Mausrad. Der laufende Durchlauf aktualisiert sich automatisch.

Unter dem Eingabefeld erscheinen der Ring für die Kontextbelegung, Token und Geschwindigkeit. Ein Klick öffnet die Statistik mit Kontext, Arbeitszeit, Geschwindigkeit, Eingabe- und Ausgabetoken, Aufrufzahl und Dateiänderungen. Arbeitszeit zählt auch beim Warten auf ein Werkzeug oder eine Genehmigung. Die Geschwindigkeit wird nur aus der Generierungszeit berechnet, ohne Werkzeugwartezeit und Prompt-Lesen.

Bei Strata erscheint darunter „Modellserver“ mit Daten aus `/metrics`: aktuelle Tätigkeit (Prompt-Lesen mit Prozentwert und Balken, Nachdenken oder Schreiben), Geschwindigkeit beim Generieren und Prompt-Lesen, Anteil akzeptierter Entwürfe und Cache-Treffer, GPU-Auslastung, Videospeicher, CPU, RAM und ein Geschwindigkeitsdiagramm. Die Phase steht auch in der Statuszeile. Während der Arbeit aktualisieren sich die Daten alle 1,5 Sekunden. Server ohne `/metrics` werden selten abgefragt und erhalten keinen Bereich.

Der Anbieter „Auto“ fragt `/health` ab. Meldet der Server `"service": "strata"`, arbeitet die Engine wie mit Strata und sendet `reasoning_effort` (low/medium/high oder `none` ohne Nachdenken). Andernfalls gelten Adressen mit `/v1` wie bisher als llama.cpp. Ausgewählter Anbieter und Denkstufe sind im Aktivitätsbereich sichtbar.

**Generierungsparameter** stehen in **Einstellungen → Generierung**. Oben finden Sie Vorgaben („Serverstandard“, „Präzise“, „Ausgewogen“, „Kreativ“, nur für Temperatur, top-p, top-k und min-p) und eine Zusammenfassung der Daten pro Anfrage. Darunter sind „Zufälligkeit“, „Wiederholung“ und „Länge und Reproduzierbarkeit“. Jeder Parameter hat einen Regler mit genauem Wert und einen Schalter „eigener Wert“. Ist der Schalter aus, wird der Parameter nicht gesendet. Die Zeile zeigt den Serverwert in Grau (bei llama.cpp und Strata aus `/props`). Unter „Erweitert“ können Sie andere JSON-Felder eingeben, die beim Tippen geprüft werden. `messages`, `model`, `tools` und `stream` sind gesperrt. Die Werte werden in jede Modellanfrage eingesetzt, auch Hauptdurchlauf, Planen, Unteragenten und Fortsetzung nach „Nachdenken stoppen“. Sie überschreiben die Engine-Vorgaben. Die Wiederholungsstrafe wird sowohl als `repetition_penalty` als auch als `repeat_penalty` (llama.cpp) gesendet. Änderungen gelten ab der nächsten Nachricht ohne Neustart.

„Nur eine Modellanfrage gleichzeitig“ (**Einstellungen → Verbindung**, standardmäßig an) reiht die Generierungsanfragen aller Chats, Unteragenten und Phasen über eine gemeinsame Sperrdatei im Datenordner ein. Beim Warten erscheint „Wartet auf freien Modellzugriff“ unter dem Eingabefeld. Modelllisten und Statusabfragen gehen nicht durch die Warteschlange.

Die Kontextgröße wird beim Start der Sitzung am Modellserver ermittelt. Bei llama.cpp und Strata kommt sie aus `/props` oder `/slots` (tatsächlich zugewiesener Kontext, ohne `n_ctx_train` aus der Modellliste), bei anderen aus `/v1/models`, bei Ollama aus `/api/show`.

Der Chat folgt dem Ende, bis Sie nach oben scrollen, und setzt die Verfolgung unten fort. Aufgeklappte Aufrufe, Bilder und ein wachsendes Eingabefeld unterbrechen das nicht.

`svg`- und `html`-Blöcke können gerendert angezeigt werden. Die Schaltfläche neben „Kopieren“ ersetzt den Code durch das Ergebnis. Animationen und Skripte laufen. Die Darstellung läuft in einem isolierten Frame (`sandbox="allow-scripts"` ohne gemeinsame Origin), der keinen Zugriff auf das App-Fenster, sein Token oder lokale HTTP-Dienste hat. Nur HTTPS-Ressourcen werden geladen.

Das Menü **Optionen** unter dem Eingabefeld enthält die Schalter „Planung“ und „Recherche“ (im Modus `agent`) sowie die Einstellung „Systemprompt“ für den Chat, und die Zahl auf der Schaltfläche zeigt, wie viel davon eingeschaltet ist: die Recherche und ein gewählter Systemprompt. Mit „Planung“ schalten Sie ab der nächsten Nachricht eine eigene Planungsphase ein oder aus, ohne die Engine neu zu starten. Der Plan erscheint als Schritt `planning` zwischen den Werkzeugaufrufen. Der Wert in **Einstellungen → Agent** bleibt als Ersatzwert erhalten. Dort können Sie die automatische Erkennung abschalten.

Nach einer Antwort klappt alles vor dem Endtext (Zwischentext, Nachdenken und Aufrufe) in „Arbeit · Zeit · N Aufrufe“ ein. Klicken Sie zum Aufklappen. Schließen Sie die Karte der geänderten Dateien mit × und holen Sie sie mit der Schaltfläche im Chat-Kopf zurück.

Die Stecknadel setzt den aktuellen Tab neben den Chat. Mehrere Tabs sind möglich. Mit dem Pfeil in ihrem Kopf setzen Sie sie links oder rechts neben den Chat.

## Werkzeuge, MCP und Berechtigungen

**Einstellungen → Werkzeuge** zeigt alle Werkzeuge mit Beschreibungen, Suche und Schaltern. Die App holt die Liste im Hintergrund von der Engine und speichert sie im Cache, ohne einen Chat zu erstellen. Die Engine antwortet auch bei ausgeschaltetem Modellserver.

**Einstellungen → MCP-Server:**

- Die App bringt drei Server mit. **network** gibt dem Agenten Internetzugriff über `http_request` (Webseiten als bereinigter Text, JSON, Weiterleitungen, Proxys und Sitzungen mit Cookies), `dns_lookup` und `check_internet`. Der Server ist nach der Einrichtung beim ersten Start aktiv, sofern Sie dort das Häkchen nicht entfernen. **browser** steuert Ihren Chrome oder Edge. Im rechten Bereich können Sie dabei zusehen. **desktop-pilot** sieht und bedient den Desktop unter Windows und Linux. Diese beiden Server bleiben deaktiviert, bis Sie sie auswählen.
- Fügen Sie Server mit dem Formular oder durch Einfügen von JSON mit `mcpServers` hinzu. Sie können Server bearbeiten, löschen und wiederherstellen.
- Prüfen Sie Status, Fehler und Werkzeuge je Server. Ein Neustart betrifft die aktuelle Sitzung. Ohne Sitzung wird der Server im Hintergrund geprüft.
- Aktivieren Sie „Ohne Rückfrage“ für ein Werkzeug oder erlauben Sie den gesamten Server. Bei Erlaubnis für den ganzen Server können Sie das Kästchen eines Werkzeugs deaktivieren, damit es weiter nachfragt.
- Erstellen Sie Regeln für einzelne Aufrufe mit exakter Übereinstimmung der Argumente.

In der Genehmigungskarte können Sie Regeln über **Dieses Werkzeug immer erlauben** oder **Diesen Aufruf immer erlauben** anlegen. Neue Regeln gelten sofort in laufenden Sitzungen. Die Einstellungen werden in der Desktop-App gespeichert. Die Engine-Datei wird nicht geändert.

**Immer verweigern** in der Genehmigungskarte sperrt wahlweise das Werkzeug, Befehle mit gleichem Anfang (`run_command(git push*)`) oder diesen Pfad. Die Regel kommt in `deny` (**Einstellungen → Berechtigungen**), gilt sofort in allen laufenden Sitzungen und verweigert den aktuellen Aufruf.

**Hooks** (**Einstellungen → Hooks**, aus) sind eigene Befehle, die vor oder nach Werkzeugaufrufen mit passendem Namen laufen. Beispiele für reguläre Ausdrücke sind `write_file|edit_file`, `run_command` und `mcp__.*`. Der Befehl läuft im Projektordner und erhält den Aufruf als JSON auf der Standardeingabe (`event`, `tool`, `args`, danach `result`). Vor dem Aufruf setzt Exitcode 0 fort. JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` kann entscheiden oder Argumente ändern. Code 2 verweigert mit dem Grund aus stderr. Nach dem Aufruf sendet Code 2 stderr an den Agenten zur Korrektur, etwa bei einem fehlgeschlagenen Linter. `{"message": "..."}` bei Code 0 wird ebenfalls gesendet. Bei anderem Code oder Zeitüberschreitung meldet die App das und fährt fort. „allow“ überstimmt keine Verweigerungsregel. Die vollständige Beschreibung steht im Tab.

**Einstellungsprofile** (**Einstellungen → Profile**). Speichern Sie Verbindungs- und Agenteneinstellungen unter einem Namen wie „Lokal, ein Slot“ oder „Cloud, schnell“. Wenden Sie sie in den Einstellungen oder mit dem Umschalter unter dem Eingabefeld mit einem Klick an. Ein Stern zeigt spätere Änderungen an. Das Profil enthält Server, Modell, Generierungsparameter, Modi, Unteragenten, MCP, Limits und eine verschlüsselte Kopie des API-Schlüssels, die nicht an die Seite gelangt. Das Profil wirkt wie eine Einstellungsänderung. Chats übernehmen es ab der nächsten Nachricht.

**MCP-Werkzeuge im Hintergrund** (**Einstellungen → MCP-Server**, aus). Jedes MCP-Werkzeug erhält wie ein Hintergrundbefehl `run_in_background`, und der Agent bekommt einen kurzen Hinweis. Prüfung und Genehmigung laufen wie gewohnt. Regeln, „Ohne Rückfrage“ und die Genehmigungskarte sehen nur die eigentlichen Argumente. Der Aufruf läuft selbstständig. Der Agent erhält sofort eine Aufgabennummer und arbeitet weiter. Bei Abschluss bekommt er das Ergebnis wie bei einem Hintergrundbefehl. Unter dem Eingabefeld steht der Aufruf unter den Hintergrundaufgaben („MCP Server/Werkzeug …“) mit „Stoppen“. `task_output`, `task_wait` und `task_stop` funktionieren auch dafür. Nach einer Stunde wird ein offener Aufruf abgebrochen. Bilder bleiben nicht im Hintergrundergebnis, verwenden Sie dafür den normalen Aufruf. `ask_user` läuft nicht im Hintergrund. Der Schalter gilt ab der nächsten Nachricht, bei der die Engine neu startet.

**Einstellungen → Berechtigungen** legt den Modus und eigene Regeln `allow`, `ask` und `deny` im Format `run_command(git status*)` fest. Verweigerungen haben Vorrang.

Werkzeuge des Agenten:

| Werkzeug | Aktion |
| --- | --- |
| `agent_pause` | Wartet bis zu 300 Sekunden je Aufruf und höchstens 900 Sekunden pro Durchlauf. Der Chat zeigt einen Countdown und „Jetzt fortsetzen“. „Stoppen“ beendet das Warten. |
| `mcp_restart`, `mcp_status` | Starten ausgewählte MCP-Server neu oder prüfen ihren Status, ohne den Agenten neu zu starten. |
| `session_mcp` | Verbindet einen eigenen MCP-Server für die Sitzung, über ein Python-Skript aus den Projektordnern oder eine HTTP-Adresse auf `localhost`, im Loopback oder in einem privaten Netz. Die Befehle add, restart, disable und remove gelten nur für Server aus dieser Sitzung. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Gemeinsames Notizbuch mit Wortsuche, seitenweisem vollständigem Lesen, Bearbeiten von Abschnitten, Anhängen und Umbenennen. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Nur im Modus „Recherche“: mehrere Anfragen gleichzeitig stellen, Seiten als bereinigten Text lesen und Funde mit Zitaten außerhalb des Kontexts festhalten. Siehe „Recherche“. |
| `send_notification` | Sendet über Ihren Telegram-Bot eine Nachricht vor einer Aktion mit Genehmigung, vor einer Frage oder nach einer langen Aufgabe. Nur bei eingeschalteten Benachrichtigungen verfügbar. |

## Recherche

**Recherche** ist ein Modus für Fragen, die Quellen erfordern. Der Agent sucht mit mehreren Anfragen gleichzeitig, liest die gefundenen Seiten, hält Zitate in Notizen fest und antwortet mit Links zu den gelesenen Quellen. Im Modus `agent` können Sie die Recherche im Menü **Optionen** unter dem Eingabefeld ein- und ausschalten. Das geht auch unter **Einstellungen → Recherche**, wo Sie Profile und Suchdienste verwalten. Änderungen gelten ab der nächsten Nachricht.

- **Profile** legen den Zweck der Recherche fest. Sechs sind bereits eingerichtet: Allgemein, Technik, Wissenschaft, Vergleich, Nachrichten und OSINT. Im Profil beschreiben Sie das Ziel in eigenen Worten und wählen die Tiefe (Schnell, Normal oder Gründlich), die die Zahl der Quellen und Suchrunden bestimmt. Sie wählen die Antwortform (Kurzantwort, Ausführlicher Bericht, Vergleichstabelle oder Eigene Vorlage), integrierte Quellen, bevorzugte und ausgeschlossene Websites sowie die Suchsprache. Außerdem legen Sie fest, ob Projektdateien Vorrang vor dem Web haben und ob der Agent die Antwort im Projektordner `research` speichert. Integrierte Profile lassen sich bearbeiten und per Knopfdruck zurücksetzen. Sie können auch eigene hinzufügen. Bei eingeschalteter Recherche zeigt das Menü „Optionen“ das aktive Profil an. Dort können Sie es direkt wechseln.
- **Rechercheplan.** Vor der ersten Suche in einem Chat zeigt der Agent eine Karte: wie er die Frage verstanden hat, was er klären will, seine ersten Suchanfragen, wovon er ausgeht und wo er sucht. Klicken Sie auf **Starten**, wählen Sie eine andere Tiefe für diese Recherche oder schreiben Sie, was geändert werden soll. Bis zu Ihrer Antwort arbeitet die Suche nicht. Spätere Fragen im selben Chat kommen ohne Karte aus, sofern der Agent kein neues Thema erkennt. Derselbe Plan geht an Telegram und an Ihre Kanäle; eine Antwort dort startet die Recherche oder ändert sie. Ist für Fragen des Agenten eine Wartezeit eingestellt und läuft sie ab, fährt der Agent nach seinem Plan fort. Läufe ohne Nutzer (Zeitplan, Webhook, Ablauf) haben keinen Rechercheplan. Der Schalter „Rechercheplan vor der Recherche anzeigen“ im Profil schaltet ihn ab.
- **Suchdienste** bestimmen, wo der Agent sucht. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub und Stack Overflow sind integriert und benötigen keinen Schlüssel. Ein Dienst mit der Einstellung „bei jeder Anfrage“ antwortet standardmäßig. Bei „wenn der Agent den Dienst nennt“ antwortet er nur auf ausdrückliche Auswahl durch den Agenten. In jedem Profil markieren Sie die gewünschten integrierten Dienste.
- **Eigene Dienste** erhalten die Suchbegriffe an der Stelle `{query}` in ihrer Adresse. Das kann Ihre SearXNG-Instanz sein (`http://127.0.0.1:8080/search?q={query}&format=json`), eine kostenpflichtige API oder die Suche einer Website. Vorlagen füllen die Felder für SearXNG, Brave Search, Tavily, Google, Kagi und Exa aus. Weitere Platzhalter sind `{count}`, `{freshness}`, `{lang}` und `{key}`. Bleibt ein Platzhalter leer, entfällt der zugehörige Parameter. Die Antwort kann als JSON, Atom- oder RSS-Feed oder als Ergebnisseite vorliegen. Bei JSON erkennt die App die Ergebnisliste selbst. Alternativ geben Sie unter „Details zu Anfrage und Antwort“ die Felder an. „Testen“ führt eine Anfrage aus und zeigt das Ergebnis. Eigene Dienste für jede Anfrage antworten zuerst. Die integrierten Dienste springen bei Bedarf ein.
- **Schlüssel.** Der Schlüssel eines Dienstes wird wie der API-Schlüssel geschützt gespeichert. Er wird ausschließlich an den Host dieses Dienstes gesendet, auch bei einer Weiterleitung. Weder die Seite noch der Agent erhalten ihn zu sehen.
- **Werkzeuge.** In diesem Modus erhält der Agent `web_search` (bis zu sechs Anfragen pro Aufruf an den Standarddienst oder die angegebenen Dienste, bei Bedarf mit Zeitraum und Sprache), `read_pages` (bis zu acht Seiten gleichzeitig als bereinigter Text oder nur die für eine Frage relevanten Passagen), `research_note` und `research_notes`. Diese Werkzeuge lesen nur und benötigen keine Genehmigung. PDF-Dateien lassen sich lesen, wenn das Paket `pypdf` in der Python-Umgebung der App installiert ist. Ihre MCP-Server bleiben verfügbar.
- **Nur bekannte Adressen.** `read_pages` öffnet eine Adresse nur, wenn sie in den Suchergebnissen, auf einer gelesenen Seite, im Ergebnis eines anderen Werkzeugs oder in Ihrer Nachricht vorkam. Vom Modell erfundene Adressen werden abgewiesen. Eine Seite kann den Agenten nicht in Ihr lokales Netzwerk leiten. Adressen dort lassen sich nur öffnen, wenn Sie sie selbst angeben. Ausgeschlossene Websites werden weder aufgeführt noch geöffnet.
- **Notizen mit Zitaten.** `research_note` hält einen Fund mit Adresse und Originalwortlaut der Seite fest. Die App gleicht das Zitat mit dem Seitentext ab und meldet dem Agenten, wenn es dort fehlt. Die Notizen liegen außerhalb des Kontexts im Chatordner (`research-notes.json`) und bleiben bei der Kontextverdichtung erhalten. Danach wird der Agent daran erinnert, sie erneut zu lesen.
- **Quellen.** Ein Chat mit Recherche erhält in der Seitenleiste den Tab **Quellen**. Er listet jede Seite auf, die der Agent gelesen hat, mit Kennzeichen: gelesen, in der Antwort verwendet, wie viele Notizen sie zitieren und wie viele ihrer Zitate auf der Seite gefunden wurden (✓) oder nicht (✗). Eine Seite, die nur eine Notiz nennt und die nie gelesen wurde, ist ebenfalls gekennzeichnet. Darunter stehen die Notizen mit ihren Zitaten und die gestellten Suchanfragen. Ein Klick auf eine Quelle öffnet die Seite im Browser; „Als Markdown kopieren“ und „In Datei speichern“ liefern die ganze Liste als Dokument mit Links.
- **Unbekannte Links.** Enthält die Antwort einen Link, der während der Recherche nirgends vorkam, führt ein Hinweis im Chat ihn zur Prüfung auf.
- **Ziele der Anfragen.** Suchanfragen gehen an die gewählten Dienste. Die Seiten werden von diesem Computer aus geladen. Ist kein Dienst markiert, recherchiert der Agent mit den Projektdateien und Ihren MCP-Servern.

## Experimentell

Unter **Einstellungen → Experimentell** stehen Funktionen in der Erprobung. Jede ist aus, bis Sie sie einschalten, und kann sich ändern oder wieder verschwinden.

- **Fremde Schriften in Antworten.** Lokale Modelle streuen gelegentlich ein chinesisches Wort, ein kyrillisches oder ein Komma in voller Breite in eine Antwort in einer anderen Sprache ein. Die App erkennt ein solches Wort daran, was Sie im Chat schreiben: Eine Schrift, in der Sie schreiben, ist Ihre eigene – wer Chinesisch liest, behält seine Schriftzeichen. Ein Zitat aus der Unterhaltung, eine Übersetzung nach einem Doppelpunkt, Code und eine eigene Zeile bleiben unberührt. „Nur melden“ listet das Gefundene unter der Antwort auf. „Entfernen“ bricht die Antwort direkt vor einem solchen Wort ab und lässt das Modell an dieser Stelle fortfahren: Das Wort gelangt weder in den Chat noch in den Verlauf, und Satzzeichen in voller Breite werden an Ort und Stelle durch normale ersetzt. Ein Wort, das das Modell an derselben Stelle erneut schreibt, bleibt stehen, und der Hinweis unter der Antwort sagt das.
- **Ähnlich aussehende Buchstaben in Aufrufen.** Mit „Entfernen“ wird ein Aufruf, dessen Dateiname oder Befehl Buchstaben eines anderen Alphabets enthält, die wie die benachbarten aussehen (`соnfig.py` mit kyrillischem „о“), einmal zurückgehalten, zusammen mit dem vermutlich gemeinten Namen. Derselbe Aufruf wird beim zweiten Mal ausgeführt, ebenso ein Aufruf für eine Datei, die wirklich so heißt.
- **Fortsetzung einer abgebrochenen Antwort.** „Mit der Antwort selbst“ setzt einen Server voraus, der eine begonnene Antwort fortsetzt, wie llama.cpp: Nichts wird erneut gelesen. „Mit einem Hinweis an das Modell“ funktioniert mit jedem Server. Die Statistik zählt solche Wörter je Modell.

## Notizbuch und Anweisungen

Das **Notizbuch** ist der persönliche Langzeitspeicher des Agenten über Sitzungen hinweg. Es enthält Angaben zu Ihnen und Ihren Projekten, geprüfte Fakten zu Werkzeugen, Fehler und Erkenntnisse. Nur die Regeln für das Notizbuch stehen im Systemprompt. Die Titelliste erhält der Agent mit der ersten Nachricht und bei Änderungen der Liste. Früher standen die Titel im Systemprompt, sodass jede neue Notiz den Server zum erneuten Lesen des gesamten Kontexts zwang. Das frühere Verhalten können Sie in **Einstellungen → Agent** („Notiztitel im Systemprompt“) einschalten. Der Agent fragt den Notiztext selbst ab. Mit „Notizen an Nachrichten anhängen“ werden passende Notizen anhand ähnlicher Wörter automatisch beigefügt. Der Seitenbereich zeigt die Notizen und erlaubt Bearbeiten und Löschen. Standardmäßig führt der Agent das Notizbuch ohne Genehmigung. In **Einstellungen → Agent** schalten Sie die Rückfrage an.

**Skills** (**Einstellungen → Skills**). Ein Skill ist ein Ordner mit `SKILL.md` und den Frontmatter-Feldern `name`, `description` und optional `disable-model-invocation`. Installieren Sie über „Aus einem Ordner…“, „Aus einer ZIP-Datei…“ oder über einen GitHub-Link zum Repository (`https://github.com/owner/repo`), zu einem Ordner darin (`…/tree/main/skills/name`) oder direkt zu `SKILL.md`. Nur Skill-Ordner werden heruntergeladen. Mit installiertem Git klont die App mit `--depth 1 --filter=blob:none --sparse` und verwendet `sparse-checkout` für die benötigten Ordner. Die Liste stammt aus dem Repository-Baum, ohne die Dateien herunterzuladen. Ohne Git liest die App den Baum über die GitHub-API und lädt nur die Skill-Dateien. Bei mehreren Skills werden alle passenden installiert und andere als übersprungen aufgeführt. Ein vorhandener Name wird nur mit „Ersetzen“ überschrieben. Die App kopiert die Dateien und führt keinen Skill-Inhalt aus. Archive werden auf Einträge außerhalb des Zielordners geprüft. Dateigröße und -anzahl sind begrenzt.

Unter „Installationsort“ wählen Sie den **Testordner** (`skills-test` im App-Datenordner, Standard), den Hauptordner `~/.agent_sim/skills`, den Engine-Ordner `agent_sim/skills` oder einen **eigenen Ordner** per „Ordner auswählen“. Den Testordner oder eigenen Ordner verwendet die Engine als zusätzliches Skill-Verzeichnis. Sie können einen Skill im Chat testen und ihn anschließend im Hauptordner installieren. Die Liste zeigt die Quelle jedes Skills. Ein gleichnamiger Skill aus einem Ordner mit höherer Priorität (Hauptordner > Testordner > Engine) blendet ihn aus, gekennzeichnet mit „ausgeblendet“. Sie können `SKILL.md` ansehen, den Ordner öffnen und den Skill mit zwei Klicks löschen. Skills aus dem Engine-Ordner können in der Oberfläche nicht gelöscht werden. Die Engine liest Skills beim Start, also gelten Änderungen ab der nächsten Nachricht.

**Zwei Speicherbereiche des Agenten.** Das Notizbuch enthält projektübergreifende Informationen: wer Sie sind, Ihre Vorlieben und Umgebung, das Werkzeugverhalten, Fundorte und Erkenntnisse mit Begründung. Werkzeugergebnisse, Protokolle, Versionen und einmalige Fehler werden dort nicht festgehalten, weil sie veralten und ein einmaliger Fehler nicht wieder auftreten muss. Projektspezifisches steht im Notizdokument `AGENTS.md` (oder in einem vorhandenen `Agent.md` oder `CLAUDE.md`): Aufbau, Build- und Testverfahren, Kontext der aktuellen Aufgabe, erprobte Methoden und Fallstricke. Ist die Datei vorhanden, soll der Agent sie vor der Arbeit lesen. Ansonsten soll er sie anlegen, sobald er etwas speichern kann. Schalten Sie das mit „Agent führt Projektnotizen“ in **Einstellungen → Agent** aus. Im Prompt steht nur, ob die Datei existiert, sodass Änderungen daran den Prompt-Cache nicht zurücksetzen.

**Ein Notizbuch pro Projekt** (unter **Einstellungen → Agent** ist „Projektnotizbuch“ eingeschaltet). Neben dem gemeinsamen Notizbuch führt der Agent eines für das aktuelle Projekt. Darin hält er fest, was er über Code und Aufgabe herausgefunden hat, welche Entscheidungen aus welchen Gründen gefallen sind, wo etwas liegt und welche Arbeiten erledigt oder noch offen sind. Die Notizen bleiben bei einer Kontextverdichtung und in späteren Chats desselben Projekts erhalten. Ein Chat in einem Worktree nutzt das Notizbuch des zugehörigen Projekts. `AGENTS.md` bleibt das kurze Handbuch im Projekt. Das Notizbuch liegt im Datenordner der App und fügt dem Projekt keine Dateien hinzu. Sind beide Notizbücher aktiv, akzeptieren die Notizbuchwerkzeuge `scope` (`project` oder `global`). Die Suche erfasst beide Notizbücher, und die Titel aus beiden werden mit Ihrer Nachricht übermittelt. Im Notizbuchfenster wechseln Sie zwischen „Alle Projekte“ und „Dieses Projekt“.

**Projektanweisungen** sind Regeln in `AGENTS.md` (auch `Agent.md` oder `CLAUDE.md`), etwa zum Build, Stil und zu Dateien, die unverändert bleiben sollen. Im Fenster können Sie die Datei lesen, anlegen, selbst schreiben oder vom Agenten schreiben lassen. Die Übernahme in den Kontext aktivieren Sie dort oder in **Einstellungen → Agent**. Ihr Text steht im Systemprompt so, wie er zu Beginn des Chats war. Ändert sich die Datei später, erhält der Agent die Änderungen mit Ihrer nächsten Nachricht, und der Server behält seinen Cache des Gesprächs.

## Sprachen, Tastenkürzel und Bildrate

Die Oberfläche ist in 15 Sprachen verfügbar: Englisch, Russisch, Ukrainisch, Polnisch, Deutsch, Französisch, Spanisch, Portugiesisch, Chinesisch, Koreanisch, Vietnamesisch, Hindi, Bengalisch, Arabisch und Urdu. Übersetzungen stehen in [sim_gui/frontend/locales](../sim_gui/frontend/locales), die Quelle ist `en.json`. Für eine neue Sprache kopieren Sie `en.json`, benennen die Datei nach dem Sprachcode wie `pt-BR.json`, übersetzen die Werte und tragen den Sprachnamen in `languageName` ein. Nach dem Start erscheint die Sprache in den Einstellungen. Fehlende Schlüssel kommen aus dem englischen Wörterbuch. Pluralformen sind Objekte mit Schlüsseln für die Formen der Sprache (`one`, `few`, `many`, `other`, im Arabischen außerdem `zero` und `two`). `errors` übersetzt Python-Meldungen.

Übersetzungswerkzeug [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` prüft alle Sprachen auf die Texte aus `en.json`, dieselben Platzhalter `{...}` und die erforderlichen Pluralformen. Ein Test prüft dasselbe.
- `python scripts/locales.py missing <folder>` legt je Sprache eine Datei mit den unübersetzten Texten auf Englisch an, damit Sie sie separat übersetzen können.
- `python scripts/locales.py merge <folder>` fügt die Übersetzungen ein und ordnet die Schlüssel wie in `en.json`.

Genehmigungskarten und andere Texte der Engine (Fragen, Hinweise und Konsolenausgaben) erscheinen in der Oberflächensprache. Die Karte zeigt die Angaben zum Aufruf, also das Werkzeug, seine Argumente und den Datei-Diff. Die Angaben der Engine zur Tastenbelegung erscheinen als Hinweise an den Schaltflächen. Text von rechts nach links (Arabisch und Urdu) erscheint in Nachrichten und Eingabefeld bei jeder Sprache korrekt. Die Oberfläche selbst wird für diese Sprachen noch nicht gespiegelt.

Tastenkürzel ändern Sie in **Einstellungen → Tastenkürzel**. Standard:

- `Enter` sendet eine Nachricht oder eine Ergänzung zur laufenden Aufgabe.
- `Shift+Enter` fügt eine Zeile ein.
- `Ctrl+N` startet eine Sitzung im aktuellen Arbeitsbereich.
- `Ctrl+K` sucht in Sitzungen und ihren Inhalten.
- `Ctrl+B` blendet die Seitenleiste ein oder aus.
- `Ctrl+,` öffnet die Einstellungen.
- `Ctrl+Shift+E` öffnet den Projektbereich.
- `Ctrl+P` stoppt den laufenden Durchlauf.
- `Escape` schließt ein Menü oder einen Dialog oder hebt die Chat-Auswahl auf.
- `Ctrl+Shift+P` öffnet die Befehlspalette.
- `F1` öffnet die Liste der Tastenkürzel.
- `Ctrl+F` im Einstellungsfenster durchsucht Einstellungen.
- `Alt+↑` / `Alt+↓` springt zur vorherigen oder nächsten Chatnachricht.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` wechselt zum nächsten oder vorherigen Tab über dem Chat.
- ``Ctrl+` `` wechselt zur Chatkonsole und zurück, auch in einem neuen Chat.
- `↑` / `↓` in einem leeren Eingabefeld ruft frühere Nachrichten ab.
- `1`–`9` wählt eine Antwort auf die Agentenfrage, wenn der Cursor nicht im Eingabefeld steht.
- `Ctrl+click` und `Shift+click` wählen mehrere Chats.

Die Aktualisierungsrate des Streams (5–60 Bilder/s) steht in **Einstellungen → Darstellung**.

`/` zeigt den App-Befehl `/goal` (siehe „Ziel“) und Befehle der ursprünglichen Engine: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session` und `/subagents`. Stoppen Sie einen aktiven Durchlauf, bevor Sie einen Befehl ausführen. Normaler Text wird als Ergänzung zur Aufgabe gesendet.

## App-Fenster und Darstellung

Die Oberfläche öffnet sich in einem Chrome-App-Fenster ohne Tabs und Adressleiste. Falls Chrome fehlt, nutzt sie Edge, das zu Windows gehört. Manuell wählen Sie mit `--browser chrome` oder `--browser edge`. Chrome kommt zuerst, weil Edge Elemente über Seiten einblendet: Copilot beim Tippen, ein Menü beim Markieren und Übersetzungsvorschläge. Im eigenen App-Profil sind sie aus, können aber nach Edge-Updates zurückkehren. Ihr normaler Browser und seine Einstellungen bleiben unberührt. Python bleibt das Backend, und Agentenprozesse, Dateien, Einstellungen und Schlüssel funktionieren wie bisher. Ein lokaler WebSocket auf `127.0.0.1` verbindet die Seite mit Python. Ein Einmaltoken und eine Origin-Prüfung schützen den Zugang. Die App endet beim Schließen des Fensters, sofern „Nach Schließen des Fensters weiterlaufen“ (**Einstellungen → Infobereichssymbol**) aus ist. Bei laufenden Agenten fragt das Fenster nach Bestätigung.

Die Wahl vermeidet den Zielkonflikt zwischen Geschwindigkeit und sicherem Rendering in Qt WebEngine:

| Fenster 2546×1318 (4K-Bildschirm, 150 %) | Klick bis Anzeige: Einstellungen | Bereich | Scrollen | Videospeicher |
| --- | --- | --- | --- | --- |
| Qt, Software-Rendering | 709 ms | 230 ms | ruckelt | 0 MB |
| Qt, GPU (D3D11 oder Vulkan) | 70 ms | 58 ms | flüssig | **12,7–25 MB Speicherleck pro Bild** |
| Edge | unter 16 ms | unter 16 ms | 144 Bilder/s, p95 7,3 ms | 290 MB, stabil |

Das Leck tritt mit leerem `QWebEngineView` unter Qt 6.10.3 und 6.12.0 und mit QML `WebEngineView` auf, also in Qt WebEngine selbst. Es belegte nach 24 Sekunden Animation 15 GB. Unter Edge stieg der Videospeicher bei 30 Sekunden durchgehendem Streamen und Scrollen um 5 MB.

**Einstellungen → Darstellung → Hardwarebeschleunigung** schaltet die GPU ab, wenn ein lokales Modell den Speicher braucht. Die Oberfläche wird dann langsamer.

Das integrierte Qt-Fenster mit Software-Rendering dient als Ausweichlösung. Es startet automatisch ohne Edge und Chrome oder mit `--qt-window`. `tests/qt_vram_runner.py --backend auto` prüft, ob das Leck in einer neueren Qt-Version behoben ist. `AGENT_SIM_GPU=1` schaltet die GPU in diesem Fenster nur für diese Prüfung ein.

Weitere Änderungen für die Geschwindigkeit: Spinner animieren schrittweise, der Stream überträgt nur Änderungen, Markdown berechnet nur das offene Ende der Antwort neu, SQLite schreibt außerhalb des Qt-Threads, und Zeilen eingeklappter Werkzeuggruppen entstehen beim ersten Öffnen.

## Infobereichssymbol und eigene Symbole

**Einstellungen → Infobereichssymbol.** Neben der Uhr erscheint standardmäßig das Workroom-Agent-Symbol. Ein Klick zeigt das Fenster. Das Menü bietet „Workroom Agent anzeigen“, einen neuen Chat, Einstellungen, den aktuellen Agentenstatus (Arbeit, Warten auf Antwort oder Hintergrundbefehle), eigene Einträge und „Workroom Agent beenden“. Bei laufenden Agenten wird vor dem Beenden nachgefragt.

- **Nach Schließen des Fensters weiterlaufen** (aus). Agenten und geplante Aufgaben laufen bei geschlossenem Fenster weiter. Öffnen Sie das Fenster über das Symbol erneut. Fertige Antworten und Fragen erscheinen als Benachrichtigungen.
- **Eigene Menüeinträge** haben einen Namen und eine Aktion: neuen Chat mit Text im Eingabefeld öffnen, geplante Aufgabe starten, Link (http/https) oder Ordner öffnen, Einstellungstab oder Chat öffnen. Ein Befehl für ein geschlossenes Fenster wird beim Öffnen ausgeführt.
- **Ein erneuter Start** zeigt das laufende Fenster und öffnet keine zweite Kopie.

**Einstellungen → Symbole.** Ersetzen Sie beliebige Symbole durch Ihr eigenes SVG, etwa in der Seitenleiste, unter dem Eingabefeld, in Menüs, Nachrichten und Einstellungen. Das **App-Logo** erscheint am Fenster, in Taskleiste, Infobereich und Tab und ersetzt den Funken in der App. Eingelesen werden nur Formen (bis 64 KB). Skripte, Stile, externe Links und Ereignishandler werden verworfen. Farben bleiben erhalten. Ist keine Farbe angegeben, gilt die Textfarbe. „Standardsymbol wiederherstellen“ und „Alle Standardsymbole wiederherstellen“ machen den Austausch rückgängig.

## Einstellungen und Daten

Die Oberfläche speichert Einstellungen getrennt von der CLI. Unter Windows öffnen Sie den Datenordner mit **Einstellungen → Über die App → Datenordner öffnen**. Standard ist Qt `AppLocalDataLocation`, normalerweise `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # Einstellungen und geschützter Schlüssel der Oberfläche
├── agent-sim.log           # Ausgabe beim Start ohne Konsole (voriges Protokoll: agent-sim.old.log)
├── agent-sim.ico           # Verknüpfungssymbol aus „Über die App“
├── sessions.sqlite3        # Verlauf, Antwortblöcke, Entwürfe und Metadaten
├── interface-profile-*/    # eigenes Fensterprofil: Größe und Position
├── notebook.sqlite3        # gemeinsames Notizbuch des Agenten
├── projects/               # Notizbuch des Agenten für jedes Projekt (<id>/notebook.sqlite3)
├── tool_catalog.json       # Cache der Werkzeugliste
└── runtime/
    └── <session-id>/
        ├── project.txt     # eigener Laufzeitpfad des Projekts
        ├── memory.json     # Speicherschnappschuss der ursprünglichen Engine
        ├── owned-mcp.json  # vom Agenten in dieser Sitzung angelegte MCP-Server
        ├── research-notes.json # Rechercheergebnisse mit Zitaten
        ├── outputs/        # vollständige Werkzeugergebnisse und Bilder
        └── core/           # Werkzeugprotokoll, Pläne und Sicherungen
```

Ein neuer API-Schlüssel aus der Oberfläche unter Windows wird für den aktuellen Benutzer mit Windows DPAPI verschlüsselt. Der Schlüssel wird nicht an JavaScript zurückgegeben oder in die Sitzung exportiert. Lassen Sie das Feld leer, um den vorhandenen Schlüssel zu behalten oder der Engine ihre `config.ini` bzw. Umgebungsvariablen zu überlassen. Chatverlauf und Werkzeugergebnisse werden lokal als Klartext gespeichert.

Agenteneinstellungen gelten ab dem nächsten Durchlauf. Ändern sich Verbindung, Modell oder Agenteneinstellungen, startet der Prozess neu und lädt den gespeicherten Speicher. Ein in den Einstellungen gewähltes Python hat Vorrang. Sonst verwendet die App `.venv` der Oberfläche und danach das Python der App.

## Projektstruktur

```text
agent_sim_gui/
├── main.py                 # Einstiegspunkt der App
├── start.bat               # Windows-Start ohne Konsole (pythonw)
├── start-console.bat       # Start mit Konsole für die Ausgabe
├── setup.bat               # Installation in einer separaten Umgebung
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # Start, Qt-Ausweichfenster und Symbol
│   ├── web_host.py         # Chrome/Edge-Fenster, lokaler WebSocket und Seiten
│   ├── bridge.py           # erlaubte RPC-Aufrufe, Sitzungen, Streamänderungen und Import
│   ├── terminal_host.py    # Chatkonsolen auf App-Seite: Seite und Agentenwerkzeuge
│   ├── tray.py             # Infobereichssymbol, Menü und Benachrichtigungen bei geschlossenem Fenster
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, Stoppen und Diagnose
│   │   ├── worker.py       # Adapter für das bestehende agent_sim
│   │   ├── desktop_tools.py # Pause, Notizbuch, Sitzungs-MCP und MCP-Regeln
│   │   ├── research_tools.py # Recherchewerkzeuge für Suche, Seiten als Text und Notizen
│   │   ├── script_guard.py # fremde Schriften in einer Antwort und ähnlich aussehende Buchstaben in Aufrufen
│   │   ├── mcp_background.py # MCP-Aufrufe als Hintergrundaufgaben der Engine
│   │   ├── turn_timeline.py # Zeitleiste: Modell, Werkzeuge, Wartezeit und Unteragenten
│   │   ├── hunk_review.py  # Dateiänderungen vor dem Schreiben in Abschnitten prüfen
│   │   ├── user_hooks.py   # Hook-Befehle vor und nach Werkzeugaufrufen
│   │   ├── command_snapshots.py # Dateikopien vor Konsolenbefehlen (verstecktes Git-Repository des Chats)
│   │   ├── slot_keeper.py  # Chat-Cache auf dem llama.cpp-Laufwerk, solange der Slot belegt ist
│   │   ├── subagents.py    # Beobachten der ursprünglichen Unteragentenausführung
│   │   └── browser_server.py # Start des ursprünglichen MCP-Browsers mit lokalem Relay
│   ├── services/
│   │   ├── settings.py     # Oberflächeneinstellungen und Lesen der CLI-Konfiguration
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, Papierkorb, tägliche Sicherungen und Umwandlung von Ereignissen in Verlauf
│   │   ├── search.py       # Suche in allen Chats und Filter
│   │   ├── terminal.py     # Chatkonsole: Shell, Befehlswarteschlange, Eingabe und Stopp
│   │   ├── stats.py        # Statistik aller Chats: Tage, Modelle und lange Durchläufe
│   │   ├── voice.py        # Sprachaufnahme für einen lokalen Erkennungsserver
│   │   ├── turns.py        # Dateien eines Durchlaufs und Wiederherstellung
│   │   ├── goals.py        # /goal: Befehl, Zielprüfung und Fortsetzung
│   │   ├── icons.py        # Bereinigung eigener SVG-Symbole und Logos
│   │   ├── shortcut.py     # Windows-Verknüpfung ohne Konsole
│   │   ├── export.py       # Chat-Export in Markdown und HTML
│   │   ├── notifications.py # Versand von Telegram-Benachrichtigungen
│   │   ├── extensions.py   # Erweiterungen: Manifeste, Beispiele und Dokumentation
│   │   ├── cli_import.py   # vollständige Chats aus Konsolenarchiven
│   │   ├── transfers.py    # Desktop-Export und -Import, Dumps ohne Protokoll
│   │   ├── instructions.py # Datei mit Projektanweisungen
│   │   ├── notebook.py     # gemeinsames Notizbuch
│   │   ├── research.py     # Suchdienste, Seiten als Text und Rechercheprofile
│   │   ├── scripts.py      # welche Schriften die eigenen des Lesers sind und wo eine andere ein Ausrutscher ist
│   │   ├── media.py        # Medien in Antworten: Dateityp nach Inhalt, Tickets, Dateien aus dem Web
│   │   ├── mcp.py          # MCP-Konfiguration und Berechtigungsregeln
│   │   ├── workspace.py    # Dateien lesen, Git und Modellliste
│   │   ├── changes.py      # Schnappschüsse und Diffs gegenüber Sitzungsbeginn
│   │   ├── outputs.py      # vollständige Ergebnisse, Kontextseiten und Bilder
│   │   └── browser.py      # Python-Zugriff auf das lokale MCP-Relay
│   └── frontend/
│       ├── index.html      # Grundgerüst der Oberfläche
│       ├── styles.css      # Gestaltung, Themes und Größen
│       ├── app.js          # Grundstruktur, Aktionen, Bereiche und Aktualisierungen
│       ├── sidebar.js      # Baum der Arbeitsbereiche und Chats
│       ├── controls.js     # Dialoge und Einstellungsseiten
│       ├── research.js     # Einstellungen → Recherche und Profilliste im Menü „Optionen“
│       ├── experimental.js # Einstellungen → Experimentell
│       ├── media.js        # Medien in Antworten und die Großansicht
│       ├── transcript.js   # stabile Nachrichtenknoten und gestreamtes Markdown
│       ├── select.js       # Auswahllisten in der Seite
│       ├── browser.js      # integrierte Ansicht und Steuerung des MCP-Browsers
│       ├── icons.js        # integrierte SVG-Symbole und eigene Ersatzsymbole
│       ├── personal.js     # Seiten „Infobereichssymbol“ und „Symbole“
│       ├── workbench.js    # Aufgabenliste, Chatübersicht und Einstellungsprofile
│       ├── split.js        # zweiter Chat oder Unteragent daneben
│       ├── terminal.js     # Tab „Konsole“
│       ├── chataids.js     # „Dazu fragen“, Pfadlinks, Kürzel und Tab-Reihenfolge
│       ├── stats.js        # Seite „Statistik“
│       ├── voice.js        # Spracheingabe: Aufnahme als WAV mit 16 kHz
│       ├── locales/        # Übersetzungen
│       └── vendor/         # lokales Marked, DOMPurify und ihre Lizenzen
├── scripts/
│   ├── locales.py          # Übersetzungen prüfen, fehlende Texte exportieren und einfügen
│   └── recover_chats.py    # gelöschte Chats in einer Datenbankkopie suchen und wiederherstellen
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # Dienste, echte Engine, Qt und Browseroberfläche
```

HTML/CSS/JavaScript stellen die Oberfläche dar. Start, Agentenprozesse, Berechtigungen, Dateien, Einstellungen, Schlüssel und Speicherung sind in Python umgesetzt. Node.js, npm und ein Frontend-Build sind zum Starten unnötig. Rust ist nicht erforderlich, weil das Rendering die Verzögerung verursacht hat.

## Funktionen

- Gestreamte Antwort des echten `AgentModel`. Folgen von Aufrufen und Gedanken klappen in aufeinanderfolgende Blöcke ein, getrennt durch normalen Text. Werkzeuge haben passende Symbole, nachladbare vollständige Ergebnisse und Bilder.
- Modi aus `agent_sim/models`: `agent`, `chat`, `debug`, `orchestrator` und weitere gefundene Ordner mit `run.py`.
- Mehrere gleichzeitige Sitzungen mit eigenen Prozessen, Berechtigungen, Speicher, Laufzeitdateien und MCP-Verbindungen.
- Fortsetzen gespeicherter Chats nach dem Schließen der App. Überschüssige inaktive Prozesse werden automatisch entladen.
- Textanhänge aus dem gewählten Projekt: bis zu 8 Dateien, 500 KB je Datei und 700.000 Zeichen pro Nachricht mit Anhängen.
- Modellauswahl aus `/v1/models` oder Eingabe einer eigenen ID.
- Die ursprüngliche Engine prüft `default`, `acceptEdits`, `plan` und `bypassPermissions`. Den Modus können Sie bei laufender Arbeit ändern. Im „Vollzugriff“ (`bypassPermissions`) fragt die App auch bei Pfaden außerhalb der Sandbox nicht nach. Die Engine prüft diese Pfade separat, sodass Desktop die Anfragen selbst beantwortet. Eine offene Genehmigungskarte schließt sich beim Moduswechsel mit einer Genehmigung. Ihre Regeln zum Nachfragen gelten weiter.
- Stoppen eines Durchlaufs oder einzelnen Werkzeugs und Präzisieren der Aufgabe während der Arbeit.
- Übersicht der Sitzungsänderungen mit Dateien, Zeilen, Zeichen und ausführlichem Diff. Ausgangspunkt ist der Schnappschuss vor dem ersten Durchlauf. Git / HEAD steht separat zur Verfügung.
- Unteragenten: Aktivierung, Werkzeuge, MCP, Genehmigungsanfragen, eingeschränkte Berechtigungen und Parallelität.
- Integrierter Browser, der dieselben Seiten, Tabs und Cookies wie der Agent verwendet. Aktivieren Sie MCP, wählen Sie **browser** und klicken Sie im Tab „Browser“ auf „Browser starten“.
- Skill-Katalog und Einstellungen für RAG, thinking, Speicher, Kontext, vision und parallele Werkzeugaufrufe.

## Prüfung

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

UI-Tests brauchen Google Chrome oder, wenn Chrome fehlt (wie in der CI), Chromium von Playwright. Installieren Sie es mit `python -m playwright install chromium`. Die Testseiten entfernen die Seiten-Sicherheitsrichtlinie, damit Playwrights Wartebedingungen funktionieren. Ein eigener Test prüft die Richtlinie auf der echten Seite. Integrationstests verwenden den echten benachbarten `agent_sim` und einen lokalen deterministischen OpenAI-kompatiblen Testserver. Sie rufen die produktive API nicht auf und verbrauchen keine Modelltoken.

Eigene Prüfungen am echten Qt-Fenster:

| Befehl | Prüft |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | Knotenstabilität bei 200 Aktualisierungen, Auswahlliste und Kontextmenü. |
| `tests/qt_repaint_runner.py --output <folder>` | Neuzeichnen der Schalter ohne zweite Eingabe. |
| `tests/qt_artifact_runner.py --output <folder>` | Artefakte bei schnellen Klicks: weiße Blitze auf dem echten Bildschirm und veraltete Pixel nach vollständigem Neuzeichnen. |
| `tests/qt_perf_runner.py --output <folder>` | Bildrate, Qt-Thread-Latenz, Chatwechsel und Speicher. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Verzögerung von echtem Klick und Scrollen bis zu neuen Pixeln im Qt-Fenster. |
| `tests/qt_vram_runner.py --backend auto` | Den Verlust an Videospeicher pro Bild in Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Klicklatenz, flüssiges Scrollen und Speicher im Edge-Fenster. |
| `tests/browser_vram_runner.py --output <folder>` | Stabilität des Edge-Videospeichers bei langem Streaming. |

## Einschränkungen der aktuellen Version

Dateiansichten und Diffs sind schreibgeschützt. Bearbeiten übernimmt der Agent. Cloud-Ausführung und PR-Erstellung fehlen. Das Layout ist für Arabisch und Urdu noch nicht gespiegelt, der Nachrichtentext wird korrekt gelesen.

Die Unterstützung von Modellen, RAG-Datenbanken und MCP-Servern hängt von der Engine-Konfiguration und der Verfügbarkeit der Dienste ab.

Reagiert ein fremdes Werkzeug nicht auf Abbruch, beendet die App unter Windows nach sechs Sekunden den Sitzungsprozess und seine Kindprozesse. Der Oberflächenverlauf bleibt erhalten. Der Agentenspeicher wird ab dem letzten abgeschlossenen Durchlauf wiederhergestellt.

Hauptsächlich geprüft sind Windows und Python 3.13. Unter Linux speichert der Schlüsselbund (KWallet, GNOME Keyring) den API-Schlüssel. macOS wurde nicht geprüft.
