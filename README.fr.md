<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Une application de bureau pour les agents IA qui tournent sur votre propre GPU.**

Un agent de code pour modèles locaux et API cloud, de la simple discussion aux schémas à plusieurs agents.<br>
Il lit votre code, le modifie avec votre autorisation et exécute les commandes.<br>
Il garde le cache de prompt chaud, pour que les longues discussions restent rapides sur votre GPU et peu coûteuses dans le cloud.

**Préréglages prêts à l’emploi :** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — ou toute adresse OpenAI-compatible.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · **Français** · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Télécharger](#download) · [Ce qu’il fait](#what-it-does) · [Voir en action](#see-it-work) · [Toutes les fonctions](#all-features) · [FAQ](#faq)

</div>

<br>

![Un message : l’agent planifie, modifie avec autorisation, lance les tests et rend compte du résultat](docs/media/hero.webp)

<sub>Un message : un plan fondé sur le véritable code, une liste de tâches, une modification autorisée pour la session, chaque commande affichée avant son exécution, des tests réussis et un onglet par modification. La séquence a été enregistrée dans l’application. Seules les réponses du modèle sont préparées à l’avance pour garder la vidéo courte ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Ce qu’il fait

- **Local.** Les conversations, les réglages et les clés d’API restent sur votre disque. L’app ne se connecte qu’au serveur de modèle que vous choisissez (llama.cpp, Ollama, Strata ou toute API compatible OpenAI) et aux services que vous activez vous-même, comme les notifications. Si vous demandez un modèle à vous, l’application télécharge aussi un moteur depuis GitHub et un modèle depuis Hugging Face, et seulement après votre clic sur le bouton qui indique leur taille.
- **Rapide sur un seul GPU.** Les agents obligent souvent le serveur de modèles à relire toute la conversation. Workroom Agent garde le début du prompt identique d’une requête à l’autre : l’étape de planification le partage, la liste des outils ne change pas et l’historique garde chaque message tel que le serveur l’a lu. llama.cpp et Strata réutilisent leur cache, et chaque réponse indique combien de tokens en viennent.
- **99 % depuis le cache, mesuré sur OpenRouter.** Vérifié le 16 décembre 2026 : sur 617 millions de tokens d’entrée envoyés en une journée, 611 millions sont venus du cache et seulement 6,13 millions ont été relus. La raison est la même qu’avec les modèles locaux : l’historique garde chaque message tel que le fournisseur l’a lu, et le prompt système ne change pas. De plus, chaque discussion envoie à OpenRouter son propre `session_id`, qui garde la discussion chez le fournisseur qui détient son cache. Claude, et Qwen servi par Alibaba, ne mettent en cache que si la requête le demande ; l’application le demande d’elle-même.
- **99,4 % depuis le cache, aussi sur l’API propre d’Anthropic.** Mesuré avec Claude Fable 5.2 pendant une heure de travail le 15 décembre 2026 : sur 32,6 millions de tokens d’entrée, 32,4 millions (99,4 %) ont été lus depuis le cache, 0,2 million (0,6 %) étaient nouveaux et y ont été écrits pour la requête suivante, et seulement 118 tokens (0,0004 %) ont été lus sans le cache. L’application place la marque de cache de Claude à la fin de chaque requête : la suivante y trouve tout ce qui précède.
- **Validations et annulation.** Les modifications et les commandes peuvent attendre votre accord. Vous pouvez relire les changements bloc par bloc, annuler un tour entier (y compris ce que ses commandes ont modifié) ou désactiver une seule demande en gardant tout ce que vous avez demandé ensuite. Des règles par outil disent ce qui est autorisé, ce qui est demandé et ce qui est refusé.
- **Dans une fenêtre ou dans un terminal.** `workroom` ouvre les mêmes discussions dans votre terminal, y compris par SSH, et `workroom run` accomplit une seule tâche pour un script. Une discussion commencée dans l’un se poursuit dans l’autre.
- **Fermé veut dire fermé.** Fichiers, dossiers et projets entiers peuvent être fermés aux modèles d’IA. Un mot de passe ou un jeton a un nom, et le modèle voit le nom, jamais la valeur ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **Vos autres ordinateurs aussi, écran compris.** Un serveur par SSH, un portable après comparaison de six chiffres, un téléphone : l’agent exécute des commandes sur l’un d’eux ou sur tout un groupe à la fois et transfère des fichiers. Ouvrez-lui l’écran d’un ordinateur : il le voit et y utilise la souris et le clavier, pendant qu’un panneau avec un bouton d’arrêt reste affiché là-bas.
- **Personnalisable.** Thèmes, icônes, extensions avec leurs propres onglets et panneaux, et hooks avant et après les appels d’outils. L’interface est traduite en 15 langues.
- **Notifications.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, e-mail, Lark, Feishu, Mattermost ou un webhook. Vous pouvez répondre aux validations et aux questions depuis ntfy, Matrix, Zulip, Telegram ou votre propre serveur. Ajouter un service tient en un fichier Python.
- **Automatisation.** Les webhooks lancent l’agent depuis une CI, cron ou n’importe quel script. Les schémas relient plusieurs agents en un seul flux, par exemple un développeur et un relecteur sur un autre modèle. Un webhook peut lancer un schéma complet qui transforme le rapport d’erreur d’un serveur en une correction relue, vérifiée, poussée et déployée pendant que vous dormez. Les veilleurs vous préviennent quand une page, un dossier ou un serveur change, et ce que vous avez montré une fois dans le navigateur est refait sans modèle. `--server` fait tout tourner sans fenêtre.

<a name="see-it-work"></a>
## Voir en action

### Prêt en une demi-minute

Au premier lancement, choisissez la langue et l’apparence, le modèle et le dossier de travail. Pour le modèle, l’application en propose un adapté à votre ordinateur, le télécharge et le démarre d’un seul bouton. Ou elle détecte llama.cpp, Strata, Ollama, LM Studio, vLLM ou Jan qui y tournent déjà. Ou elle utilise un service dans le cloud (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral et d’autres) avec votre clé, qu’elle vérifie avant de l’enregistrer.

![Premier lancement : la langue, la taille, un modèle choisi pour cet ordinateur, le serveur qui y est détecté et la première tâche](docs/media/setup.webp)

### Votre serveur de modèles, lancé par l’application

Choisissez le moteur et un réglage prêt : une discussion avec tout le contexte, plusieurs discussions et sous-agents, peu de mémoire vidéo ou le processeur seul. L’application trouve le programme, liste les modèles déjà présents sur votre ordinateur (ceux de Strata, ceux d’Ollama, les fichiers GGUF de LM Studio, de Hugging Face et de vos dossiers, chacun avec son fichier de vision) et écrit la commande qu’elle lancera. Elle démarre le serveur, attend qu’il réponde et l’arrête à la fermeture de l’application.

![Un serveur de modèles : un réglage prêt, un modèle de cet ordinateur, son nom dans Strata, démarré](docs/media/servers.webp)

### Votre modèle et le cloud, à un clic l’un de l’autre

Enregistrez chaque connexion sous un nom : le modèle de votre ordinateur, OpenRouter, Claude. Un clic fait passer l’application à une autre. Ou prenez un modèle d’une autre connexion pour une seule discussion : le menu dit quelle part de cette discussion il devra d’abord lire, et les autres discussions gardent le leur. Chaque connexion retient son modèle, la taille du contexte et les réglages de génération, et une clé ne va qu’à son propre serveur.

![Trois connexions enregistrées, changées d’un clic ; puis un modèle du cloud pour une seule discussion, les autres gardant le leur](docs/media/connections.webp)

### Une console partagée avec l’agent

Chaque discussion a son propre shell (PowerShell sous Windows, bash sous Linux), même avant le premier message d’une nouvelle discussion. Exécutez une commande et l’agent la verra avec votre prochain message. Il lance ses commandes dans le même shell et vous les voyez en direct.

![Vous lancez une commande et l’agent poursuit dans la même console](docs/media/console.webp)

### Les mêmes discussions dans votre terminal

Tapez `workroom` dans le dossier d’un projet, ou `workroom "ce que vous voulez"`. C’est la même application sans sa fenêtre : les mêmes discussions, modèles, outils, autorisations et la même mémoire. Une discussion commencée dans un terminal figure aussi dans la fenêtre, et ce que vous écrivez dans l’un apparaît aussitôt dans l’autre. L’agent demande avant de modifier quoi que ce soit, et seul un chiffre répond : les mots que vous tapez à ce moment-là n’autorisent pas une commande par accident.

`/` ouvre les commandes. Quelques mots en trouvent une d’après ce qu’elle fait, ou un réglage : ils y sont tous, et celui que vous changez dans le terminal change aussi dans la fenêtre.

Par SSH, c’est pareil. Si la liaison se coupe au milieu d’une tâche, l’agent continue, et `workroom continue` vous ramène à lui. `workroom serve` affiche la fenêtre complète d’un serveur dans votre navigateur, et `workroom run "..."` accomplit une tâche pour un script : la réponse part sur stdout, et le code de sortie dit comment elle s’est terminée.

![Une demande tapée après la commande workroom ; l’agent lit, modifie, demande avant de lancer les tests et répond. Puis la même discussion dans la fenêtre, et un message écrit là qui apparaît dans le terminal](docs/media/terminal.webp)

### Posez une question sur tout ce qui est à l’écran

Appuyez sur `Ctrl+Alt+S` dans n’importe quel programme. L’écran s’assombrit un peu : cliquez sur une fenêtre ou entourez une partie de l’écran, posez votre question, et la réponse s’écrit sur une petite carte à côté. **Continuer dans la discussion** en fait une discussion. L’écran n’est regardé qu’à ce moment-là, et avant qu’une image parte pour la première fois vers un serveur, la carte demande.

![Un message d’erreur choisi d’un clic sur l’écran assombri, une question sur la carte à côté, la réponse au même endroit, et la même conversation ouverte dans l’application](docs/media/screen.webp)

### Travaille aussi sur vos autres ordinateurs, écran compris

Ajoutez un serveur par SSH, ou l’ordinateur portable de la pièce d’à côté : une commande dessus, six chiffres à comparer. L’agent y exécute alors des commandes, sur un ordinateur ou sur tout un groupe à la fois, et transfère des fichiers dans les deux sens. Ouvrez-lui l’écran d’un appareil : il voit cet écran et y utilise la souris et le clavier, comme il sait le faire sur cet ordinateur. Il lit ce qu’affiche un programme et appuie sur le bouton qu’aucune commande ne peut presser. Cela marche aussi par SSH : il suffit de Python sur cet ordinateur. Windows et Linux avec X11 fonctionnent entièrement. Pour Wayland (regarder seulement, avec `grim` installé) et pour le Mac, c’est écrit, mais pas encore essayé sur un vrai ordinateur.

- **Fermé tant que vous ne l’ouvrez pas**, appareil par appareil : regarder seulement, ou contrôler aussi. La carte qui demande montre sur l’image où la souris va cliquer, tant que vous n’en permettez pas plus.
- **La personne sur place passe d’abord.** Tant que l’agent regarde, un panneau s’affiche sur cet écran, avec un bouton qui arrête tout aussitôt ; tant que quelqu’un utilise la souris ou le clavier, l’agent attend.
- **Vous voyez ce qu’il voit.** L’image se trouve dans la réponse. Elle va au modèle de la discussion et reste dans la discussion sur votre ordinateur, pas sur l’autre.

![Un programme de factures ne s’ouvre pas sur un portable : l’agent regarde son écran, relance par une commande la base de données arrêtée et y appuie sur Retry](docs/media/devices.webp)

### L’agent dessine ce que les mots ne peuvent pas dire

Demandez des options et l’agent les dessine directement dans sa réponse, aux couleurs de votre thème. Il peut dessiner une maquette, un schéma ou un petit graphique, ou placer des variantes côte à côte. Un bouton dans le visuel insère votre choix dans la zone de saisie pour que vous puissiez l’envoyer. Le visuel s’exécute dans un environnement isolé, sans accès à l’application ni à Internet. Son code est accessible en un clic.

![Deux mises en page d’un tableau dans la réponse. Un clic sur l’une d’elles insère le choix dans la zone de saisie](docs/media/visuals.webp)

### Montrez ce qui doit changer

Ouvrez votre site dans le navigateur de l’agent, cliquez sur **Montrer**, puis sur ce que vous voulez changer : un bouton, un titre, un espacement. Dites ce qu’il faut changer à chaque endroit, sur une page ou sur plusieurs, et envoyez le tout en un seul message. L’agent sait de quel élément il s’agit et où son style est écrit. Sous la réponse, vous voyez chaque endroit avant et après, et un bouton remet tout en place.

![Deux endroits montrés sur une page, avec quelques mots pour chacun ; l’agent modifie le code, et chaque endroit est montré avant et après](docs/media/point.webp)

### Montrez-le une fois, il le refait

Cliquez sur **Enregistrer** dans le navigateur de l’agent et faites quelque chose comme d’habitude : connectez-vous, choisissez le mois, téléchargez la facture. L’application le note en étapes, avec des mots simples, laisse de côté les clics de travers et prend le mot de passe dans les « Secrets » au lieu de l’enregistrer. Ensuite, elle le fait seule, sans modèle : par un bouton, à heure fixe ou au signal d’un veilleur. Avant une étape qui paie, envoie ou supprime, et quand le site a changé, elle demande.

![Un téléchargement enregistré une fois sur un site, ses étapes en mots, puis refait par l’application, la facture étant dans le projet](docs/media/actions.webp)

### Une recherche qui montre d’abord son plan

Activez la recherche et posez une question qui demande des sources. Avant de chercher, l’agent affiche un plan : comment il a compris la question, ce qu’il va établir et où il cherchera. Vous pouvez lancer, choisir une autre profondeur ou écrire ce qu’il faut changer. Il envoie ensuite plusieurs requêtes à la fois, aux services intégrés, à votre propre SearXNG ou à une API payante, lit les pages sous forme de texte, note ses trouvailles avec des citations que l’application vérifie sur la page, puis répond en citant ce qu’il a lu.

![Une question, le plan de recherche, plusieurs requêtes à la fois, des pages lues et une réponse avec ses sources](docs/media/research.webp)

### Une mémoire que l’on peut ouvrir

Les notes de l’agent forment une page que vous pouvez lire et modifier. Chacune dit d’où elle vient, combien de temps elle vaut et combien de fois elle a servi. Ce qui est dépassé va dans « Anciennes », et deux notes qui se contredisent sont placées côte à côte pour que vous choisissiez. Sous une réponse, une ligne repliée nomme les notes sur lesquelles elle s’appuie vraiment.

![Une réponse avec une ligne qui nomme les deux notes utilisées, puis la page « Mémoire » : deux notes qui se contredisent, l’une choisie, et les notes dépassées dans « Anciennes »](docs/media/memory.webp)

### Un onglet par sous-agent

Confiez des parties d’une tâche à des sous-agents. Chacun a sa propre discussion dans son propre onglet. Vous pouvez le regarder lire et raisonner pendant que l’agent principal attend, ou le laisser travailler en arrière-plan. L’agent principal rassemble les résultats. Si les slots de llama.cpp sont activés, le sous-agent prend un slot libre ou le cache de la discussion est enregistré entre-temps sur le disque du serveur. La discussion n’a ainsi pas besoin d’être relue ensuite.

Un sous-agent bloqué interroge d’abord l’agent principal, qui répond à partir de la discussion. Seules les questions qu’il ne peut résoudre vous sont transmises. Un sous-agent peut aussi utiliser un modèle sélectionné dans **Paramètres → Autres modèles**, sur un autre serveur ou chez un autre fournisseur, toujours dans son propre onglet.

![Deux sous-agents vérifient le travail : l’un reçoit une réponse de l’agent principal, l’autre tourne sur le modèle d’un autre fournisseur](docs/media/agents.webp)

### Les discussions s’écrivent

Deux projets partagent un ordinateur, et une discussion va gêner l’autre. Dites-lui : « demande à la discussion du jeu de ne lancer aucune nouvelle compilation, je mets à jour le pilote graphique ». Elle écrit à l’agent de l’autre discussion et vous montre la réponse. La demande reste affichée dans les deux discussions jusqu’à ce que vous appuyiez sur **C’est prêt**, même après un redémarrage de l’ordinateur. Si vous demandez quand même une compilation à celle qui attend, elle vous rappelle d’abord la demande ; une fois le pilote en place, elle reprend d’elle-même. Pour l’autre discussion, c’est la demande d’un agent, jamais votre autorisation, et l’application vous consulte avant le premier message.

![Une discussion demande à une autre de ne lancer aucune compilation pendant la mise à jour du pilote graphique : la réponse, un rappel, puis la compilation qui démarre d’elle-même après « C’est prêt »](docs/media/chats.webp)

### Schémas : dessinez votre équipe d’agents

Dessinez des blocs pour la planification, le code ou la vérification. Chacun a son prompt système, ses outils (tous, en lecture seule, sélectionnés ou aucun), ses accès MCP et ses sous-agents. Dans les paramètres avancés, choisissez le modèle et le fournisseur, le raisonnement, la température et les autres paramètres, les serveurs et outils MCP ainsi que le nombre de sous-agents autorisés. Reliez les blocs et décrivez dans vos mots quand le travail doit suivre chaque lien (« les tests échouent », « la mise en page a changé »). Le bloc lit la condition et choisit sa route. Des modèles sont aussi disponibles : toujours, si sûr, si pas sûr ou si un élément est mentionné. Le bloc principal vérifie les critères de fin et renvoie le travail autant de fois que nécessaire. La discussion du bloc peut reprendre ou recommencer. La carte « Arrivée » sur le schéma définit les critères, les vérifications préalables et les actions qui suivent : notifier, créer un commit, pousser ou déployer. En cas d’échec d’une vérification, par exemple des tests, sa sortie est envoyée au bloc de votre choix.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Un schéma avec une condition écrite dans vos mots, un bloc de vérification sur son propre modèle et une exécution terminée après un retour](docs/media/schemes.webp)

