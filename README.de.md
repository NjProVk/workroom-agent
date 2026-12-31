<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Eine Desktop-App für KI-Agenten, die auf Ihrer eigenen GPU laufen.**

Ein Coding-Agent für lokale Modelle und Cloud-APIs, vom einzelnen Chat bis zu Abläufen mit mehreren Agenten.<br>
Er liest Ihren Code, ändert ihn mit Ihrer Genehmigung und führt Befehle aus.<br>
Er hält den Prompt-Cache warm, damit lange Chats auf Ihrer GPU schnell und in der Cloud günstig bleiben.

**Fertige Voreinstellungen:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — oder eine beliebige OpenAI-compatible Adresse.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · **Deutsch** · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Herunterladen](#download) · [Was es kann](#what-it-does) · [In Aktion](#see-it-work) · [Alle Funktionen](#all-features) · [FAQ](#faq)

</div>

<br>

![Eine Nachricht: Der Agent plant, bearbeitet mit Genehmigung, führt die Tests aus und meldet das Ergebnis](docs/media/hero.webp)

<sub>Eine Nachricht: ein Plan auf Grundlage des echten Codes, eine Aufgabenliste, eine für die Sitzung genehmigte Änderung, jeder Befehl vor der Ausführung, erfolgreiche Tests und ein eigener Tab für jede Änderung. Die Aufnahme stammt aus der App. Nur die Modellantworten sind vorgegeben, damit der Clip kurz bleibt ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Was es kann

- **Lokal.** Chats, Einstellungen und API-Schlüssel liegen auf Ihrer Festplatte. Die App verbindet sich nur mit dem Modellserver Ihrer Wahl (llama.cpp, Ollama, Strata oder jede OpenAI-kompatible API) und mit Diensten, die Sie selbst einschalten, etwa Benachrichtigungen. Wenn Sie ein eigenes Modell möchten, lädt die App zusätzlich eine Engine von GitHub und ein Modell von Hugging Face herunter, und zwar erst, nachdem Sie auf die Schaltfläche geklickt haben, die deren Größe nennt.
- **Schnell auf einer GPU.** Agenten lassen den Modellserver oft das ganze Gespräch neu lesen. Workroom Agent hält den Anfang des Prompts von Anfrage zu Anfrage gleich: Der Planungsschritt nutzt denselben Anfang, die Werkzeugliste ändert sich nicht, und der Verlauf behält jede Nachricht so, wie der Server sie gelesen hat. llama.cpp und Strata nutzen ihren Cache, und jede Antwort zeigt, wie viele Tokens daraus kamen.
- **99 % aus dem Cache, gemessen auf OpenRouter.** Geprüft am 16. Dezember 2026: Von 617 Mio. Eingabe-Tokens an einem Tag kamen 611 Mio. aus dem Cache, nur 6,13 Mio. wurden neu gelesen. Der Grund ist derselbe wie bei lokalen Modellen: Der Verlauf behält jede Nachricht so, wie der Anbieter sie gelesen hat, und der Systemprompt bleibt gleich. Außerdem sendet jeder Chat OpenRouter eine eigene `session_id`, die den Chat bei dem Anbieter hält, der seinen Cache hat. Claude und Qwen bei Alibaba cachen nur, wenn die Anfrage es verlangt; die App verlangt es von selbst.
- **99,4 % aus dem Cache, auch auf der eigenen API von Anthropic.** Gemessen mit Claude Fable 5.2 in einer Arbeitsstunde am 15. Dezember 2026: Von 32,6 Mio. Eingabe-Tokens kamen 32,4 Mio. (99,4 %) aus dem Cache, 0,2 Mio. (0,6 %) waren neu und wurden für die nächste Anfrage in den Cache geschrieben, nur 118 Tokens (0,0004 %) wurden ohne Cache gelesen. Die App setzt die Cache-Markierung für Claude ans Ende jeder Anfrage, sodass die nächste dort alles Vorherige findet.
- **Genehmigungen und Rückgängig.** Änderungen und Befehle können auf Ihre Genehmigung warten. Sie können Änderungen Abschnitt für Abschnitt prüfen, einen ganzen Zug rückgängig machen (samt dem, was seine Befehle geändert haben) oder einen einzelnen Auftrag ausschalten und alles behalten, was Sie danach gewünscht haben. Regeln je Werkzeug sagen, was erlaubt ist, wonach gefragt wird und was verboten ist.
- **Im Fenster oder im Terminal.** `workroom` öffnet dieselben Chats in Ihrem Terminal, auch über SSH, und `workroom run` erledigt eine einzelne Aufgabe für ein Skript. Ein Chat, der hier beginnt, geht dort weiter.
- **Gesperrt heißt gesperrt.** Dateien, Ordner und ganze Projekte lassen sich für KI-Modelle sperren. Ein Passwort oder Token hat einen Namen, und das Modell sieht den Namen, nie den Wert ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Auch auf Ihren anderen Computern, Bildschirm inbegriffen.** Ein Server über SSH, ein Laptop nach dem Vergleich von sechs Ziffern, ein Telefon: Der Agent führt Befehle auf einem davon oder gleich auf einer ganzen Gruppe aus und überträgt Dateien. Öffnen Sie ihm den Bildschirm eines Computers, dann sieht er ihn und benutzt dort Maus und Tastatur, während auf jenem Bildschirm ein Schild mit einem Stopp-Knopf steht.
- **Anpassbar.** Designs, Symbole, Erweiterungen mit eigenen Tabs und Panels sowie Hooks vor und nach Werkzeugaufrufen. Die Oberfläche gibt es in 15 Sprachen.
- **Benachrichtigungen.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, E-Mail, Lark, Feishu, Mattermost oder ein Webhook. Genehmigungen und Fragen lassen sich aus ntfy, Matrix, Zulip, Telegram oder von Ihrem eigenen Server beantworten. Ein weiterer Dienst ist eine Python-Datei.
- **Automatisierung.** Webhooks starten den Agenten aus CI, cron oder jedem Skript. Abläufe verbinden mehrere Agenten zu einem Workflow, zum Beispiel einen Entwickler und einen Prüfer auf einem anderen Modell. Ein Webhook kann einen ganzen Ablauf starten, der aus einer Fehlermeldung des Servers eine Korrektur macht, sie prüfen lässt, testet, pusht und bereitstellt, während Sie schlafen. Wächter melden sich, wenn sich eine Seite, ein Ordner oder ein Server ändert, und was Sie einmal im Browser gezeigt haben, macht die App ohne Modell wieder. `--server` führt alles ohne Fenster aus.

<a name="see-it-work"></a>
## In Aktion

### In einer halben Minute startklar

Beim ersten Start wählen Sie Sprache und Aussehen, das Modell und den Arbeitsordner. Beim Modell schlägt die App eines vor, das zu Ihrem Rechner passt, lädt es herunter und startet es mit einem Knopf. Oder sie findet llama.cpp, Strata, Ollama, LM Studio, vLLM oder Jan, die dort schon laufen. Oder sie nimmt einen Cloud-Dienst (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral und weitere) mit Ihrem Schlüssel und prüft ihn vor dem Speichern.

![Erster Start: Sprache, Größe, ein Modell passend zu diesem Rechner, der darauf gefundene Server und die erste Aufgabe](docs/media/setup.webp)

### Ihr Modellserver, gestartet von der App

Wählen Sie die Engine und eine fertige Einstellung: ein Chat mit dem ganzen Kontext, mehrere Chats und Unteragenten, wenig Videospeicher oder nur der Prozessor. Die App findet das Programm, listet die Modelle auf, die schon auf Ihrem Computer liegen (die von Strata selbst, die von Ollama, GGUF-Dateien aus LM Studio, Hugging Face und Ihren Ordnern, jeweils mit der Bilddatei), und schreibt den Befehl, den sie ausführt. Sie startet den Server, wartet, bis er antwortet, und beendet ihn, wenn die App schließt.

![Ein Modellserver: eine fertige Einstellung, ein Modell von diesem Computer, sein Name in Strata, gestartet](docs/media/servers.webp)

### Eigenes Modell und Cloud, ein Klick dazwischen

Speichern Sie jede Verbindung unter einem Namen: das Modell auf Ihrem Rechner, OpenRouter, Claude. Ein Klick stellt die App auf eine andere um. Oder Sie nehmen ein Modell einer anderen Verbindung nur für einen Chat: Das Menü sagt, wie viel von diesem Chat es erst lesen muss, und die übrigen Chats behalten ihres. Jede Verbindung merkt sich ihr Modell, die Kontextgröße und die Generierungseinstellungen, und ein Schlüssel geht nur an seinen eigenen Server.

![Drei gespeicherte Verbindungen, mit einem Klick gewechselt; dann ein Cloud-Modell für einen einzigen Chat, die anderen bleiben bei ihrem](docs/media/connections.webp)

### Eine gemeinsame Konsole für Sie und den Agenten

Jeder Chat hat eine eigene Shell (PowerShell unter Windows, bash unter Linux), auch ein neuer Chat vor der ersten Nachricht. Wenn Sie etwas ausführen, sieht der Agent es mit Ihrer nächsten Nachricht. Er führt seine Befehle in derselben Shell aus, und Sie sehen sie direkt.

![Sie führen einen Befehl aus, und der Agent arbeitet in derselben Konsole weiter](docs/media/console.webp)

### Dieselben Chats in Ihrem Terminal

Geben Sie im Ordner eines Projekts `workroom` ein oder `workroom "was Sie möchten"`. Es ist dieselbe App ohne ihr Fenster: dieselben Chats, Modelle, Werkzeuge, Berechtigungen und dasselbe Gedächtnis. Ein im Terminal begonnener Chat steht auch im Fenster, und was Sie hier schreiben, erscheint sofort dort. Der Agent fragt, bevor er etwas ändert, und nur eine Ziffer antwortet: Die Wörter, die Sie gerade tippen, erlauben nicht versehentlich einen Befehl.

`/` öffnet die Befehle. Ein paar Wörter finden einen nach dem, was er tut, oder eine Einstellung: Die Einstellungen sind alle da, und was Sie im Terminal ändern, ändert sich auch im Fenster.

Über SSH ist es nicht anders. Bricht die Leitung mitten in einer Aufgabe ab, arbeitet der Agent weiter, und `workroom continue` bringt Sie zu ihm zurück. `workroom serve` zeigt das vollständige Fenster eines Servers in Ihrem Browser, und `workroom run "..."` erledigt eine Aufgabe für ein Skript: Die Antwort geht nach stdout, und der Exit-Code sagt, wie es ausging.

![Ein Auftrag hinter dem Befehl workroom; der Agent liest, ändert, fragt vor den Tests und antwortet. Danach derselbe Chat im Fenster und eine dort geschriebene Nachricht, die im Terminal erscheint](docs/media/terminal.webp)

### Fragen Sie zu allem, was auf dem Bildschirm ist

Drücken Sie `Ctrl+Alt+S` in einem beliebigen Programm. Der Bildschirm wird etwas dunkler: Klicken Sie ein Fenster an oder ziehen Sie einen Rahmen um einen Teil des Bildschirms, fragen Sie, und die Antwort erscheint auf einer kleinen Karte daneben. **Im Chat fortsetzen** macht daraus einen Chat. Nur in diesem Moment wird auf den Bildschirm geschaut, und bevor ein Bild zum ersten Mal an einen Server geht, fragt die Karte nach.

![Eine Fehlermeldung auf dem abgedunkelten Bildschirm angeklickt, eine Frage auf der Karte daneben, die Antwort gleich dort und dasselbe Gespräch als Chat geöffnet](docs/media/screen.webp)

### Arbeitet auch auf Ihren anderen Computern, Bildschirm inbegriffen

Fügen Sie einen Server über SSH hinzu oder einen Laptop im Nebenzimmer: ein Befehl darauf, sechs Ziffern zum Vergleichen. Der Agent führt dort Befehle aus, auf einem Computer oder gleich auf einer ganzen Gruppe, und überträgt Dateien in beide Richtungen. Öffnen Sie ihm den Bildschirm eines Geräts, dann sieht er ihn und benutzt dort Maus und Tastatur, wie er es auf diesem Computer kann: Er liest, was ein Programm meldet, und drückt den Knopf, den kein Befehl drücken kann. Das geht auch über SSH; jener Computer braucht dafür nur Python. Windows und Linux mit X11 funktionieren vollständig. Für Wayland (nur ansehen, `grim` muss installiert sein) und für den Mac ist es geschrieben, aber noch auf keinem echten Computer erprobt.

- **Geschlossen, bis Sie öffnen**, für jedes Gerät einzeln: nur ansehen oder auch steuern. Die Karte, die fragt, zeigt auf dem Bild, wohin genau die Maus klicken wird, bis Sie mehr erlauben.
- **Wer dort sitzt, hat Vorrang.** Solange der Agent zusieht, steht auf jenem Bildschirm ein Schild mit einem Knopf, der alles sofort beendet; solange jemand Maus oder Tastatur benutzt, wartet der Agent.
- **Sie sehen, was er sieht.** Das Bild steht in der Antwort. Es geht an das Modell des Chats und bleibt im Chat auf Ihrem Computer, nicht auf dem anderen.

![Ein Rechnungsprogramm auf einem Laptop öffnet sich nicht: Der Agent sieht auf dessen Bildschirm, startet die angehaltene Datenbank per Befehl und drückt dort auf Retry](docs/media/devices.webp)

### Der Agent zeichnet, was Worte nicht ausdrücken können

Bitten Sie um Optionen, zeichnet der Agent sie direkt in seiner Antwort in den Farben Ihres Designs. Er zeigt etwa einen Entwurf, Varianten nebeneinander, ein Schaubild oder ein kleines Diagramm. Eine Schaltfläche in der Darstellung fügt Ihre Auswahl ins Eingabefeld ein, damit Sie sie absenden können. Die Darstellung läuft in einer Sandbox ohne Zugriff auf die App oder das Internet. Den Code können Sie mit einem Klick anzeigen.

![Zwei Tabellenlayouts in der Antwort. Ein Klick auf eines fügt die Auswahl ins Eingabefeld ein](docs/media/visuals.webp)

### Zeigen Sie, was anders werden soll

Öffnen Sie Ihre Website im Browser des Agenten, drücken Sie **Zeigen** und klicken Sie an, was Sie anders haben möchten: einen Knopf, eine Überschrift, einen Abstand. Sagen Sie zu jeder Stelle, was sich ändern soll, auf einer Seite oder auf mehreren, und senden Sie alles als eine Nachricht. Der Agent weiß, welches Element das ist und wo sein Stil steht. Unter der Antwort sehen Sie jede Stelle vorher und nachher, und ein Knopf macht alles rückgängig.

![Zwei Stellen einer Seite, zu jeder ein paar Worte; der Agent ändert den Code, und jede Stelle ist vorher und nachher zu sehen](docs/media/point.webp)

### Einmal zeigen, dann läuft es von selbst

Drücken Sie **Aufzeichnen** im Browser des Agenten und tun Sie etwas so, wie Sie es immer tun: anmelden, Monat wählen, Rechnung herunterladen. Die App schreibt es als Schritte in einfachen Worten auf, lässt Fehlklicks weg und nimmt das Passwort aus den „Geheimnissen“, statt es aufzuzeichnen. Von da an macht sie es selbst, ohne Modell: per Knopf, nach Zeitplan oder wenn ein Wächter es meldet. Vor einem Schritt, der bezahlt, sendet oder löscht, und wenn sich die Website geändert hat, fragt sie nach.

![Ein Download, einmal auf einer Website aufgezeichnet, seine Schritte in Worten, dann von der App wiederholt, mit der Rechnung im Projekt](docs/media/actions.webp)

### Recherche, die zuerst ihren Plan zeigt

Schalten Sie die Recherche ein und stellen Sie eine Frage, die Quellen braucht. Vor der Suche zeigt der Agent einen Rechercheplan: wie er die Frage verstanden hat, was er klären will und wo er sucht. Sie können starten, eine andere Tiefe wählen oder schreiben, was geändert werden soll. Danach stellt er mehrere Suchanfragen gleichzeitig – an die integrierten Dienste, an Ihr eigenes SearXNG oder eine kostenpflichtige API –, liest die Seiten als Text, hält Funde mit Zitaten fest, die die App mit der Seite abgleicht, und antwortet mit Verweisen auf das Gelesene.

![Eine Frage, der Rechercheplan, mehrere Suchanfragen gleichzeitig, gelesene Seiten und eine Antwort mit Quellen](docs/media/research.webp)

### Ein Gedächtnis, in das Sie hineinschauen können

Die Notizen des Agenten sind eine Seite, die Sie lesen und ändern können. Bei jeder steht, woher sie kommt, wie lange sie gilt und wie oft sie geholfen hat. Veraltetes kommt zu „Frühere“, und zwei Notizen, die sich widersprechen, stehen nebeneinander, damit Sie wählen. Unter einer Antwort nennt eine eingeklappte Zeile die Notizen, auf die sie sich wirklich stützt.

![Eine Antwort mit einer Zeile, die die zwei genutzten Notizen nennt, dann die Seite „Gedächtnis“: zwei widersprüchliche Notizen, eine davon gewählt, und die veralteten unter „Frühere“](docs/media/memory.webp)

### Jeder Unteragent hat einen eigenen Tab

Verteilen Sie Teile einer Aufgabe an Unteragenten. Jeder hat seinen eigenen Chat in einem eigenen Tab. Beobachten Sie, wie er liest und nachdenkt, während der Hauptagent wartet, oder lassen Sie ihn im Hintergrund arbeiten. Der Hauptagent sammelt die Ergebnisse. Sind Slots in llama.cpp aktiviert, nimmt der Unteragent einen freien Slot oder der Chat-Cache wird vorübergehend auf dem Serverlaufwerk gespeichert. Danach muss der Chat nicht erneut eingelesen werden.

Wenn ein Unteragent nicht weiterkommt, fragt er zuerst den Hauptagenten. Dieser antwortet aus dem Chat. Nur Fragen, die er nicht klären kann, gehen an Sie. Ein Unteragent kann auch ein Modell aus **Einstellungen → Andere Modelle** verwenden, etwa auf einem anderen Server oder bei einem anderen Anbieter, ebenfalls in einem eigenen Tab.

![Zwei Unteragenten bei der Prüfung: Einer fragt den Hauptagenten, der andere nutzt das Modell eines anderen Anbieters](docs/media/agents.webp)

### Chats schreiben einander

Zwei Projekte teilen sich einen Computer, und ein Chat kommt dem anderen gleich in die Quere. Sagen Sie ihm: „Bitte den Chat des Spiels, keine neuen Builds zu starten, ich aktualisiere den Grafiktreiber.“ Er schreibt dem Agenten dort und zeigt Ihnen die Antwort. Die Bitte steht in beiden Chats, bis Sie **Alles fertig** drücken, auch nach einem Neustart des Computers. Verlangen Sie vom wartenden Chat trotzdem einen Build, erinnert er Sie zuerst daran; ist der Treiber installiert, macht er von selbst weiter. Für den anderen Chat ist es die Bitte eines Agenten, nie Ihre Erlaubnis, und vor der ersten Nachricht werden Sie gefragt.

![Ein Chat bittet einen anderen, keine Builds zu starten, während der Grafiktreiber aktualisiert wird: die Antwort, eine Erinnerung und der Build, der nach „Alles fertig“ von selbst beginnt](docs/media/chats.webp)

### Abläufe: Zeichnen Sie Ihr Agententeam

Zeichnen Sie Blöcke für Planung, Programmierung und Prüfung. Jeder Block hat einen eigenen Systemprompt, eigene Werkzeuge (alle, nur lesende, ausgewählte oder keine), MCP und Unteragenten. In den erweiterten Einstellungen wählen Sie Modell und Anbieter, Schlussfolgerungstiefe, Temperatur und weitere Parameter, MCP-Server und Werkzeuge sowie die erlaubte Anzahl von Unteragenten. Verbinden Sie die Blöcke und beschreiben Sie in eigenen Worten, wann die Arbeit einer Verbindung folgt, etwa „die Tests schlagen fehl“ oder „das Layout hat sich geändert“. Der Block liest die Bedingung und wählt seinen Weg. Alternativ gibt es Vorlagen: immer, wenn sicher, wenn unsicher oder wenn etwas erwähnt wird. Der Hauptblock prüft die Abschlusskriterien und schickt die Arbeit zur nächsten Runde zurück, bis sie erfüllt sind. Dabei setzt er das Gespräch des Blocks fort oder startet es neu. Die Karte „Ziel“ legt die Abschlusskriterien, vorherige Prüfungen und die anschließenden Schritte fest: benachrichtigen, committen, pushen oder bereitstellen. Schlägt etwa ein Test fehl, geht seine Ausgabe an den gewählten Block.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Ein Ablauf mit einer Bedingung in eigenen Worten, einer Prüfung auf einem eigenen Modell und einem Durchlauf, der nach einer Nachbesserung fertig ist](docs/media/schemes.webp)

### Jeder Agent erhält nur, was er braucht

In einem Ablauf hat jeder Block eigene Werkzeuge, MCP-Server, ein eigenes Modell und eigene Berechtigungen. In diesem Beispiel hat der Recherche-Agent über den Server network Zugriff auf das Internet. Von den Werkzeugen des Servers steht ihm nur `http_request` zur Verfügung. Damit liest er die aktuelle Dokumentation des Dienstes. Der Programmier-Agent hat keinen Zugriff auf das Internet oder auf MCP. Ihm stehen nur die ihm zugewiesenen Dateiwerkzeuge zur Verfügung. Braucht er etwas aus dem Web, fragt er den Recherche-Agenten. Dieser sucht die Information und antwortet. Ebenso können Sie das Senden von Daten nach außen auf den Block beschränken, der prüft, ob das Senden sicher ist.

![Der Recherche-Agent hat Internetzugriff, der Programmier-Agent nicht. Der Programmier-Agent fragt, der Recherche-Agent liest die aktuelle Dokumentation und antwortet](docs/media/access.webp)

<sub>Für den Clip wird die Dokumentationsseite auf diesem Computer bereitgestellt. Die Anfrage läuft über den Server network, der mit der App geliefert wird.</sub>

### Webhooks: Den Agenten auf Abruf starten