### Chaque agent dispose uniquement de ce dont il a besoin

Dans un schéma, chaque bloc a ses propres outils, serveurs MCP, modèle et autorisations. Ici, l’agent de recherche accède à Internet via le serveur network. Il a accès à un seul outil de ce serveur, `http_request`, qui lui permet de lire la documentation à jour du service. L’agent de programmation n’a accès ni à Internet ni à MCP. Il peut uniquement utiliser les outils de gestion des fichiers qui lui ont été attribués. S’il a besoin d’une information sur le Web, il la demande à l’agent de recherche, qui la trouve et lui répond. De la même manière, vous pouvez réserver l’autorisation d’envoyer des données à l’extérieur au bloc qui vérifie que cet envoi est sûr.

![L’agent de recherche a accès à Internet et l’agent de programmation n’en a pas. L’agent de programmation pose une question, puis l’agent de recherche lit la documentation à jour et lui répond](docs/media/access.webp)

<sub>Pour la vidéo, la page de documentation est hébergée sur cet ordinateur. La requête passe par le serveur network fourni avec l’application.</sub>

### Webhooks : l’agent à la demande

Un webhook a sa propre adresse, son jeton, son dossier et ses consignes. Envoyez-lui un message et des fichiers via `curl`, la CI ou un gestionnaire d’erreurs de script, et l’agent se met au travail. Une fois la tâche terminée, l’application peut créer un commit et pousser les changements, lancer une commande et vous prévenir sur votre téléphone. Les demandes d’autorisation en cours d’exécution arrivent sur vos canaux bidirectionnels. Sur un serveur, `main.py --server` fonctionne sans fenêtre. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Un traitement nocturne en échec appelle le webhook. L’agent corrige le code et demande l’autorisation sur votre téléphone via ntfy avant de modifier et de pousser](docs/media/automation.webp)

<sub>Le téléphone est ajouté sur la vidéo. Il affiche ce que l’application a envoyé à un serveur ntfy local. Les boutons répondent par ce même serveur, comme dans l’application ntfy.</sub>

### Un serveur qui se répare tout seul : un webhook lance un schéma

Un webhook peut lancer un schéma au lieu d’un seul agent. À 3 heures du matin, le parseur de votre serveur tombe en panne et son gestionnaire d’erreurs envoie le journal au webhook. Le schéma prend le relais dans son propre dossier. L’agent chargé de la correction trouve la cause dans le journal et corrige le code. Le bloc principal relit la correction, puis le parseur est lancé pour la vérifier. Si la vérification échoue, la tâche est renvoyée à l’agent chargé de la correction avec la sortie du parseur. Ensuite, le schéma pousse la correction, redéploie le parseur sur le serveur et vous indique sur votre téléphone ce qui a échoué et ce qu’il a fait. Personne n’a besoin de rester éveillé. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![Le parseur d’un serveur tombe en panne et envoie son journal. Un schéma le corrige, relit la correction, lance le parseur, pousse et déploie les changements et envoie une notification sur le téléphone](docs/media/oncall.webp)

<sub>Le terminal du serveur et le téléphone sont incrustés dans la vidéo. Ils montrent la sortie réelle du parseur avant et après la correction, ainsi que ce que l’application a envoyé à un serveur ntfy local.</sub>

### Il garde un œil sur les choses pour vous