Ein Webhook hat eine eigene Adresse und ein Token, einen Ordner und Anweisungen. Senden Sie ihm eine Nachricht und Dateien mit `curl`, aus der CI oder aus der Fehlerbehandlung eines Skripts. Der Agent beginnt dann mit der Arbeit. Danach kann die App committen und pushen, einen Befehl ausführen und Ihr Handy benachrichtigen. Genehmigungsanfragen während des Laufs erreichen Ihre Kanäle mit Antwortfunktion. Auf einem Server läuft `main.py --server` ohne Fenster. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Ein fehlgeschlagener Nachtlauf ruft den Webhook auf. Der Agent behebt den Fehler und fragt vor Änderung und Push über ntfy auf dem Handy nach](docs/media/automation.webp)

<sub>Das Handy wurde in den Clip eingeblendet. Es zeigt, was die App an einen lokalen ntfy-Server gesendet hat. Die Schaltflächen antworten über denselben Server, wie in der ntfy-App.</sub>

### Ein Server, der sich selbst repariert: Ein Webhook startet einen Ablauf

Ein Webhook kann statt eines einzelnen Agenten einen Ablauf starten. Um 3 Uhr morgens fällt der Parser auf Ihrem Server aus, und seine Fehlerbehandlung sendet das Protokoll an den Webhook. Der Ablauf übernimmt die Arbeit in seinem eigenen Ordner. Der Agent für die Korrektur findet die Ursache im Protokoll und korrigiert den Code. Der Hauptblock prüft die Korrektur, anschließend läuft der Parser zur Kontrolle. Schlägt die Kontrolle fehl, geht die Aufgabe mit der Ausgabe zurück an den Agenten für die Korrektur. Danach pusht der Ablauf die Korrektur, stellt den Parser wieder auf dem Server bereit und meldet Ihrem Handy, was ausgefallen ist und was er unternommen hat. Dafür muss niemand wach sein. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Ein Parser auf einem Server fällt aus und sendet sein Protokoll. Ein Ablauf korrigiert den Code, prüft die Korrektur, führt den Parser aus, pusht und stellt die Änderung bereit und benachrichtigt das Handy](docs/media/oncall.webp)

<sub>Das Serverterminal und das Handy wurden in den Clip eingeblendet. Zu sehen sind die tatsächliche Ausgabe des Parsers vor und nach der Korrektur sowie das, was die App an einen lokalen ntfy-Server gesendet hat.</sub>

### Es behält die Dinge für Sie im Auge

Geben Sie der App eine Seite, einen Feed, einen Ordner, einen Server oder einen Befehl und sagen Sie, wann es zählt: Der Preis fällt unter eine Grenze, etwas Neues erscheint, der Server schweigt. Gewöhnlicher Code schaut nach und vergleicht; ein Modell wird nur dort gefragt, wo Sie es möchten. Wenn es so weit ist, sagt die App es Ihnen, im Fenster oder auf dem Telefon, und der Agent kann den nächsten Schritt schon vorbereitet haben. Jeder Wächter führt ein Protokoll. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Ein Wächter für den Preis auf einer Seite, der Preis fällt unter die Grenze, und der Entwurf des Agenten liegt bereit](docs/media/watchers.webp)

### Lernen Sie etwas Neues

Schreiben Sie, was Sie lernen möchten, etwa „Mathematik für die Prüfung“ oder „Gitarre von Grund auf“, und bis wann. Ein Modell stellt den Plan auf, ein anderes erklärt und beantwortet Ihre Fragen, ein drittes schreibt die Aufgaben, ein viertes löst sie, ohne die Antworten zu sehen; was dabei durchfällt, bekommen Sie nie zu sehen. Den Kurs selbst führt die App: Alles, was sich nachrechnen lässt, rechnet sie nach, sie merkt sich, was Sie verwechselt haben, und holt jede Sache zurück, bevor sie in Vergessenheit gerät.

Sie können schon etwas davon? Bis zu zehn kurze Aufgaben zeigen, wie viel, und der Plan beginnt dort, wo Sie stehen. Wie tief es geht, kurz oder gründlich, bestimmen Sie: für den ganzen Kurs oder für ein einzelnes Thema. Fügen Sie Ihr eigenes Lehrbuch hinzu, dann richten sich die Lektionen danach und nennen die Seite. Das alles geht mit einem eigenen Modell genauso gut wie mit einem in der Cloud.

Einige Kurse, an denen das schon erprobt ist, und was Sie darin tun:

- **Eine Sprache:** „Englisch für die Reise: Hotel, Café, Straße“. Sie bringen ein Gespräch an der Rezeption in die richtige Reihenfolge, bauen Sätze aus Bausteinen und schreiben, was Sie selbst sagen würden; die Erklärungen bleiben in Ihrer Sprache.
- **Eine Programmiersprache:** „Kleine Programme in Python“, „JavaScript für eine Webseite“. Sie sagen, was ein Programm ausgibt, ergänzen, was fehlt, ordnen seine Zeilen und schreiben ein eigenes.
- **Cyberabwehr:** „Von Grund auf: wie eingebrochen wird und wie man sich davor schützt“. Sie finden, was eine Phishing-Mail verrät, und wählen, was sicher ist; danach Links, Passwörter, Zwei-Faktor-Anmeldung und die ersten Schritte nach einem Einbruch.
- **Ein Vorstellungsgespräch:** „Vorbereitung auf ein Gespräch als Tester“. Sie finden den falschen Schritt in einem Testfall, schreiben einen Fehlerbericht und unterscheiden die Arten des Testens.
- **Schule und Hobbys:** Chemie der 8. Klasse, die Hauptstädte Europas, gute Fotos mit dem Handy, Gitarre von Grund auf.