Donnez à l’application une page, un flux, un dossier, un serveur ou une commande, et dites quand c’est important : le prix passe sous un seuil, du nouveau apparaît, le serveur se tait. Du code ordinaire regarde et compare ; un modèle n’est interrogé que là où vous le voulez. Quand cela arrive, l’application vous le dit, dans la fenêtre ou sur votre téléphone, et l’agent peut avoir préparé la suite. Chaque veilleur tient un journal. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Un veilleur sur le prix d’une page, le prix passe sous le seuil, et le brouillon de l’agent est prêt](docs/media/watchers.webp)

### Apprenez quelque chose de nouveau

Écrivez ce que vous voulez apprendre, par exemple « les maths pour un examen » ou « la guitare depuis le début », et pour quelle date. Un modèle dresse le plan, un autre explique et répond à vos questions, un troisième écrit les exercices, un quatrième les résout sans voir les réponses ; ce qui ne passe pas ne vous parvient jamais. C’est l’application elle-même qui mène le cours : elle recalcule tout ce qui peut se calculer, se souvient de ce que vous avez confondu et fait revenir chaque chose avant qu’elle ne s’oublie.

Vous en savez déjà une partie ? Dix exercices courts au plus montrent combien, et le plan commence là où vous en êtes. C’est vous qui choisissez la profondeur, en bref ou à fond, pour tout le cours ou pour un seul sujet. Ajoutez votre propre manuel : les leçons le suivront en citant la page. Tout cela fonctionne aussi bien avec un modèle à vous qu’avec un modèle dans le cloud.

Quelques cours sur lesquels c’est déjà essayé, et ce que vous y faites :

- **Une langue :** « L’anglais pour un voyage : l’hôtel, le café, la route ». Vous remettez dans l’ordre une conversation à la réception, vous construisez des phrases à partir de morceaux et vous écrivez ce que vous diriez ; les explications restent dans votre langue.
- **Un langage de programmation :** « Petits programmes en Python », « JavaScript pour une page web ». Vous dites ce qu’affiche un programme, vous complétez ce qui manque, vous remettez ses lignes dans l’ordre et vous en écrivez un.
- **La cyberdéfense :** « À partir de zéro : comment on pirate et comment s’en protéger ». Vous trouvez ce qui trahit un message d’hameçonnage et choisissez ce qu’il est sûr de faire ; ensuite les liens, les mots de passe, la connexion à deux facteurs et les premiers gestes après un piratage.
- **Un entretien d’embauche :** « Se préparer à un entretien de testeur ». Vous trouvez l’étape fausse d’un cas de test, vous rédigez un rapport de bogue et vous distinguez les types de tests.
- **École et loisirs :** la chimie de quatrième, les capitales d’Europe, de belles photos au téléphone, la guitare à partir de zéro.

![Un but saisi, son plan par semaines, une phrase construite avec une erreur qui est expliquée, et une question au Professeur](docs/media/learning.webp)

### Le modèle ne voit pas vos clés

Fermez `.env` une fois, et aucun modèle dans le cloud ne verra ce qu’il contient, quel que soit l’outil ou la commande qu’il essaie ; un modèle à vous, seulement si vous l’autorisez. L’agent peut tout de même y déplacer une clé de votre code : une carte montre la ligne qu’il veut ajouter, le reste du fichier reste fermé, et rien n’est écrit sans votre oui. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Une clé passe du code à un .env fermé : la carte avec la ligne à ajouter, puis le code qui la lit là](docs/media/envline.webp)

### Vous avez changé d’avis ? Annulez tout le tour

Chaque tour conserve une copie des fichiers qu’il a touchés. Consultez les changements, puis rétablissez l’état précédent en deux clics. Les tours suivants sont aussi annulés, et l’agent est informé du rétablissement des fichiers.

![Les fichiers d’un tour, leur diff et le tour annulé](docs/media/undo.webp)

### Ou fermez l’œil d’une seule demande

Sous chaque réponse qui a modifié des fichiers se trouve votre demande, avec un œil. Fermez-le, et les lignes de cette demande quittent le code, tandis que tout ce que vous avez demandé depuis reste. Ouvrez-le, et elles reviennent. Ni modèle ni Git ne sont nécessaires, et ce que vous avez modifié vous-même dans un éditeur n’est pas touché.

Une ancienne demande peut aussi être reformulée : l’agent ne change que ce qu’elle a fait, et rien de ce qui a suivi n’est perdu. Si des demandes plus récentes reposent sur elle, parce qu’elles utilisent une fonction qu’elle a ajoutée, l’application dit lesquelles et pourquoi, et vous choisissez : l’agent ne retire que celle-ci, ou elles partent ensemble.

![Trois demandes sur une même page. La deuxième est désactivée et seule sa ligne quitte la page ; elle revient, puis elle est reformulée](docs/media/layers.webp)

### Tous les changements sous les yeux

Consultez les fichiers modifiés pendant un tour, ligne par ligne, par rapport au début de la discussion ou à Git. Autorisez les modifications une par une, bloc par bloc ou pour toute la session. Les images se trouvent côte à côte, avant et après, et un `.csv` est un tableau dont les cellules modifiées sont marquées.

![Les changements de la session et le diff d’un fichier](docs/media/changes.png)

### Qu’est-ce qui a pris du temps ?

La chronologie du tour le dit d’abord en mots : ce que le tour a attendu le plus longtemps et quelle étape a pris le plus de temps. Elle dresse ensuite la liste des étapes du tour, chacune avec sa durée et sa place dans le temps ; les étapes courtes et les sous-agents s’ouvrent d’un clic. La vue détaillée, à choisir dans les paramètres, donne plus de chiffres : une bande pour l’agent et pour chaque sous-agent, un zoom jusqu’à une seule étape et le cache du serveur pour chacun d’eux.

![Chronologie du tour : l’attente la plus longue en mots, la répartition du temps et les étapes du tour, chacune à sa place dans le temps](docs/media/timeline.png)

### Une apparence à votre goût

Changez de thème en un clic et regardez la discussion s’actualiser derrière les paramètres. Ajoutez votre propre animation SVG, GIF ou WebP pour les moments où le modèle raisonne ou où un outil travaille.

![Plusieurs thèmes affichés à la suite, puis une animation de réflexion personnalisée](docs/media/customize.webp)

### Une interface dans votre langue

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt et 中文.

![L’interface dans les quinze langues, l’une après l’autre](docs/media/languages.webp)

### Pas de caractères chinois égarés dans vos réponses

Un petit modèle écrit en français, en anglais ou en allemand et glisse soudain un mot chinois, un mot en cyrillique ou une virgule large. Activez **Paramètres → Génération → Retirer des réponses les caractères étrangers égarés** et choisissez « Retirer » : la réponse est coupée juste avant ce mot et le modèle reprend à cet endroit, si bien que le mot n’arrive ni dans la discussion ni dans son historique. Les écritures que vous employez restent, tout comme les citations, les traductions et le code. Une commande ou un nom de fichier dont une lettre ressemble seulement à la bonne (`соnfig.py` avec un « о » cyrillique) est retenu une fois.

![Une réponse en anglais contient un mot chinois ; après un interrupteur dans les paramètres, la même réponse arrive sans lui](docs/media/letters.webp)

<a name="download"></a>
## Télécharger