![Ein Ziel wird eingegeben, der Plan nach Wochen, ein Satz mit einem Fehler, der erklärt wird, und eine Frage an den Lehrer](docs/media/learning.webp)

### Schlüssel bekommt das Modell nicht zu sehen

Sperren Sie `.env` einmal, und kein Cloud-Modell sieht, was darin steht, mit welchem Werkzeug oder Befehl es das auch versucht; Ihr eigenes nur, wenn Sie es erlauben. Einen Schlüssel aus Ihrem Code kann der Agent trotzdem dorthin verschieben: Eine Karte zeigt die Zeile, die er hinzufügen möchte, der Rest der Datei bleibt gesperrt, und ohne Ihr Ja wird nichts geschrieben. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Ein Schlüssel zieht aus dem Code in eine gesperrte .env um: die Karte mit der neuen Zeile, dann der Code, der ihn von dort liest](docs/media/envline.webp)

### Anders entschieden? Die ganze Runde rückgängig machen

Für jede Runde werden Kopien der betroffenen Dateien aufbewahrt. Sehen Sie sich die Änderungen an und stellen Sie mit zwei Klicks den vorherigen Stand wieder her. Spätere Runden werden ebenfalls rückgängig gemacht. Der Agent erfährt, dass die Dateien wiederhergestellt wurden.

![Dateien einer Runde, ein Diff und die rückgängig gemachte Runde](docs/media/undo.webp)

### Oder schließen Sie das Auge bei einem einzigen Auftrag

Unter jeder Antwort, die Dateien geändert hat, steht Ihr Auftrag mit einem Auge. Schließen Sie es, und die Zeilen dieses Auftrags verschwinden aus dem Code, während alles bleibt, was Sie seitdem gewünscht haben. Öffnen Sie es, und sie sind wieder da. Beides braucht weder ein Modell noch Git, und was Sie selbst in einem Editor geändert haben, bleibt unberührt.

Ein alter Auftrag lässt sich auch anders formulieren: Der Agent ändert nur, was dieser Auftrag gemacht hat, und nichts danach geht verloren. Wenn spätere Aufträge darauf aufbauen, weil sie etwa eine damals ergänzte Funktion nutzen, sagt die App, welche und warum, und Sie wählen: Der Agent nimmt nur diesen heraus, oder sie gehen zusammen.

![Drei Aufträge zu einer Seite. Der zweite wird ausgeschaltet, und nur seine Zeile verschwindet von der Seite; er kommt zurück und wird dann anders formuliert](docs/media/layers.webp)

### Alle Änderungen im Blick

Sehen Sie zeilenweise, welche Dateien sich in einer Runde gegenüber dem Chatbeginn oder Git geändert haben. Genehmigen Sie Änderungen einzeln, nach Abschnitten oder für die gesamte Sitzung. Bilder stehen nebeneinander, vorher und nachher, und eine `.csv` ist eine Tabelle mit markierten geänderten Zellen.

![Die Änderungen der Sitzung und das Diff einer Datei](docs/media/changes.png)

### Wofür ging die Zeit drauf?

Die Zeitleiste des Durchlaufs sagt es zuerst in Worten: worauf der Durchlauf am längsten wartete und welcher Schritt am meisten Zeit nahm. Dann listet sie die Schritte des Durchlaufs auf, jeden mit seiner Dauer und seiner Stelle in der Zeit; kurze Schritte und Unteragenten öffnen sich per Klick. Die ausführliche Ansicht, die Sie in den Einstellungen wählen, zeigt mehr Zahlen: einen Streifen für den Agenten und für jeden Unteragenten, Vergrößern bis zum einzelnen Schritt und den Servercache für jeden von ihnen.

![Zeitleiste des Durchlaufs: das längste Warten in Worten, die Anteile der Zeit und die Schritte des Durchlaufs, jeder an seiner Stelle in der Zeit](docs/media/timeline.png)

### Aussehen nach Wunsch

Wechseln Sie Themes mit einem Klick und beobachten Sie den Chat hinter den Einstellungen. Fügen Sie eine eigene SVG-, GIF- oder WebP-Animation für die Zeit hinzu, in der das Modell nachdenkt oder ein Werkzeug läuft.

![Mehrere Themes im Wechsel, gefolgt von einer eigenen Animation fürs Nachdenken](docs/media/customize.webp)

### In Ihrer Sprache

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt und 中文.

![Die Oberfläche nacheinander in allen fünfzehn Sprachen](docs/media/languages.webp)

### Keine verirrten chinesischen Zeichen in Antworten

Ein kleines Modell schreibt auf Deutsch, Englisch oder Ukrainisch und streut plötzlich ein chinesisches Wort, ein kyrillisches oder ein breites Komma ein. Schalten Sie **Einstellungen → Generierung → Verirrte fremde Schriftzeichen aus Antworten entfernen** ein und wählen Sie „Entfernen“: Die Antwort wird direkt vor so einem Wort abgeschnitten, und das Modell schreibt von dort weiter. So landet das Wort weder im Chat noch in dessen Verlauf. Die Schriften, in denen Sie schreiben, bleiben, ebenso Zitate, Übersetzungen und Code. Ein Befehl oder Dateiname mit einem Buchstaben, der dem richtigen nur ähnlich sieht (`соnfig.py` mit kyrillischem „о“), wird einmal zurückgehalten.

![In einer englischen Antwort steht ein chinesisches Wort; nach einem Schalter in den Einstellungen kommt dieselbe Antwort ohne es](docs/media/letters.webp)

<a name="download"></a>
## Herunterladen

Eine Zeile im Terminal holt von der **[Releases-Seite](https://github.com/NjProVk/workroom-agent/releases/latest)** die Datei für Ihr System, prüft sie und installiert sie für Ihr Benutzerkonto. Später noch einmal eingegeben, bringt sie die neuere Version.

Windows, in der PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS und Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Mit Python 3.11 oder neuer, über [uv](https://docs.astral.sh/uv/) oder pipx. Danach öffnet `workroom-agent` das Fenster und `workroom` dieselben Chats im Terminal:

```sh
uv tool install workroom
```

In einem Container. Von Ihrem Rechner hat der Agent dann nur den Ordner, den Sie ihm geben ([mehr dazu](docs/GUIDE.de.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Oder nehmen Sie eine fertige Datei. Python und alles Nötige sind enthalten:

| System | Datei | Anleitung |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Installation für Ihr Benutzerkonto ohne Administratorrechte. Eintrag im Startmenü, der Befehl `workroom` in Ihren Terminals und Updates über die bestehende Installation. |
| Windows, ohne Installation | `WorkroomAgent-<version>-windows-x64-portable.zip` | An einem beliebigen Ort entpacken und `Workroom Agent.exe` starten. |
| macOS 13+ (Apple Silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | *Workroom Agent* in den Ordner „Programme“ ziehen. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. Die App steht dann im Menü und `workroom` im Terminal bereit. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Mit `chmod +x` ausführbar machen und starten. |
| Linux x64, Ordner | `WorkroomAgent-<version>-linux-x64.tar.xz` | Entpacken und `./workroom-agent` starten. `./install-desktop-entry.sh` fügt die App zum Menü und `workroom` zum Terminal hinzu. |
| Beliebiges System, kleines Paket | `WorkroomAgent-<version>-source.zip` | Etwa 7 MB. Benötigt Python 3.11+. Entpacken, dann im Ordner `app/` des Archivs erst `setup`, dann `start` ausführen. |

Die Datei `SHA256SUMS.txt` neben den Paketen enthält alle Prüfsummen. Die Pakete sind noch nicht signiert. Windows kann *Der Computer wurde durch Windows geschützt* anzeigen (**Weitere Informationen → Trotzdem ausführen**). Unter macOS klicken Sie beim ersten Start mit der rechten Maustaste auf die App und wählen **Öffnen**.

Jede Datei trägt außerdem GitHubs Herkunftsnachweis: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` bestätigt, dass sie aus diesem Repository von seinem Release-Workflow gebaut wurde.

Den Befehl `workroom` für Ihr Terminal bringen diese Zeilen, der Windows-Installer und das `.deb` mit; bei jeder anderen Datei drücken Sie **Einstellungen → Über die App → Zum Terminal hinzufügen**.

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
<summary><b>Im Terminal, ohne das Fenster</b></summary>

`setup` fügt Ihren Terminals den Befehl `workroom` hinzu. Beim ersten Mal fragt er, mit welchem Modell Sie arbeiten möchten; danach arbeitet er in dem Ordner, in dem Sie ihn eingeben:

```sh
workroom                            # ein neuer Chat in diesem Ordner
workroom "repariere den fehlgeschlagenen Test"# ... mit der ersten Nachricht
workroom continue                   # der letzte Chat dieses Ordners
workroom chats                      # alle; wer wartet, bekommt die Antwort direkt in der Liste
workroom run "..." --allow "npm *"  # eine Aufgabe für ein Skript, mit Exit-Code
workroom check                      # was mit Modell, Schlüssel, Ordner oder Netz nicht stimmt
workroom serve                      # das vollständige Fenster im Browser, von einem Server über SSH
workroom help
```

Für einen Server oder einen kleinen Rechner installieren Sie nur das Terminal: `./setup.sh --console` (`setup.bat --console`) braucht etwa 750 MB statt 1,6 GB, ohne das Fenster und ohne die Bibliotheken eines Desktops.

Die Engine hat auch eine eigene einfache Konsole, die kein Qt braucht und dort läuft, wo es für Qt keine Pakete gibt: `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` in den Windows-Paketen und `--cli` hinter dem Launcher in den Paketen für macOS und Linux. Sie hat eigene Einstellungen in `~/.agent_sim/config.ini`. All das steht im [Handbuch](docs/GUIDE.de.md#dieselben-chats-im-terminal).

</details>

<a name="all-features"></a>
## Alle Funktionen

<details>
<summary><b>Chats und Arbeitsbereiche</b></summary>

- Arbeitsbereiche mit Namen, einem oder mehreren Ordnern und ihren Chats in einer Baumansicht.
- Mehrere Chats gleichzeitig, jeweils mit eigenem Engine-Prozess, Berechtigungen, Speicher und MCP-Verbindungen. Die Liste sagt, was in jedem geschieht: Der Agent arbeitet, drei Unteragenten sind beschäftigt, der Chat wartet auf Ihre Antwort.
- Das Modell benennt einen neuen Chat selbst, in der ersten Zeile seiner ersten Antwort; ein Name von Ihnen bleibt immer.
- Zwei Chats nebeneinander, eine Übersicht für lange Chats, Lesezeichen, eigene Notizen und eine Suche mit Filtern über alle Chats.
- Nachrichten bearbeiten, löschen oder erneut senden. Von jeder Nachricht einen neuen Chat abzweigen. Antworten neu erstellen und frühere Varianten behalten.
- „Dazu fragen“: Markieren Sie Text in einer Antwort, um ihn in Ihrer nächsten Nachricht zu zitieren.
- Visualisierungen in Antworten mit Entwürfen, Schaubildern und kleinen Diagrammen in den Farben Ihres Designs und mit Schaltflächen, die eine Antwort ins Eingabefeld einfügen.
- Medien in Antworten: Ein Bild, ein GIF, ein Video oder eine Audiodatei, die der Agent per Pfad oder Link nennt, wird im Chat gezeigt und per Klick größer geöffnet. GIFs können bis zum Öffnen stillstehen; eine Datei aus dem Web wird nur geladen, wenn Sie es erlauben.
- Die Dateien des Projekts in einem Tab über dem Chat: links die Ordner, daneben die offene Datei, Suche nach einem Teil des Namens. Bilder, Töne, Videos, Tabellen (`.csv`) und NumPy-Arrays werden als das gezeigt, was sie sind, und ein geändertes Bild steht neben dem früheren.
- Code in einer Nachricht steht in einem eigenen Block mit nummerierten Zeilen: drei Backticks und ein Leerzeichen tippen oder Code einfügen. Eine begonnene Liste geht von selbst weiter.
- Chats, die auf Sie warten, stehen über der Liste, jeder mit seinem Anliegen; `F8` führt zum nächsten.
- Eine Nachricht wartet, solange Ihr Modellserver aus ist oder noch lädt, und geht von selbst ab, sobald er antwortet; den Server starten Sie direkt aus dem Chat.
- Dateipfade in Antworten sind anklickbar. Sie öffnen die Zeile in der Datei oder ihre Änderungen.
- Bilder und Dateien per Drag-and-drop oder Einfügen anhängen.
- Fragen zu allem auf dem Bildschirm: `Ctrl+Alt+S` in einem beliebigen Programm, dann ein Fenster oder ein Ausschnitt, und eine kleine Karte antwortet daneben. „Im Chat fortsetzen“ macht daraus einen Chat.
- Sitzungen aus der Engine-Konsole importieren. Chats als Markdown oder HTML exportieren.
- Gelöschte Chats bleiben im Papierkorb. Die Datenbank wird täglich kopiert.

</details>

<details>
<summary><b>Der Agent bei der Arbeit</b></summary>

- Berechtigungsmodi (vor Änderungen nachfragen, Änderungen annehmen, nur planen oder Vollzugriff) und Regeln zum Erlauben, Nachfragen und Verweigern.
- Weniger Rückfragen: Eine Art von Befehlen (`npm run build *`) erlauben Sie bis zum Ende des Chats oder dauerhaft in diesem Projekt direkt auf der Karte und nehmen es mit einem Klick zurück.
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
- Aufträge, die sich einzeln ausschalten lassen: Ein Auge unter der Antwort nimmt die Zeilen eines Auftrags aus den Dateien und bringt sie zurück, was auch immer danach kam. Ein alter Auftrag lässt sich umformulieren, und der Agent ändert nur dessen Zeilen.
- Gedächtnis: die Notizen des Agenten, gemeinsam für alle Chats und eigene für jedes Projekt; bei jeder steht, woher sie kommt, wie lange sie gilt und wie oft sie geholfen hat. Eine Zeile unter der Antwort nennt die genutzten; die Projektanweisungen stehen in `AGENTS.md`.
- Einmal zeigen: Zeichnen Sie im Browserbereich auf, was Sie auf einer Website tun, und die App macht es selbst wieder, ohne Modell, per Knopf, nach Zeitplan oder für einen Wächter. Passwörter werden nicht aufgezeichnet, und bevor sie bezahlt, sendet oder löscht, fragt sie nach.
- Wächter: Die App behält eine Seite, einen Feed, einen Wert, einen Ordner, einen Server oder einen Befehl im Auge und sagt Ihnen Bescheid oder gibt dem Agenten eine Aufgabe, wenn eintritt, worum Sie gebeten haben ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Chats schreiben einander: Der Agent des einen bittet einen anderen zu warten, fragt ihn etwas oder gibt weiter, was er gefunden hat. Vor der ersten Nachricht werden Sie gefragt, und eine Bitte zu warten übersteht einen Neustart des Computers.
- Lernen: ein Kurs für jedes Ziel. Die Modelle, die Sie wählen, stellen einen Plan auf, erklären und schreiben die Aufgaben; die App findet heraus, was Sie schon können, prüft jede Aufgabe, bevor Sie sie sehen, hält das Tempo und holt zurück, was in Vergessenheit gerät. Jedes Thema lässt sich kurz oder gründlich durchgehen.
- Hilfe eines stärkeren Modells: Zeigen die Aufzeichnungen der App, dass das Modell des Chats feststeckt, bietet eine Karte an, ein anderes zu fragen, mit dem ungefähren Preis und genau dem Text, der hinausgeht.
- Ihre anderen Computer, Server und Telefone (Einstellungen → Geräte): Der Agent führt dort Befehle aus, überträgt Dateien, sieht einen für ihn geöffneten Bildschirm und benutzt dort Maus und Tastatur, und jeder Aufruf fragt nach und nennt auf der Karte genau die Geräte.
- Recherche: Der Agent stellt mehrere Suchanfragen gleichzeitig, liest die Seiten, hält Zitate in Notizen fest und verweist auf die gelesenen Quellen. Die App prüft die Zitate. Es gibt Profile für technische und wissenschaftliche Fragen, Nachrichten und weitere Themen, integrierte Suchdienste (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) und eigene Dienste wie Ihre SearXNG-Instanz oder eine kostenpflichtige API. Vor der ersten Suche zeigt der Agent einen Rechercheplan – wie er die Frage verstanden hat und was er klären will – und wartet auf Ihre Antwort.
- Fremde Schriften werden schon beim Streamen aus Antworten genommen: ein chinesisches oder kyrillisches Wort, das ein lokales Modell in eine andere Sprache einstreut. Ein Aufruf, dessen Dateiname oder Befehl ähnlich aussehende Buchstaben eines anderen Alphabets enthält, wird einmal zurückgehalten.
- Eine Aufgabenwarteschlange, die der Agent nacheinander abarbeitet, mit Übersicht, und ein Board der Chats nach dem, was sie gerade tun.
- Die eigene Prüfung des Projekts (Linter, Tests, Build) am Ende eines Zugs; Fehlgeschlagenes geht an den Agenten zurück.
- Eine Zeile unter der Antwort: was nach der letzten Änderung geprüft wurde, was fehlschlug und was nicht getan wurde, nach den Aufzeichnungen der App selbst, ohne ein Modell zu fragen.
- Eine Projektbibliothek: PDF, Word, Markdown und Webseiten, die der Agent durchsucht und zitiert.
- Websites, die JavaScript brauchen, werden über ein verborgenes Chrome gelesen; jede Anfrage der Seite wird wie die des Agenten selbst geprüft.
- Eine Seite fürs Telefon in Ihrem Netz.
- Geplante Aufgaben und Desktop-Benachrichtigungen.
- Der Computer bleibt wach, solange ein Agent arbeitet, und kann danach von selbst in den Ruhezustand gehen oder sich ausschalten.

</details>

<details>
<summary><b>Was Ihres bleibt</b></summary>

- Sperren: Dateien, Ordner, Muster und ganze Projekte, die für KI-Modelle gesperrt sind. Ihr Inhalt wird aus jeder Anfrage herausgeschnitten, unmittelbar bevor sie hinausgeht; eigenen Modellen können Sie das Lesen erlauben ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Geheimnisse mit Namen: Ein Passwort oder Token wird einmal hinterlegt, und das Modell sieht an seiner Stelle `[[SECRET:name]]`. Der Wert wird erst eingesetzt, wenn ein Werkzeug läuft, nach einer Rückfrage, die das Geheimnis und sein Ziel nennt.
- Der Agent kann eine Zeile zu einer gesperrten `.env` hinzufügen, ohne die Datei zu sehen.
- Schlüssel und Passwörter, auf die der Agent stößt, bleiben vor Modellen außerhalb Ihres Computers verborgen, auch ohne Namen.
- Ein Commit oder Push, der einen Schlüssel mitnehmen würde, fragt zuerst; die Karte zeigt Dateien und Zeilen.
- Ein MCP-Werkzeug, das sein Server geändert hat, seit Sie es zuerst gesehen haben, wird zurückgehalten, bis Sie sich die Änderung angesehen haben.
- Die Zweierregel: Ein Chat, der fremde Inhalte gelesen und private Daten berührt hat, fragt, bevor er etwas nach außen sendet.
- Sicherheitsprogramme: Grenzen für genehmigte Sicherheitstests, mit Zielen, Tempo und einem Protokoll jeder Anfrage ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: Ein Schild bei jedem Anbieter sagt, was er mit Ihren Anfragen macht, und ein Schalter lässt nur die übrig, die nichts speichern.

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
- Gespeicherte Verbindungen: ein Modell auf Ihrem Rechner und eine Cloud nebeneinander, ein Klick dazwischen, und jeder Chat behält seine.
- Modellserver, die die App startet (Einstellungen → Modellserver): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM oder ein eigener Befehl, mit fertigen Einstellungen. Programm und Modelle werden auf diesem Computer gefunden, die Bilddatei eines Modells kommt mit, und der Server wird beobachtet, bis er antwortet.
- Die Planungsanfrage wiederholt die Arbeitsanfrage, damit beide denselben Servercache nutzen.
- Der Verlauf behält jede Nachricht so, wie der Server sie gelesen hat, mit Plan und Arbeitsnotizen, sodass die nächste Anfrage mit der letzten beginnt. Server, die ihren Cache nur dort halten, wo eine Anfrage endete (Strata, llama.cpp mit hybriden Modellen), lesen nur das Neue.
- Der Berechtigungsmodus und die genehmigungspflichtigen Werkzeuge werden mit Ihrer Nachricht übermittelt. Verzögert geladene Werkzeuge laufen über ein festes Werkzeug, damit sich die Werkzeugliste nicht ändert.
- llama.cpp-Slots: Jeder Chat behält seinen Slot, und Unteragenten nehmen freie Slots. Mit `--slot-save-path` wird der Chat-Cache auf dem Serverlaufwerk gespeichert, solange der Slot anderweitig belegt ist, und danach wieder geladen.
- Die Kontextanzeige nutzt die Angaben des Servers. Der Kontext kann automatisch komprimiert werden. Wenn ein Modell nicht mehr antwortet, beendet die App das Warten. Nach einem Netzwerkabbruch versucht sie die Runde erneut, bei Bedarf mit einem Ersatzmodell.
- Steuerbares Komprimieren: Ihre feste Vorgabe, was eine Zusammenfassung behält, angeheftete Nachrichten, die wörtlich bleiben, und die ersetzten Nachrichten vollständig im Ordner des Chats, wo der Agent sie nachschlagen kann. Die Zusammenfassung selbst entsteht in der eigenen zwischengespeicherten Anfrage des Chats.
- Statistik über alle Chats mit Token, Zeit und Cache-Nutzung nach Tag und Modell sowie den längsten Runden.

</details>

<details>
<summary><b>Oberfläche</b></summary>

- 15 Sprachen, für Arabisch und Urdu wird das ganze Fenster gespiegelt; helle, dunkle und eigene Themes. Fügen Sie JSON ein, das eine KI anhand der integrierten Formatbeschreibung erstellt hat.
- Barrierefreiheit: Skalierung der Oberfläche und Textgröße, leichter lesbare Schriften, hoher Kontrast, Farben bei Farbenblindheit, eine Anordnung für Linkshänder, Tasten für eine Hand, Screenreader ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Eigene Symbole, Logos und Animationen (SVG, GIF, WebP oder PNG beim Nachdenken oder während ein Werkzeug läuft).
- Erweiterungen: kleine isolierte Blöcke mit einem Tab, einem Bereich oder einer Zeile unter dem Eingabefeld ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Spracheingabe über Ihren eigenen Spracherkennungsserver (whisper.cpp oder OpenAI-kompatibel).
- Antworten vorlesen lassen, mit den Stimmen des Systems oder einem eigenen Sprachserver; Code, Links und Tabellen werden übersprungen.
- Tastenkürzel für alle Aktionen, eine Befehlspalette und ein Symbol im Infobereich.
- Eigene Tasten: jeder Befehl der Palette, eine Einstellung, ein Chat, ein Ordner, ein Link, ein Ablauf, eine geplante Aufgabe oder ein eigener Text. Eine belegte Taste sagt, wodurch sie belegt ist, und bietet freie in der Nähe an.

Jede Funktion, die das Verhalten des Agenten ändert, lässt sich in den Einstellungen abschalten.

</details>

<a name="faq"></a>
## FAQ

**Welche Modelle funktionieren?** Alle mit einer OpenAI-kompatiblen API. Die App ist auf `llama-server` von llama.cpp und dessen Prompt-Cache, Slots und Tokenzählung abgestimmt. Ollama, OpenRouter und andere kompatible Server funktionieren ebenfalls. Am besten eignen sich Modelle, die Werkzeuge gut aufrufen können, weil der Agent damit Dateien ändert und Befehle ausführt.

**Wohin gelangt mein Code?** Nur an den konfigurierten Modellserver. Mit lokalem llama.cpp bleiben die Daten auf Ihrem Rechner.

**Warum ist die Engine separat?** Die Engine (`agent_sim/` in diesem Repository) läuft auch selbstständig als Konsolenagent (`--cli`). Die Desktop-App startet einen Engine-Prozess pro Chat und lässt die Engine-Konfiguration unverändert.

**Wo liegen meine Daten?** Im Datenordner der App, den Sie über **Einstellungen → Über die App** öffnen. Dort liegen Chats in SQLite, Einstellungen, das Notizbuch und Anhänge. Der API-Schlüssel wird von Windows DPAPI oder dem Systemschlüsselbund unter Linux geschützt. `scripts/recover_chats.py` sucht in einer Kopie des Ordners nach aus der Datenbank gelöschten Chats.

**Was ist mit macOS?** Ja, ab Version 13, mit Apple Silicon und mit Intel: Die App kommt wie jede andere in den Ordner „Programme“, und eine Kopie des Quellcodes läuft mit `./setup.sh` und `./start.sh`. Jede Version wird vor dem Erscheinen auf beiden Arten von Mac installiert und geöffnet, auf den Rechnern von GitHub. Länger gearbeitet hat dort noch niemand damit. Erfahrungsberichte sind willkommen.

**Kann ich dem Agenten am Handy antworten?** Ja. Wenn Sie Telegram, ntfy, Matrix oder Zulip unter „Einstellungen → Benachrichtigungen“ eingerichtet haben, erhalten Sie dort Genehmigungsanfragen und Fragen des Agenten und können darauf antworten. Ein Telefon in Ihrem Netz kann auch eine eigene Seite öffnen (Einstellungen → Telefon): die Chats, Bestätigungen, eine Nachricht an den Agenten und die geänderten Dateien; Zugang über einen Code, den der Computer anzeigt.

**Wurde die App mit echten Modellen getestet?** Ja, zweimal im Dezember 2026, unter Windows, jedes Mal mit 23 Szenarien: vom einfachen Chat bis zu Programmieraufgaben mit Genehmigungen, Unteragenten, MCP-Servern, Abläufen und Recherche. Zuerst mit einem lokalen Qwen4 35B-A3B (Q6, über Strata auf einer GPU): Abgestürzt ist nichts, aber der Lauf hat 13 Fehler gefunden. Danach mit DeepSeek V4.1 Flash in der Cloud, über OpenRouter, zusätzlich mit einem Webhook und dem eingebauten Browser: noch vier. Alle sind behoben, und danach lief der ganze zweite Satz mit dem korrigierten Code durch; geprüft wurde das Ergebnis auf der Festplatte, nicht das, was das Modell sagte. Dieser letzte Durchgang hat 0,09 $ gekostet. Noch nicht mit einem Modell ausprobiert: Linux (dort laufen die automatischen Tests), macOS, Benachrichtigungskanäle, die Handy-Seite und Sprache. Der Autor arbeitet jeden Tag mit Workroom Agent, mit lokalen und mit Cloud-Modellen.

## Bekannte Einschränkungen

- Das Speichern des Chat-Caches erfordert llama.cpp mit `--slot-save-path`. Bei langen Gesprächen belegen die Dateien mehrere hundert MB bis mehrere GB.
- Dateiansichten und Diffs sind schreibgeschützt. Änderungen nimmt der Agent vor.
- Ein Ablauf führt jeweils einen Block aus. Parallele Zweige sind noch nicht verfügbar.
- Auf dem Mac wird jede Version automatisch installiert und geöffnet, aber länger gearbeitet hat dort noch niemand damit.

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