Une ligne dans un terminal prend sur **[la page des versions](https://github.com/NjProVk/workroom-agent/releases/latest)** le fichier de votre système, le vérifie et l’installe pour votre compte. Tapée de nouveau plus tard, elle apporte la version plus récente.

Windows, dans PowerShell :

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS et Linux :

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Avec Python 3.11 ou plus récent, par [uv](https://docs.astral.sh/uv/) ou pipx. Ensuite, `workroom-agent` ouvre la fenêtre et `workroom` les mêmes discussions dans le terminal :

```sh
uv tool install workroom
```

Dans un conteneur. De votre ordinateur, l’agent n’a alors que le dossier que vous lui donnez ([en savoir plus](docs/GUIDE.fr.md#in-a-container)) :

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

Ou prenez un fichier prêt à l’emploi. Il contient Python et tout ce dont l’application a besoin :

| Système | Fichier | Utilisation |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Installez pour votre compte sans droits administrateur. L’application entre dans le menu Démarrer, la commande `workroom` dans vos terminaux, et les mises à jour se font sur place. |
| Windows, sans installation | `WorkroomAgent-<version>-windows-x64-portable.zip` | Décompressez où vous voulez, puis lancez `Workroom Agent.exe`. |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Glissez *Workroom Agent* dans Applications. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. L’application entre dans le menu et `workroom` dans votre terminal. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Rendez le fichier exécutable avec `chmod +x`, puis lancez-le. |
| Linux x64, en dossier | `WorkroomAgent-<version>-linux-x64.tar.xz` | Décompressez et lancez `./workroom-agent`. `./install-desktop-entry.sh` ajoute l’application au menu et `workroom` à votre terminal. |
| Tout système, version légère | `WorkroomAgent-<version>-source.zip` | Environ 7 Mo. Nécessite Python 3.11+. Décompressez, puis lancez `setup` et ensuite `start` dans le dossier `app/` de l’archive. |

Le fichier `SHA256SUMS.txt` fournit les sommes de contrôle. Les versions ne sont pas encore signées. Windows peut afficher *Windows a protégé votre ordinateur* (**Informations complémentaires → Exécuter quand même**). Au premier lancement sur macOS, faites un clic droit sur l’application et choisissez **Ouvrir**.

Chaque fichier porte aussi la provenance de build de GitHub : `gh attestation verify <FILE> --repo NjProVk/workroom-agent` confirme qu’il a été construit depuis ce dépôt par son workflow de publication.

La commande `workroom` pour votre terminal vient avec ces lignes, l’installateur Windows et le `.deb` ; avec tout autre fichier, appuyez sur **Paramètres → À propos → Ajouter au terminal**.

**Il vous faut aussi** Google Chrome ou Microsoft Edge. L’application s’ouvre dans une fenêtre d’un de ces navigateurs, ou dans sa fenêtre intégrée si aucun n’est disponible. Il vous faut aussi un modèle : `llama-server` de [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio ou une API compatible OpenAI.

**Au premier lancement**, l’assistant demande la langue et l’apparence, trouve un serveur de modèle sur votre ordinateur ou se connecte à un service dans le cloud avec votre clé, puis demande le dossier de travail. Vous pouvez le rouvrir via **Paramètres → Connexion**. L’application vérifie une fois par jour si GitHub Releases propose une nouvelle version. Cette vérification peut être désactivée dans **Paramètres → À propos**. Le programme d’installation Windows met l’application à jour en conservant les discussions et les paramètres. **Paramètres → Profils** permet d’exporter vos paramètres dans un fichier, sans les clés, pour un autre ordinateur.

<details>
<summary><b>Depuis le code source</b></summary>

Le moteur fait partie du dépôt (`agent_sim/`). Un seul clone contient tout.

Sous Windows :

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # crée .venv et installe les dépendances de l’application et du moteur
.\start.bat      # ouvre Workroom Agent
```

Sous macOS ou Linux :

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # crée .venv avec Python 3.11+ (sur Mac, lancer d’abord brew install python@3.12)
./start.sh       # ouvre Workroom Agent
```

Sur Mac, **Paramètres → À propos → Créer un raccourci** place *Workroom Agent.app* dans Applications, où Launchpad et Spotlight la trouvent. Dans les raccourcis, ⌘ remplace Ctrl. Sous Windows, le même bouton place l’application dans le menu Démarrer.

```powershell
.\start-console.bat    # avec une console pour voir la sortie de l’application
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # fenêtre Qt intégrée à la place de Chrome/Edge
```

Les fichiers de publication sont créés par `python packaging/build_bundle.py full` sur chaque système, et par `source` pour l’archive légère. `.github/workflows/release.yml` construit toutes les versions à partir d’une étiquette de version.

</details>

<details>
<summary><b>Dans un terminal, sans la fenêtre</b></summary>

`setup` ajoute la commande `workroom` à vos terminaux. La première fois, elle demande avec quel modèle travailler ; ensuite, elle travaille dans le dossier où vous la tapez :

```sh
workroom                            # une nouvelle discussion dans ce dossier
workroom "corrige le test qui échoue"# ... avec son premier message
workroom continue                   # la dernière discussion de ce dossier
workroom chats                      # toutes ; on répond à celle qui attend directement dans la liste
workroom run "..." --allow "npm *"  # une tâche pour un script, avec un code de sortie
workroom check                      # ce qui ne va pas avec le modèle, la clé, le dossier ou le réseau
workroom serve                      # la fenêtre complète dans votre navigateur, depuis un serveur par SSH
workroom help
```

Pour un serveur ou une petite machine, installez le terminal seul : `./setup.sh --console` (`setup.bat --console`) occupe environ 750 Mo au lieu de 1,6 Go, sans la fenêtre ni les bibliothèques d’un bureau.

Le moteur a aussi sa propre console simple, qui se passe de Qt et fonctionne là où Qt n’a pas de paquets : `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` dans les versions Windows, et `--cli` après le lanceur dans celles pour macOS et Linux. Elle a ses propres réglages dans `~/.agent_sim/config.ini`. Tout cela est dans [le guide](docs/GUIDE.fr.md#les-mêmes-discussions-dans-un-terminal).

</details>

<a name="all-features"></a>
## Toutes les fonctions

<details>
<summary><b>Discussions et espaces de travail</b></summary>

- Espaces de travail avec un nom, un ou plusieurs dossiers et leurs discussions, affichés en arborescence.
- Plusieurs discussions simultanées, chacune avec son propre processus moteur, ses autorisations, sa mémoire et ses connexions MCP. La liste dit ce qui se passe dans chacune : l’agent travaille, trois sous-agents sont occupés, elle attend votre réponse.
- Le modèle nomme lui-même une nouvelle discussion, à la première ligne de sa première réponse ; un nom que vous donnez n’est jamais touché.
- Deux chats côte à côte, un sommaire des longues discussions, des favoris, vos propres notes et une recherche avec filtres dans toutes les discussions.
- Modification, suppression ou renvoi d’un message. Création d’une branche de discussion depuis n’importe quel message. Régénération d’une réponse en conservant les variantes précédentes.
- « Poser une question à ce sujet » : sélectionnez du texte dans une réponse pour le citer dans votre prochain message.
- Visuels dans les réponses, avec des maquettes, des schémas et de petits graphiques aux couleurs de votre thème, et des boutons qui insèrent une réponse dans la zone de saisie.
- Médias dans les réponses : une image, un GIF, une vidéo ou un son que l’agent cite par un chemin ou un lien s’affiche dans la discussion et s’ouvre en grand d’un clic. Les GIF peuvent rester figés jusqu’à leur ouverture ; un fichier du Web n’est téléchargé que si vous l’autorisez.
- Les fichiers du projet dans un onglet au-dessus du chat : les dossiers à gauche, le fichier ouvert à côté, recherche par une partie du nom. Images, sons, vidéos, tableaux (`.csv`) et tableaux NumPy s’affichent tels quels, et une image modifiée se trouve à côté de la précédente.
- Le code d’un message se place dans un bloc à part, aux lignes numérotées : tapez trois accents graves et une espace, ou collez du code. Une liste commencée se poursuit toute seule.
- Les chats qui vous attendent se trouvent au-dessus de la liste, chacun avec ce qu’il veut ; `F8` mène au suivant.
- Un message attend tant que votre serveur de modèles est arrêté ou en cours de chargement, et part tout seul dès qu’il répond ; le serveur se démarre depuis le chat.
- Les chemins de fichiers dans les réponses sont cliquables. Ils ouvrent le fichier à la ligne voulue ou affichent ses modifications.
- Images et fichiers par glisser-déposer ou collage.
- Des questions sur tout ce qui est à l’écran : `Ctrl+Alt+S` dans n’importe quel programme, puis une fenêtre ou une partie de l’écran, et une petite carte répond à côté. « Continuer dans la discussion » en fait une discussion.
- Importation de sessions depuis la console du moteur et exportation d’une discussion en Markdown ou en HTML.
- Les discussions supprimées restent dans la corbeille. La base est copiée chaque jour.

</details>

<details>
<summary><b>L’agent au travail</b></summary>

- Modes d’autorisation (demander avant de modifier, accepter les modifications, planifier uniquement ou accès complet) et règles pour autoriser, demander ou refuser.
- Moins de questions : un type de commandes (`npm run build *`) s’autorise jusqu’à la fin du chat, ou pour de bon dans ce projet, directement sur sa carte, et se retire d’un clic.
- Quelques mots de l’agent sur le but de chaque commande, affichés au-dessus de la commande dans la discussion, la liste des commandes en arrière-plan et la carte d’autorisation.
- Étape de planification avant chaque tour, qui peut lire le projet et être activée ou désactivée pour chaque message.
- Liste des tâches de l’agent mise à jour en direct au-dessus de la zone de saisie.
- `/goal <condition>` fait travailler la discussion tour après tour jusqu’à ce qu’une vérification confirme que la condition est remplie.
- Sous-agents en arrière-plan ou un par un, chacun dans son onglet avec sa discussion. Vous pouvez écrire à un sous-agent pendant qu’il travaille : un champ se trouve sous son fil, et il lit le message à la fin de son étape en cours.
- Les messages envoyés pendant que l’agent travaille attendent la fin de l’étape en cours. **Envoyer maintenant** les transmet aussitôt.
- « Arrêter la réflexion » interrompt un modèle qui raisonne trop longtemps. Il agit ensuite à partir de ce qu’il a déjà trouvé.
- Compétences : `/skill-name task` lance une compétence installée avec votre message et `/skills` affiche la liste.
- Vos propres commandes slash (Paramètres → Commandes) : un nom et un texte avec des emplacements pour ce que vous tapez ensuite. Une commande envoie le texte, le place dans le champ de message, ouvre une nouvelle discussion avec lui ou le confie à un sous-agent.
- Serveurs MCP avec accès à Internet (pages web sous forme de texte épuré, API et DNS) et un navigateur que l’agent pilote, que vous pouvez observer et reprendre en main.
- Les hooks déclenchent vos scripts avant ou après les appels d’outils pour vérifier ou refuser un appel, modifier les arguments ou lancer un linter.
- L’annulation d’un tour rétablit les fichiers écrits par l’agent et ceux modifiés par ses commandes. Un dépôt Git caché par discussion conserve les copies. Le `.git` de votre projet est préservé.
- Des demandes qui se désactivent une par une : un œil sous la réponse retire des fichiers les lignes d’une demande et les remet, quoi qu’il y ait eu ensuite. Une ancienne demande peut être reformulée, et l’agent ne change que ses propres lignes.
- Mémoire : les notes de l’agent, communes à toutes les discussions et propres à chaque projet ; chacune dit d’où elle vient, combien de temps elle vaut et combien de fois elle a servi. Une ligne sous la réponse nomme celles qu’elle a utilisées ; les instructions du projet sont dans `AGENTS.md`.
- Montrer une fois : enregistrez ce que vous faites sur un site dans le panneau du navigateur, et l’application le refait seule, sans modèle, par un bouton, à heure fixe ou pour un veilleur. Les mots de passe ne sont pas enregistrés, et avant de payer, d’envoyer ou de supprimer, elle demande.
- Veilleurs : l’application garde un œil sur une page, un flux, une valeur, un dossier, un serveur ou une commande et, quand se produit ce que vous avez demandé, vous prévient ou donne une tâche à l’agent ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Les discussions s’écrivent : l’agent de l’une demande à une autre d’attendre, lui pose une question ou lui transmet ce qu’il a trouvé. On vous demande avant le premier message, et une demande d’attendre survit à un redémarrage de l’ordinateur.
- Apprendre : un cours pour n’importe quel but. Les modèles que vous choisissez dressent un plan, expliquent et écrivent les exercices ; l’application repère ce que vous savez déjà, vérifie chaque exercice avant de vous le montrer, tient le rythme et fait revenir ce qui s’oublie. Chaque sujet se traite en bref ou à fond, comme vous voulez.
- Aide d’un modèle plus puissant : quand ce que l’application a enregistré montre que le modèle de la discussion est bloqué, une carte propose d’en interroger un autre, avec le prix approximatif et le texte exact qui partirait.
- Vos autres ordinateurs, serveurs et téléphones (Paramètres → Appareils) : l’agent y exécute des commandes, y déplace des fichiers, voit un écran que vous lui avez ouvert et y utilise la souris et le clavier, et chaque appel demande, avec les appareils exacts sur sa carte.
- Recherche : l’agent lance plusieurs requêtes à la fois, lit les pages, prend des notes avec des citations vérifiées par l’application et cite ses sources. Des profils sont prévus pour la technique, les sciences, l’actualité et d’autres sujets. Utilisez les services intégrés (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) et vos propres services, comme votre instance SearXNG ou une API payante. Avant la première recherche, l’agent affiche un plan (ce qu’il a compris, ce qu’il va établir) et attend votre réponse.
- Les écritures étrangères sont retirées des réponses pendant leur diffusion : un mot chinois ou cyrillique qu’un modèle local glisse dans une autre langue. Un appel dont le nom de fichier ou la commande contient des lettres d’un autre alphabet d’apparence identique est retenu une fois.
- Une file de tâches que l’agent traite l’une après l’autre, avec un bilan, et un tableau des discussions selon ce qu’elles font.
- La vérification propre au projet (linter, tests, build) à la fin d’un tour ; ce qui échoue est renvoyé à l’agent.
- Une ligne sous la réponse : ce qui a été vérifié après la dernière modification, ce qui a échoué et ce qui n’a pas été fait, d’après ce que l’application a elle-même enregistré et sans interroger de modèle.
- Une bibliothèque de projet : PDF, Word, Markdown et pages web que l’agent cherche et cite.
- Les sites qui ont besoin de JavaScript sont lus via un Chrome caché, et chaque requête de la page est vérifiée comme celles de l’agent.
- Une page pour le téléphone sur votre réseau.
- Tâches planifiées et notifications de bureau.
- L’ordinateur reste éveillé tant qu’un agent travaille et peut se mettre en veille ou s’éteindre tout seul quand tout est fini.

</details>

<details>
<summary><b>Ce qui reste à vous</b></summary>

- Verrous : fichiers, dossiers, motifs et projets entiers fermés aux modèles d’IA. Leur contenu est retiré de chaque requête juste avant son départ ; vos propres modèles peuvent lire ce que vous autorisez ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Des secrets nommés : un mot de passe ou un jeton est noté une fois, et le modèle voit `[[SECRET:name]]` à sa place. La valeur n’est mise que lorsqu’un outil s’exécute, après une question qui nomme le secret et sa destination.
- L’agent peut ajouter une ligne à un `.env` fermé sans voir le fichier.
- Les clés et mots de passe rencontrés pendant le travail, nommés ou non, restent cachés aux modèles hors de votre ordinateur.
- Un commit ou un push qui emporterait une clé demande d’abord, avec les fichiers et les lignes sur sa carte.
- Un outil MCP que son serveur a changé depuis que vous l’avez vu est retenu jusqu’à ce que vous ayez vu ce qui a changé.
- La règle de deux : une discussion qui a lu du contenu extérieur et touché à des données privées demande avant d’envoyer quoi que ce soit au dehors.
- Programmes de sécurité : des limites pour les tests de sécurité autorisés, avec des cibles, un rythme et un journal de chaque requête ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter : un bouclier à côté de chaque entreprise dit ce qu’elle fait de vos requêtes, et un interrupteur ne garde que celles qui ne conservent rien.

</details>

<details>
<summary><b>Notifications, webhooks et schémas</b></summary>

- Canaux de notification : Telegram, ntfy, Gotify, Pushover, Slack, Discord, courrier électronique (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip et un webhook JSON générique avec un modèle de corps personnalisé. Chaque canal reçoit les événements sélectionnés : tour terminé ou en échec, autorisation, question, message de l’agent, tâche de webhook ou schéma.
- Les canaux bidirectionnels répondent à l’agent : ntfy (boutons), Matrix (mots ou 👍 / 👎), Zulip (mots), Telegram (boutons et réponses) et votre serveur (via le webhook générique). Les canaux unidirectionnels reçoivent uniquement. La première réponse est retenue, quel que soit son canal.
- Un canal personnalisé est un fichier Python dans le dossier des canaux. Les champs du fichier dessinent le formulaire des paramètres ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). « Copier le guide pour une IA » prépare les consignes pour qu’une IA écrive le fichier.
- Webhooks avec un jeton, un dossier, des consignes et un mode d’autorisation propres. Après exécution, Git peut créer un commit ou pousser. L’application peut aussi lancer une commande et envoyer une notification. Une adresse expose l’état et `--server` permet de tourner sans écran ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Les schémas relient par des conditions des blocs dotés de leurs propres prompts, outils, accès MCP et sous-agents. Un bloc principal vérifie le résultat et renvoie le travail à reprendre. Vous pouvez fixer une limite d’étapes et des actions après la fin ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Modèles locaux</b></summary>

- Votre propre modèle en un clic : l’application choisit une version du moteur et un modèle adaptés à la carte graphique et à la mémoire de cet ordinateur, les télécharge (une coupure ou une pause ne fait rien perdre), vérifie leur SHA-256, lance le modèle et lui demande une réponse et un appel d’outil. Le moteur, la version, le modèle, les dossiers et un miroir de Hugging Face peuvent tous être modifiés.
- Connexions enregistrées : un modèle sur votre ordinateur et un autre dans le cloud, côte à côte, à un clic l’un de l’autre, et chaque discussion garde la sienne.
- Serveurs de modèles lancés par l’application (Paramètres → Serveurs de modèles) : llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM ou votre propre commande, avec des réglages prêts. Le programme et les modèles sont trouvés sur cet ordinateur, le fichier de vision d’un modèle l’accompagne, et le serveur est surveillé jusqu’à ce qu’il réponde.
- La requête de planification reprend la requête de travail. Elles partagent ainsi le cache du serveur.
- L’historique garde chaque message tel que le serveur l’a lu, avec son plan et ses notes de travail, si bien que la requête suivante commence par la précédente. Les serveurs qui ne gardent leur cache que là où une requête s’est arrêtée (Strata, llama.cpp avec des modèles hybrides) ne lisent que le nouveau.
- Le mode d’autorisation et les outils qui demandent une autorisation sont transmis avec votre message. Un seul outil fixe appelle les outils différés, de sorte que la liste d’outils reste stable.
- Slots llama.cpp : chaque discussion garde son slot et les sous-agents prennent ceux qui sont libres. Avec `--slot-save-path`, le cache est enregistré sur le disque du serveur pendant que le slot est occupé et rechargé ensuite.
- L’indicateur de contexte utilise le compte fourni par le serveur. Le contexte peut être compressé automatiquement. Si le modèle ne répond plus, l’application cesse d’attendre. Un tour interrompu par le réseau fait l’objet d’une nouvelle tentative, puis passe si besoin sur un modèle de secours.
- Une compaction que vous guidez : votre consigne permanente sur ce qu’un résumé garde, des messages épinglés conservés mot pour mot, et les messages remplacés enregistrés en entier dans le dossier de la discussion pour que l’agent les retrouve. Le résumé lui-même est écrit dans la requête mise en cache de la discussion.
- Statistiques pour toutes les discussions : jetons, temps et utilisation du cache par jour et par modèle, ainsi que les tours les plus longs.

</details>

<details>
<summary><b>Interface</b></summary>

- 15 langues, toute la fenêtre étant retournée pour l’arabe et l’ourdou ; thèmes clairs et sombres et thèmes personnalisés. Vous pouvez coller du JSON écrit par une IA à partir du guide de format intégré.
- Accessibilité : l’échelle de l’interface et la taille du texte, des polices plus faciles à lire, un contraste élevé, des couleurs adaptées au daltonisme, une disposition pour gauchers, des touches pour une seule main et les lecteurs d’écran ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Vos propres icônes, logo et animations (SVG, GIF, WebP ou PNG pendant la réflexion du modèle ou l’exécution d’un outil).
- Extensions : petits blocs isolés avec un onglet, un panneau ou une ligne sous la zone de saisie ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Saisie vocale via votre propre serveur de reconnaissance vocale (whisper.cpp ou compatible OpenAI).
- Les réponses lues à voix haute avec les voix du système ou un serveur de synthèse vocale à vous ; le code, les liens et les tableaux sont ignorés.
- Raccourcis clavier pour toutes les actions, palette de commandes et icône dans la zone de notification.
- Vos propres touches : n’importe quelle commande de la palette, un réglage, une discussion, un dossier, un lien, un schéma, une tâche planifiée ou un texte à vous. Une touche déjà prise dit par quoi et en propose des libres à côté.

Chaque fonction qui change le comportement de l’agent peut être désactivée dans les paramètres.

</details>

<a name="faq"></a>
## FAQ

**Quels modèles fonctionnent ?** Tout modèle derrière une API compatible OpenAI. L’application est optimisée pour `llama-server` de llama.cpp et gère son cache de prompts, ses slots et ses compteurs de jetons. Ollama, OpenRouter et les autres serveurs compatibles fonctionnent aussi. Les modèles capables de bien appeler les outils donnent les meilleurs résultats, car l’agent les utilise pour modifier les fichiers et exécuter les commandes.

**Où va mon code ?** Uniquement vers le serveur de modèle que vous configurez. Si llama.cpp est local, les données restent sur votre ordinateur.

**Pourquoi le moteur est-il séparé ?** Le moteur (`agent_sim/` dans ce dépôt) fonctionne aussi seul comme agent de console (`--cli`). L’application lance un processus moteur par discussion et conserve la configuration du moteur.

**Où sont mes données ?** Dans le dossier de données de l’application, accessible via **Paramètres → À propos**. Il contient les discussions dans SQLite, les paramètres, le carnet et les pièces jointes. La clé API est protégée par Windows DPAPI ou par le trousseau système sous Linux. `scripts/recover_chats.py` recherche dans une copie du dossier les discussions supprimées de la base.

**Et macOS ?** Oui, à partir de la version 13, avec Apple silicon comme avec Intel : l’application se range dans Applications comme les autres, et une copie des sources se lance avec `./setup.sh` et `./start.sh`. Chaque version est installée et ouverte sur les deux types de Mac avant sa sortie, sur les machines de GitHub. Personne n’y a encore travaillé longtemps. Les retours sont les bienvenus.

**Puis-je répondre à l’agent depuis mon téléphone ?** Oui. Configurez Telegram, ntfy, Matrix ou Zulip dans « Paramètres → Notifications » pour y recevoir les demandes d’autorisation et les questions de l’agent, et y répondre. Un téléphone de votre réseau peut aussi ouvrir une page à lui (Paramètres → Téléphone) : les discussions, les validations, un message à l’agent et les fichiers modifiés ; il entre avec un code affiché sur l’ordinateur.

**A-t-elle été testée avec de vrais modèles ?** Oui, deux fois en décembre 2026, sous Windows, avec 23 scénarios à chaque fois : du simple chat aux tâches de code avec autorisations, sous-agents, serveurs MCP, schémas et recherche. D’abord avec un Qwen4 35B-A3B local (Q6, servi par Strata sur un seul GPU) : rien n’a planté, mais l’essai a révélé 13 bugs. Puis avec DeepSeek V4.1 Flash dans le cloud, via OpenRouter, avec en plus un webhook et le navigateur intégré : quatre de plus. Tous sont corrigés, et toute la seconde série est ensuite passée sur le code corrigé ; les résultats ont été vérifiés sur le disque, pas d’après les dires du modèle. Ce dernier passage a coûté 0,09 $. Pas encore essayés avec un modèle : Linux (les tests automatiques y tournent), macOS, les canaux de notification, la page pour téléphone et la voix. L’auteur utilise Workroom Agent tous les jours, avec des modèles locaux et cloud.

## Limites connues

- Pour enregistrer le cache d’une discussion sur disque, lancez llama.cpp avec `--slot-save-path`. Les longues discussions donnent des fichiers de plusieurs centaines de Mo à quelques Go.
- Les vues de fichiers et les diffs sont en lecture seule. L’agent effectue les modifications.
- Un schéma exécute un bloc à la fois. Il n’y a pas encore de branches parallèles.
- Sur Mac, chaque version est installée et ouverte automatiquement, mais personne n’y a encore travaillé longtemps.

## Développement

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # uniquement si Chrome n’est pas installé
.\.venv\Scripts\python.exe -m pytest -q tests
```

Les tests utilisent le vrai moteur (`agent_sim/`) et un serveur local compatible OpenAI avec des réponses prédéfinies. Aucun modèle réel n’est appelé. `scripts/demo/record.py` enregistre les GIF ci-dessus de la même façon et nécessite ffmpeg. Tests du moteur : `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Un essai avec un vrai modèle est décrit dans la [FAQ](#faq).

Avant chaque commit, `scripts/check_private.py` vérifie les fichiers. `setup` active le hook. Vous pouvez aussi l’activer avec `git config core.hooksPath .githooks`. La vérification bloque les compétences, les outils MCP, `config.ini`, les discussions et les clés du dossier moteur, ainsi que les fichiers qui mentionnent votre dossier personnel.

```text
workroom-agent/
├── main.py                 # point d’entrée : fenêtre ou --cli pour la console (sim_gui/launch.py)
├── agent_sim/              # moteur : agent, outils, MCP, compétences, sous-agents et console
├── sim_gui/
│   ├── app.py              # démarrage et fenêtre Qt de secours
│   ├── web_host.py         # fenêtre Chrome/Edge, WebSocket local et pages
│   ├── bridge.py           # requêtes de page, discussions et flux
│   ├── channel_hub.py      # canaux de notification : cartes et réponses
│   ├── webhooks.py         # serveur de webhooks et ses exécutions
│   ├── schemes.py          # schémas : blocs, liens et bloc principal
│   ├── terminal_host.py    # consoles des discussions
│   ├── engine/             # processus moteur : worker, file de requêtes, slots, hooks, vérification…
│   ├── services/           # paramètres, stockage, recherche, compétences, statistiques, voix, console, canaux…
│   ├── frontend/           # HTML, CSS et JavaScript de l’interface, traductions
│   └── builtin_extensions/ # chronologie du tour
├── scripts/                # traductions, récupération des discussions, enregistrement des démos, vérification des fichiers privés
├── docs/                   # guide, formats des extensions et des thèmes, architecture, médias
├── packaging/              # versions pour Windows, macOS et Linux
└── tests/
```

HTML, CSS et JavaScript affichent l’interface. Les processus, les autorisations, les fichiers, les paramètres, les clés et le stockage sont gérés en Python. Node.js et une compilation du frontend sont inutiles.

## Traductions

Les textes de l’interface se trouvent dans [sim_gui/frontend/locales](sim_gui/frontend/locales), avec `en.json` comme source. Pour ajouter une langue, copiez `en.json`, nommez la copie d’après le code de langue (`pt-BR.json`), traduisez les valeurs et renseignez `languageName`. [scripts/locales.py](scripts/locales.py) vérifie que chaque langue est complète :

```powershell
python scripts/locales.py check            # vérifie toutes les chaînes et les mêmes {placeholders} pour chaque langue
python scripts/locales.py missing todo     # chaînes manquantes en anglais, un fichier par langue
python scripts/locales.py merge todo       # réintègre les fichiers traduits
```

Un guide détaillé de l’application est disponible dans [docs/GUIDE.fr.md](docs/GUIDE.fr.md).

## Licence

[Licence Apache 2.0](LICENSE). Utilisez-le, modifiez-le et partagez-le, y compris à des fins commerciales ; conservez les mentions de copyright et de licence.
