# Workroom Agent — guide détaillé

Pour la description courte, l’installation et le premier lancement, consultez le [README](../README.md). Ce guide présente l’application par rubrique.

Application de bureau locale en Python pour le moteur existant `agent_sim`. Elle propose des thèmes clair et sombre, une barre latérale pour les espaces de travail et les chats, et une zone de travail à onglets. Vous utilisez votre propre moteur, vos modèles et votre API.

L’interface utilise directement le projet de console. Elle ne contient pas de copie de la logique de l’agent et ne modifie ni `config.ini`, ni `mcp_servers.json`, ni `.runtime_project`, ni le code source du projet.

![Écran principal de Workroom Agent](screenshots/home.png)

## Lancement

Une version publiée se lance comme n’importe quelle autre application. Sous Windows, ouvrez-la depuis le menu Démarrer ou avec `Workroom Agent.exe`. Sous macOS, ouvrez-la depuis le dossier Applications. Sous Linux, lancez l’AppImage ou `./workroom-agent`. Consultez le [README](../README.md#download) pour savoir quel fichier télécharger pour votre système.

Si vous avez cloné le dépôt, exécutez **`setup.bat`** une seule fois (`./setup.sh` sous macOS et Linux), puis **`start.bat`** (`./start.sh`). Le moteur se trouve dans le dossier `agent_sim` du dépôt. Aucun autre téléchargement n’est nécessaire. Sous Windows, l’application s’ouvre dans une seule fenêtre, sans console, via `pythonw.exe`. La fenêtre de `start.bat` s’affiche un instant et se ferme. L’option **Paramètres → À propos → Créer le raccourci** crée des raccourcis sur le bureau et dans le menu Démarrer. Ils ouvrent directement la fenêtre de l’application. Lorsque l’application s’exécute sans console, toute sa sortie est écrite dans `agent-sim.log`, dans le dossier de données. Si le lancement échoue, la cause s’affiche dans une boîte de dialogue et dans `agent-sim-start-error.log`, à côté de `main.py`. Pour voir la sortie au fur et à mesure, lancez l’application avec **`start-console.bat`**.

Vous pouvez aussi lancer l’application depuis PowerShell dans le dossier du dépôt.

```powershell
.\.venv\Scripts\python.exe main.py
```

Vous pouvez choisir un autre moteur ou un autre projet au lancement.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` permet de choisir un dossier de données distinct, par exemple pour un profil de test indépendant.

## Première session

1. Dans **Paramètres → Connexion**, vérifiez le point de terminaison et l’« Identifiant du modèle ». Au premier lancement, l’interface les lit dans `agent_sim/config.ini` et `AGENT_SIM_*`.
2. Créez un espace de travail avec le bouton de dossier de la barre latérale, ou choisissez un dossier sous la zone de saisie.
3. Choisissez le modèle et le mode de permissions, décrivez la tâche et appuyez sur Entrée.
4. Les demandes d’autorisation des outils et les questions de l’agent s’affichent au-dessus de la zone de saisie.
5. Le bouton à droite ouvre les modifications de la session et de Git, les fichiers, les statistiques, les sous-agents et le navigateur MCP intégré.

## Espaces de travail

Un espace a un nom, un ou plusieurs dossiers et ses propres chats. La barre latérale les présente en arborescence. La flèche replie l’espace, `+` y ouvre un chat, et un clic droit ou `⋯` affiche les options de modification et de suppression.

Le premier dossier est le dossier principal, où commencent les nouveaux chats. Choisissez un autre dossier sous la zone de saisie. L’agent a accès à tous les dossiers de l’espace. Ils sont ajoutés aux répertoires de travail du moteur et répertoriés dans le contexte. Supprimer l’espace laisse ses chats et dossiers sur le disque. Les chats sans espace figurent dans « Sessions récentes ». Déplacez un chat depuis son menu.

Dans un projet git, les nouvelles discussions peuvent travailler sur leur propre branche (**Paramètres → Agent → Où travaillent les nouvelles discussions d’un projet git**). Tu peux choisir une branche par discussion ou une branche commune aux discussions d’un espace de travail. La branche se trouve dans un dossier à part (un git worktree dans le dossier de données de l’application). Les discussions en parallèle restent ainsi séparées et la copie de travail du projet reste telle que tu l’as laissée. Les fichiers ignorés par git, comme les dépendances et `.env`, sont absents de ce dossier. L’en-tête de la discussion affiche la branche. Son menu permet de fusionner la branche dans le projet ou de la supprimer avec son dossier. En cas de conflit de fusion, le projet reste tel quel. Les schémas et les webhooks disposent du même interrupteur pour chaque exécution.

## Importer les sessions de la console

**Importer une session** affiche les sessions de la console avec un champ de recherche. Vous n’avez pas à les localiser vous-même. **Choisir un fichier…** accepte `conversation.json`, `history.jsonl`, un dump `/dump` et un export Desktop.

L’importation lit le journal détaillé `history.jsonl`, car `conversation.json` ne contient que la mémoire compressée, avec un message utilisateur et une réponse regroupée par tour. Elle récupère les réflexions, le texte entre les étapes, les appels d’outils avec leurs arguments et résultats complets, les erreurs, les jetons et le temps de travail. Les blocs sont regroupés comme dans un nouveau chat. Pour un dump `/dump`, le journal est recherché automatiquement dans l’archive du moteur.

Les tours repris d’une session antérieure viennent de l’instantané et du journal `working_memory`. La CLI y limite les résultats à 8 000 caractères et regroupe la réflexion du tour. Les insertions techniques comme `[RESTORED HISTORICAL SESSIONS…]` sont masquées dans les messages utilisateur, mais le modèle les reçoit toujours.

Vous pouvez reprendre le chat après l’importation. Pour mettre à jour les sessions importées par une ancienne version de l’application, importez-les de nouveau.

## Utiliser un chat

- **Modifier et supprimer.** Survolez un message pour faire apparaître les boutons. Les mêmes actions figurent dans le menu contextuel. Après une modification, le contexte du prochain tour est reconstruit à partir de l’historique visible.
- **Renvoyer.** Dans l’éditeur de votre propre message, ce bouton supprime tout ce qui le suit et relance le tour.
- **Poursuivre la génération.** Le bouton apparaît sur une réponse interrompue, par exemple lors d’une perte de connexion. La génération reprend dans le même message et conserve le texte déjà reçu.
- **Code.** Les blocs de code ont un bouton de copie. Les blocs `svg` et `html` peuvent être affichés avec leur rendu.
- **Images.** Collez avec Ctrl+V ou faites glisser dans la fenêtre jusqu’à six images PNG, JPEG, GIF ou WebP. Les grandes images sont réduites à 2 048 px. Le fichier est enregistré dans le dossier de la session, l’agent le regarde avec `view_image` et une miniature apparaît dans le chat. Si « Vision » est désactivée, elle s’active automatiquement.
- **Glisser-déposer des fichiers.** Faites glisser ou collez avec Ctrl+V jusqu’à huit fichiers de 20 Mo chacun, depuis n’importe quel dossier, y compris dans un chat qui utilise un dossier temporaire. La page lit le fichier et l’application en place une copie dans le dossier du chat (`runtime/<id>/core/attachments`). L’original reste en place. Un fichier texte de 200 000 caractères ou moins est inclus en entier. Pour un fichier plus grand ou binaire, le message contient le chemin vers la copie, que l’agent peut ouvrir avec ses outils. Le bouton « + » sert toujours à joindre des fichiers du projet.
- **Nouveau chat à partir d’ici.** Utilisez le bouton de branchement d’un message ou le menu contextuel. À partir d’une réponse, le nouveau chat reprend tout l’historique jusqu’à cette réponse incluse. À partir de votre message, il reprend l’historique qui précède et place votre message dans la zone de saisie pour le modifier puis l’envoyer. Une branche issue de la dernière réponse reprend la mémoire du moteur telle quelle. À un point antérieur, la mémoire est reconstruite à partir de l’historique visible. Les résultats complets des outils sont copiés. Le chat d’origine est conservé, et le nouveau s’appelle « … · branche ».
- **Heure des messages.** Vos messages affichent l’heure d’envoi. Les réponses affichent l’heure de début et la durée (« 14:32 · 2 min 13 s »). Les messages d’un autre jour affichent aussi la date. Les heures figurent dans les exports Markdown/HTML et dans la recherche. Masquez-les dans **Paramètres → Apparence**. Les messages créés avant cette version n’ont pas d’heure.
- **Nouvelle réponse dans un autre chat.** Un point apparaît à côté d’un chat lorsque son tour se termine alors qu’il est hors écran. Le point disparaît quand vous ouvrez le chat. Désactivez-le dans **Paramètres → Apparence**.
- **Jetons à côté d’une réponse.** À côté de l’heure, le nombre de jetons lus lors de la dernière requête et de jetons écrits pendant le tour apparaît, par exemple « 45,2K → 830 jetons », selon le serveur. « ≈ » signale une estimation en l’absence de mesures du serveur. Ces chiffres figurent aussi dans l’export et peuvent être désactivés au même endroit.
- **Cache à côté d’une réponse** (**Paramètres → Apparence → Cache du serveur**, activé). À côté des jetons, « cache 41K · relus 3,4K » indique la quantité prise dans le cache à la première requête et la quantité relue sur tout le tour. L’infobulle détaille chaque requête. Si le serveur a perdu plus de contenu du cache que le seuil (8 000 jetons par défaut) depuis la requête précédente, l’icône se met en évidence et donne la cause probable. Cela peut venir d’un changement de modèle, d’outils, d’invite système ou de slot, d’une compression ou d’une modification de l’historique, d’un autre chat ou sous-agent qui occupe le cache, ou d’un redémarrage. Les nouveaux contenus, comme votre message et les résultats d’outils, ne comptent pas comme des pertes. Les nombres viennent du serveur (`timings.cache_n`/`prompt_n` dans llama.cpp, `prompt_tokens_details.cached_tokens` dans les serveurs compatibles OpenAI). Sans ces données, l’icône n’apparaît pas.
- **Éviter les relectures inutiles de l’invite** (**Paramètres → Agent → Cache du serveur**). Un serveur avec cache (llama.cpp avec un slot) réutilise la conversation tant que le début de la requête reste identique. Quatre interrupteurs le stabilisent ou rétablissent le comportement précédent :
  - **Planifier avec la même invite et les mêmes outils** (activé). La requête de planification reprend l’invite système, les outils et l’historique de la requête de travail. L’instruction de planifier arrive à la fin, après votre message. Auparavant la planification avait sa propre invite et d’autres outils, donc le serveur lisait tout deux fois à chaque tour. Maintenant, il ne lit que la fin. Les règles du moteur interdisent l’écriture pendant la planification, avant même les hooks et les cartes d’autorisation. La lecture est possible si « Lire pendant la planification » est activé. Les autres actions restent bloquées.
  - **Liste d’outils fixe** (activé, si « Schémas complets des outils » est désactivé). L’agent appelle les outils trouvés via `tool_search` à l’aide de `use_tool(name, arguments)`. La liste d’outils de la requête et les noms différés de l’invite système restent identiques. Le chat affiche un appel à l’outil lui-même. Les autorisations et hooks utilisent son nom.
  - **Mode d’autorisation dans l’invite système** (désactivé). Lorsqu’ils changent, le mode « Planification » et la liste des outils qui demandent une autorisation sont envoyés avec votre message (`<permission_state>`). Le message indique aussi si la planification est désactivée pour ce tour. Auparavant ces informations figuraient dans l’invite système, entraînant une relecture à chaque changement de mode ou de l’option « Planification ».
  - **Titres du carnet dans l’invite système** (désactivé). Voir « Carnet ».
- **Cache du chat sur le disque du serveur** (**Paramètres → Connexion**, désactivé). Pour llama.cpp démarré avec `--slot-save-path FOLDER` uniquement. Avant qu’un autre chat ou sous-agent prenne le slot, le serveur enregistre le cache du chat dans un fichier (`POST /slots/<id>?action=save`, un fichier `agentsim-<chat>.bin` par chat). Il le recharge avant la prochaine requête du chat (`action=restore`), sans relire la conversation. Les caches des sous-agents ne sont pas enregistrés. Le minimum est de 8 000 jetons et peut être modifié. Le serveur relit plus vite un chat court. L’application conserve l’affectation des slots dans le fichier `slot-cache.json` du dossier de données, commun à tous les chats. Tout passe par la file de requêtes au modèle. Le slot est connu quand « Slots llama.cpp » est activé ou que le serveur n’a qu’un slot. Si le serveur ne le prend pas en charge, l’application le signale et cesse de le demander. Les fichiers restent sur le serveur et atteignent des centaines de Mo à quelques Go pour une longue conversation. Supprimer le chat ne supprime pas son fichier. La chronologie affiche une barre « Cache du chat depuis le disque du serveur ». L’infobulle de cache indique combien de jetons ont été chargés.
- **Répondre à nouveau.** Le bouton de la dernière réponse la réécrit à partir de la même requête. L’ancienne reste une variante (**Paramètres → Apparence**, « Conserver les réponses précédentes », activé). Parcourez les variantes avec ‹ 2/3 ›. Le chat reprend depuis celle affichée, avec la mémoire du moteur reconstruite en conséquence. Les éditions des anciennes variantes restent sur disque.
- **Visuels dans les réponses** (**Paramètres → Agent**, activé). L’agent peut afficher une maquette, un schéma, des options côte à côte ou un petit graphique directement dans sa réponse, aux couleurs de votre thème. Les boutons d’un visuel insèrent une réponse dans la zone de saisie à la suite du texte que vous avez saisi. Vous envoyez la réponse vous-même. Le visuel s’exécute dans un environnement isolé et n’a accès ni à l’application ni à Internet. Le bouton en forme d’œil permet d’afficher le code du visuel. Chaque requête contient environ 130 jetons pour cette fonction. Les règles de dessin ne sont envoyées que lorsque l’agent dessine.
- **Médias dans les réponses** (**Paramètres → Apparence**, activé). Quand l’agent cite dans sa réponse une image, un GIF, une vidéo ou un son (`![ce qu’on y voit](chemin)`), la discussion l’affiche à cet endroit. Le chemin est absolu ou relatif au projet. Au survol d’une image, une loupe apparaît ; un clic l’ouvre au centre de la fenêtre, et un clic à cet endroit, sur l’image ou à côté, ou Échap la ferme. Un bouton au-dessus d’une image plus grande que la fenêtre l’affiche en taille réelle. Si « Lire les GIF dans la discussion » est désactivé, un GIF reste sur sa première image jusqu’à ce que vous l’ouvriez. La page ne charge jamais un fichier du Web : c’est l’application qui le télécharge, par défaut seulement après votre clic, car une adresse écrite par un modèle peut contenir des données qu’on l’a amené à divulguer. « Médias du Web » permet de choisir toujours ou jamais. Un fichier est reconnu à son contenu, pas à son nom : seuls de vrais médias sont affichés.
- **Liste des tâches de l’agent.** Au-dessus de la zone de saisie, elle affiche le dernier contenu écrit avec `todo_write`, un anneau de progression, la tâche en cours et les coches. Elle est repliable et visible tant qu’il reste du travail. Désactivez-la au même endroit.
- **Sommaire d’un long chat.** La bande de droite apparaît à partir de six messages. Elle montre vos demandes, les erreurs, les favoris et les objectifs, avec un cadre pour la partie visible. Cliquez pour accéder au message. Désactivez-la au même endroit.
- **Deux chats côte à côte** (mêmes paramètres, largeur de 520 px). Faites un clic droit sur un chat et choisissez « Ouvrir à côté ». Le chat actif apparaît à droite, avec sa propre zone de saisie et un bouton d’arrêt. « Définir comme chat principal » échange les deux chats. Le menu contextuel d’un onglet de sous-agent permet aussi de l’ouvrir à côté du chat.
- **« Poser une question à ce sujet ».** Sélectionnez une partie d’un message pour afficher un bouton au-dessus. Il insère la sélection en citation dans la zone de saisie (`> …`). Désactivez la fonction dans **Paramètres → Apparence → Dans le chat**.
- **Liens vers les fichiers.** Un chemin dans du `code` (`src/app.py`, `src/app.py:42`, `.env`) ou un lien relatif dans une réponse ouvre le fichier à sa ligne dans le panneau latéral. Si le chat a modifié le fichier, l’onglet « Modifications » s’ouvre sur ses changements. `console.log` et `process.env` ne deviennent pas des liens. Désactivez la fonction au même endroit.
- **Raccourcis du chat.** `Alt+↑` / `Alt+↓` passent au message précédent ou suivant. `Ctrl+Tab` / `Ctrl+Shift+Tab` changent l’onglet au-dessus du chat. Modifiez-les dans **Paramètres → Raccourcis clavier**, ou désactivez-les dans **Apparence → Dans le chat**.
- **Ordre des onglets au-dessus du chat.** Faites glisser un onglet vers une autre position dans son groupe : au bord, parmi les onglets épinglés ou parmi les autres. L’ordre est mémorisé. Désactivez la fonction au même endroit.
- **Saisie vocale** (**Paramètres → Saisie vocale**, désactivé). Cliquez sur le micro près de la zone de saisie et parlez. Le temps d’enregistrement apparaît au-dessus du bouton. Cliquez de nouveau pour insérer le texte reconnu, ou appuyez sur `Esc` pour annuler. L’enregistrement (WAV, 16 kHz, mono) est envoyé uniquement au serveur de reconnaissance configuré : whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, adresse `http://127.0.0.1:8178/inference`) ou compatible OpenAI (`…/v1/audio/transcriptions`, par exemple faster-whisper-server, speaches ou LocalAI). La reconnaissance du navigateur n’est pas utilisée, car Edge envoie l’audio dans le cloud de Microsoft. Le texte reconnu peut être envoyé immédiatement.
- **Favoris.** Marquez un message avec le bouton de favori ou par le menu contextuel. Une barre apparaît à gauche. Le bouton dans l’en-tête ouvre les favoris du chat. « Favoris » en bas de la barre latérale liste ceux de tous les chats. Cliquez pour ouvrir le chat au message.
- **Palette de commandes** (`Ctrl+Shift+P`). Recherchez une action (nouveau chat, recherche, planification, mode de permissions, changement de modèle, export, archive, compression du contexte, corbeille, carnet, etc.) ou un paramètre. Les flèches sélectionnent et Entrée exécute. Un paramètre s’ouvre dans son onglet et est mis en évidence.
- **Raccourcis clavier** (`F1`). Tous les raccourcis sur une page. Vous pouvez changer ceux de la palette et de l’aide dans **Paramètres → Raccourcis clavier**. F1–F12 peuvent être utilisés sans Ctrl.
- **Flèche vers le haut.** Dans une zone de saisie vide, rappelle les messages précédents du chat, du plus récent au plus ancien. ↓ revient dans l’autre sens, comme dans un terminal. Le texte saisi reste en place. Désactivez dans **Paramètres → Général**.
- **Arrêter la réflexion.** Pendant que le modèle réfléchit, ce bouton apparaît sous la zone de saisie. L’onglet d’un sous-agent a son propre bouton, qui n’agit que sur lui. Celui du chat agit uniquement sur l’agent principal. Le flux de la réponse s’arrête, le tour se poursuit et la réflexion déjà reçue reste dans le chat. Choisissez la suite dans **Paramètres → Agent → Arrêt de la réflexion** :
  - **Automatique** (par défaut). Utilise « Terminer la réflexion » si elle fait partie de la réponse entre les balises `<think>` (llama.cpp), ou « Envoyer un message au modèle » dans les autres cas.
  - **Terminer la réflexion.** La réponse repart au modèle avec la réflexion fermée et une dernière phrase écrite en son nom (« L’utilisateur a arrêté ma réflexion… »). Le modèle poursuit cette réponse ou appelle un outil. Le serveur a déjà le contenu dans le cache et ne relit rien. Il doit pouvoir reprendre le dernier message du modèle. llama.cpp le permet sauf s’il a été lancé avec `--no-prefill-assistant`.
  - **Envoyer un message au modèle.** Un message est ajouté à la conversation avec la réflexion déjà produite et une demande d’agir immédiatement. Vous pouvez modifier le texte dans les paramètres. `{reasoning}` est l’emplacement de la réflexion. Le reste du chat demeure dans le cache du serveur.
  - **Désactiver la réflexion.** Comme auparavant, l’application ajoute un message et désactive la réflexion. Si le niveau de réflexion est au début de l’invite (Strata, gpt-oss), le serveur relit alors tout le contexte. Les trois premiers modes ne changent pas les paramètres de la requête.
- **Sous-sessions.** L’agent peut lancer une session distincte avec `start_session`, comme il confierait un travail à un collègue. Il rédige une consigne détaillée. Par défaut, le dossier est celui du chat ou l’un des dossiers de l’espace. Le lancement demande une autorisation comme toute autre action. La nouvelle session porte l’icône ↳ dans la liste et le bouton « Ouvrir la session » y accède depuis l’appel. `session_status` indique à l’agent son état et sa dernière réponse.
- **Sous-agents en arrière-plan** (**Paramètres → Sous-agents**, « Autoriser les sous-agents en arrière-plan », activé). Quand cette option est désactivée, `delegate_task` et `continue_subagent` n’ont pas de paramètre `background`. L’agent principal attend toujours le résultat, même si le sous-agent est défini pour l’arrière-plan. Avec un modèle local à un seul slot, les deux flux passent de toute façon l’un après l’autre. Les appels à d’autres modèles (`call_model`) continuent vers leurs propres serveurs.
- **Console du chat** (**Paramètres → Console**, activé). Le bouton de la barre du haut (ou ``Ctrl+` ``) ouvre l’onglet « Console ». Le shell de ce chat (PowerShell sous Windows, sinon pwsh ou bash) conserve le dossier, les variables et l’environnement activé entre les commandes. `Enter` exécute, `Shift+Enter` insère une ligne, `↑`/`↓` rappellent les commandes précédentes, `Ctrl+C` arrête la commande (le shell redémarre dans le même dossier), `Ctrl+L` efface l’écran. Lorsqu’une commande tourne, la ligne lui est envoyée en entrée, par exemple lorsqu’un programme attend quelque chose. L’agent :
  - voit, avec votre prochain message, les commandes exécutées depuis le précédent et leur sortie (`<terminal_activity>`, jusqu’à 6 000 caractères, commandes récentes d’abord). Cette fonction peut être désactivée.
  - lance les commandes avec `terminal_run`. Chaque commande demande une autorisation, comme `run_command`. Ses commandes sont marquées « agent » et l’onglet s’affiche sans prendre le focus. La console redémarre après 600 secondes au maximum.
  - lit toute la console avec `terminal_read`.
  La console est accessible dans un nouveau chat avant son premier message et s’ouvre dans le dossier choisi. Le premier message la rattache au chat créé et transmet à l’agent ce que vous y avez exécuté. Vous pouvez désactiver séparément les outils de console (« L’agent peut travailler dans la console »). Arrêter le tour arrête aussi la commande de l’agent. Supprimer un chat ferme sa console.
- **Clic droit.** Les zones de saisie proposent de couper, copier, coller et tout sélectionner. Il est possible de copier le texte sélectionné.
- **Sous-agents.** Chacun reçoit un onglet à côté de **Code**. Fermez-le avec la croix et rouvrez-le depuis la ligne au-dessus du chat. Pendant l’exécution d’un outil, l’en-tête contient « Arrêter l’outil en cours : nom ». Seul cet appel est interrompu. Le motif saisi est remis au sous-agent comme résultat de l’appel, et il poursuit sans lui. « Annuler » arrête le sous-agent entier. « Répondre maintenant » demande au sous-agent sa réponse tout de suite : l’outil en cours est arrêté, les appels d’outils suivants sont refusés, et il écrit son rapport à partir de ce qu’il a. Sa tâche n’est pas annulée.
- **Sessions.** Le menu contextuel permet de gérer le nom et la description, d’épingler, d’archiver, d’exporter, de déplacer dans un espace, de supprimer et d’« Utiliser » une session.
- **Sélectionner plusieurs chats.** Ctrl et clic sélectionnent un chat, Shift et clic la plage jusqu’au dernier chat sélectionné. Dès qu’une sélection existe, un clic simple sélectionne aussi. La barre qui apparaît permet d’archiver, de désarchiver, d’épingler, de déplacer dans un espace ou dans la corbeille (avec confirmation), de tout sélectionner parmi les chats visibles ou d’effacer la sélection. Échap efface aussi la sélection. Les chats en cours ne peuvent pas être envoyés à la corbeille. Un message le signale.
- **Corbeille.** Une session supprimée y entre avec son dossier moteur et son brouillon. Ouvrez la corbeille avec le bouton au-dessus de la liste des sessions et restaurez la session en un clic. Après 30 jours (**Paramètres → Général**), elle est supprimée définitivement. La base des chats est copiée chaque jour dans `backups`, dans le dossier de données. Sept copies sont conservées. La fenêtre liste pour chaque copie les chats absents à la fois de la liste et de la corbeille, et permet de les restaurer. La mémoire du moteur est reconstruite à partir des messages.
- **Export.** Choisissez Markdown pour lire ou partager, une page HTML autonome qui s’ouvre hors ligne dans n’importe quel navigateur (le Markdown est rendu par des copies intégrées de marked et DOMPurify), ou JSON pour réimporter. Le document distingue l’utilisateur, l’agent, les messages envoyés pendant le travail de l’agent et les messages automatiques. Les appels d’outils sont accompagnés de leurs arguments et résultats (tronqués à 20 000 caractères s’ils sont longs). Les sous-agents figurent dans une section séparée.
- **Rechercher dans tous les chats.** `Ctrl+K` cherche dans les noms et dans le contenu : vos messages, réponses de l’agent, appels d’outils avec arguments et résultats et conversations des sous-agents. Tous les mots recherchés doivent figurer au même endroit, sans tenir compte de la casse. Cliquez pour ouvrir la session et mettre le message en évidence.
- **Filtres de recherche.** Sous la recherche (`Ctrl+K`), « Favoris » limite aux messages marqués, « Erreurs d’outils » aux appels en échec. Filtrez aussi par période (aujourd’hui, 7 jours, 30 jours) et dossier de projet. Les filtres fonctionnent sans texte, par exemple pour afficher toutes les erreurs d’outils de la semaine.
- **Limite du tour** (**Paramètres → Agent**, désactivé). Après un délai fixé (30 minutes) ou un nombre d’appels de l’agent principal (100), une question apparaît avant l’appel suivant. Choisissez « Poursuivre », « Arrêter le tour » ou « Répondre maintenant sans outils » sur la carte ou les boutons Telegram. Une notification est aussi envoyée. « Poursuivre » accorde la même quantité de temps ou d’appels. Un texte libre prolonge également le tour et est transmis à l’agent. Réglez au même endroit la durée d’attente et la suite sans réponse.
- **Détection des boucles** (au même endroit, activé). Au troisième appel successif du même outil avec les mêmes arguments, l’agent reçoit une suggestion de changer d’approche. Au cinquième, le tour se met en pause et vous demande quoi faire. Sans réponse sous cinq minutes, l’agent est averti qu’il tourne probablement en boucle. Il cesse d’appeler les outils et explique ce qu’il a tenté et où il bloque. Pour un sous-agent, l’appel répété est directement refusé. Vous pouvez modifier les nombres et le délai.
- **Objectif : `/goal condition`**. L’agent commence aussitôt à travailler sur la condition et continue tour après tour. Après chaque tour, une vérification établit si l’objectif est atteint. S’il reste du travail, l’agent reçoit l’information et continue seul. Ce message porte « Vers l’objectif ». Quand l’objectif est atteint ou irréalisable, il est effacé. Le chat affiche le motif et une notification est envoyée.
  - `/goal` montre la condition, le temps, les tours, les vérifications et la dernière décision. `/goal clear` (ainsi que `stop`, `off`, `reset`, `none` ou `cancel`) efface l’objectif. Un nouveau `/goal` remplace l’ancien. Il y a un seul objectif par chat, conservé après le redémarrage.
  - Le panneau au-dessus de la zone de saisie présente la condition, l’état et la dernière vérification. Cliquez pour les détails, choisissez × pour effacer l’objectif ou « Poursuivre » pour reprendre.
  - L’objectif se met en pause jusqu’à votre prochain message si un tour est arrêté ou échoue, si l’agent n’a pas utilisé d’outil plusieurs tours de suite (3), si la limite de tours est atteinte (30, 0 pour aucune limite) ou si trois vérifications restent sans réponse. Tant que des commandes en arrière-plan ou des sous-agents travaillent, la vérification attend un tour à la fin duquel il ne reste rien en cours.
  - **Qui vérifie** (**Paramètres → Agent → Objectif**). Par défaut, le modèle du chat reçoit de nouveau sa dernière requête, avec les mêmes paramètres et outils, puis sa réponse et la question « L’objectif est-il atteint ? ». La réponse JSON indique l’état (atteint, non atteint ou irréalisable) et le motif. Un serveur qui a déjà le chat en cache ne lit que la question, qui n’entre pas dans la mémoire du chat. Ou choisissez un modèle dans « Autres modèles » pour un regard neuf. Il reçoit la conversation en texte.
  - La vérification voit seulement le chat et ne peut pas lancer de commande. Choisissez une condition vérifiable à partir de la sortie, comme « `npm test` réussit et les autres tests sont intacts ».
- **Tâches programmées** (**Paramètres → Planification des tâches**). Une invite se lance seule une fois à une date et à une heure, chaque jour, certains jours de la semaine ou toutes les N minutes (à partir de 5). Elle peut ouvrir un nouveau chat à chaque fois dans le dossier choisi ou un dossier temporaire, ou utiliser un chat existant. Si ce dernier est occupé, la tâche attend la fin du tour. Le message est marqué « Planifié : nom » et le chat à l’écran ne change pas. Chaque tâche a un interrupteur, « Lancer maintenant » et les heures du dernier et du prochain lancement. La planification fonctionne lorsque l’application est ouverte. Les exécutions manquées ne sont pas rattrapées. L’interrupteur général est au même endroit.
- **Disponibilité d’une commande en arrière-plan.** `run_command` accepte `wait_for`, une expression régulière sans distinction de casse pour reconnaître le texte qu’un serveur affiche quand il est prêt (par exemple `Listening on|ready in`), et `wait_timeout` (60 secondes par défaut, 600 au maximum). La commande se lance en arrière-plan et l’appel attend une ligne correspondante. Il renvoie `ready: true` avec cette ligne et la fin de la sortie ou `ready: false` avec le motif si la commande a pris fin avant ou si le délai a expiré. Si la commande échoue juste après un résultat positif, par exemple lorsque le shell répète la commande dans le message d’erreur, le résultat est quand même `ready: false`. L’agent n’a pas à deviner combien de temps attendre ou à interroger la sortie.
- **Commandes en arrière-plan.** Tant qu’une session en contient, « en arrière-plan : N » apparaît sous la zone de saisie. Cette icône ouvre la liste avec l’état, le temps, le code de sortie, la sortie et « Arrêter ». L’agent est informé de l’arrêt aussitôt ou avec votre prochain message. Si vous quittez alors que des commandes sont actives, l’application demande confirmation, car elles s’arrêtent avec le moteur. Quand l’agent indique en quelques mots à quoi sert une commande (« Serveur de développement du site »), ces mots servent de titre à la commande dans le chat, dans la liste « Commandes en arrière-plan » et sur la carte d’autorisation, et la commande elle-même reste toujours visible.
- **Question sans réponse.** Si vous ne répondez pas à `ask_user` dans le temps choisi (**Paramètres → Agent**, dix minutes par défaut, au moins une minute ou « Attendre la réponse »), la question est retirée et l’agent continue seul. À la fin, il indique ce qu’il a supposé. Un compte à rebours figure sur la carte. Les autorisations d’action ne sont pas concernées.
- **Notifications Telegram** (**Paramètres → Notifications**, désactivé par défaut). Indiquez le jeton de votre bot fourni par @BotFather et l’identifiant du chat. L’agent reçoit `send_notification` (texte, Markdown ou HTML de Telegram, avec repli en texte brut si le balisage est invalide) et la consigne de prévenir avant une action soumise à autorisation, avant une question et après une longue tâche. L’instruction énumère les outils qui demandent actuellement une autorisation. Si l’agent n’a pas prévenu, l’application vous avertit à l’arrivée de la question ou de la demande d’autorisation. L’application envoie le message et chiffre le jeton comme une clé API. Il ne va ni à l’agent, ni à la page, ni dans les chats. « Envoyer un test » vérifie la configuration.
- **Questions à choix.** `ask_user` accepte `options`, deux à six réponses courtes. Elles sont affichées comme boutons sur la carte et sont accessibles avec les touches 1–9 si le curseur n’est pas dans la zone de saisie. Un champ libre reste disponible. Dans Telegram, les boutons sont sous le message. Il est conseillé à l’agent de proposer des options lorsque plusieurs réponses sont possibles.
- **Réponses depuis Telegram** (mêmes paramètres, « Répondre aux questions de l’agent depuis Telegram », activé). La question (`ask_user`) arrive avec une possibilité de répondre ou des boutons d’options. Votre réponse est transmise à l’agent. Le chat indique « Réponse reçue via Telegram », et le téléphone reçoit « ✅ Réponse transmise à l’agent ». Si une seule question est ouverte, un message normal suffit aussi. `/skip` ou `-` passe la question, `/status` liste les questions en attente, `/help` (ou `/start`) affiche l’aide. Les commandes ne comptent pas comme réponses. Seuls les messages du chat configuré sont acceptés et uniquement tant que la question est ouverte. Les anciens messages et les réponses aux questions fermées ne sont pas transmis. Utilisez l’identifiant numérique du chat privé avec le bot. L’application interroge le bot uniquement tant qu’une question attend.
- **Autorisations depuis Telegram** (mêmes paramètres, « Autoriser les actions depuis Telegram », activé). Une demande arrive avec « ✅ Autoriser » et « ❌ Refuser », et le détail de l’action (commande, chemin ou outil). Le bouton s’applique uniquement à sa carte ouverte et fonctionne seulement si vous appuyez dessus dans le chat privé du bot. Une réponse dans l’application supprime les boutons sur le téléphone. Un ancien bouton signale que la question est déjà fermée. Le texte n’accorde pas d’autorisation. Si la fenêtre est au premier plan, le message part après 30 secondes et seulement avant toute réponse.
- **Notifications Windows** (**Paramètres → Notifications**, activé). Quand la fenêtre est réduite ou en arrière-plan, « Terminé : chat » affiche le début de la réponse et la durée du tour. « Votre agent a une question » ou « Autorisation requise » reste affiché jusqu’à fermeture. Cliquez pour ouvrir le chat. Il y a des interrupteurs par type, « Avec son » (désactivé) et « Afficher un test ». Elles viennent de l’app elle-même, avec son nom et son logo, et non du navigateur qui dessine la fenêtre.
- **Message pendant le travail de l’agent.** Par défaut, il attend la fin de l’étape en cours sans couper la réflexion. L’agent le reçoit après le prochain appel d’outil, ou immédiatement pendant la planification. Si l’agent rédige déjà sa réponse finale, le message lance le tour suivant et n’est pas perdu. Vous pouvez revenir à l’interruption immédiate dans **Paramètres → Agent**.
- **Récupérer le message.** Tant qu’un message envoyé pendant le travail attend la fin de l’étape, il est marqué « en attente de la fin de l’étape de l’agent » et a un bouton « Récupérer le message ». Le bouton retire le message du chat et le remet dans la zone de saisie. L’agent ne le reçoit pas. S’il l’a déjà pris, le message reste et l’application indique qu’il est trop tard. Les deux boutons, « Reprendre » et « Envoyer maintenant », sont sur le message lui-même, et un message repris revient avec ses images et ses fichiers.
- **Brouillons dans la liste des chats.** S’il reste du texte non envoyé, un crayon apparaît dans la liste, sauf lorsque le chat est ouvert. Désactivez-le dans **Paramètres → Apparence**.
- **Fichiers du tour et annulation.** Une réponse dont le tour a modifié des fichiers avec des outils d’écriture ou d’édition, y compris via ses sous-agents, a un bouton « Fichiers de ce tour ». La carte des modifications renvoie aux fichiers du tour précédent. La fenêtre affiche la liste des fichiers et leurs différences par rapport à l’état antérieur, ainsi que « Annuler ce tour », à cliquer deux fois. L’annulation restaure les copies faites par le moteur avant l’écriture et supprime les fichiers créés pendant le tour. Les tours suivants qui ont modifié des fichiers sont annulés avec lui, et leur nombre est indiqué. Le plan est vérifié d’abord en entier. Si une commande, un éditeur ou vous-même avez modifié un fichier après l’agent, l’annulation ne commence pas et rien n’est écrasé. Ce mécanisme ne copie ni n’annule les changements des commandes console. L’agent est informé de la restauration.
- **Annuler les modifications des commandes** (**Paramètres → Agent → Modifications de fichiers**, « Copier les fichiers avant les commandes console », activé). Avant `run_command`, l’application crée un instantané des fichiers du projet dans un dépôt Git caché du chat, dans son dossier moteur (`runtime/<id>/core/shadow.git`). Le `.git` du projet reste intact et le projet n’a pas besoin de son propre dépôt. Après la commande, l’application garde le contenu précédent des fichiers modifiés. « Annuler ce tour » restaure ainsi les modifications de commandes, par exemple un formateur, un générateur ou `git checkout`, supprime les fichiers créés et récupère les fichiers supprimés. Git doit être installé. Les commandes en arrière-plan ne sont pas suivies. Aucune copie n’est faite pour un dossier de plus de 20 000 fichiers, hors `node_modules`, `.venv`, `build` et dossiers similaires.
- **Révision par bloc** (au même endroit, désactivé). Avant `write_file`, `edit_file` ou `multi_edit` dans un fichier du projet, une carte montre les différences découpées en blocs. Cochez ou décochez chaque bloc et ajoutez un commentaire pour l’agent. Seuls les blocs acceptés sont écrits et l’agent sait lesquels ont été refusés. « Accepter tout » applique la modification complète, « Refuser tout » la rejette. Seulement pour l’agent principal. Par défaut la carte apparaît aussi en mode accès complet.
- **Connexion au serveur du modèle perdue** (**Paramètres → Connexion**, activé). Si le réseau ou le serveur interrompt un tour (absence de connexion, rupture, délai dépassé ou erreur 5xx), il reprend automatiquement après dix secondes, jusqu’à trois tentatives. Le nombre de tentatives et la pause sont réglables. Chaque tentative est marquée dans la réponse interrompue. La notification de fin n’arrive pas entre-temps.
- **Modèle de secours** (au même endroit, « Aucun » par défaut). Quand les tentatives sont épuisées, le chat poursuit le tour avec un profil d’« Autres modèles », utilisant son adresse, son modèle, son fournisseur et sa clé. La clé reste hors de la page. Une fois par minute, l’application vérifie le serveur principal. Dès qu’il répond, le tour suivant l’utilise de nouveau et le chat l’indique.
- **Répartition du contexte** (le panneau Statistiques) est l’extension intégrée `context-breakdown` dans `sim_gui/builtin_extensions`. Elle fonctionne dans le même environnement isolé que les extensions personnalisées et ne voit que le contexte, l’état et les statistiques du chat. Désactivez-la dans **Paramètres → Extensions** (« Intégrées »). Une barre et des lignes indiquent les messages et le nombre de résultats d’outils parmi eux, les schémas des outils intégrés et MCP, l’invite système, le catalogue des compétences, les fichiers de mémoire (instructions et notes du projet, carnet), la réserve avant la compression automatique et l’espace libre. Il est possible de déplier les listes d’outils et de fichiers de mémoire. Les outils différés qui attendent `tool_search` figurent à part, car ils n’occupent pas le contexte. Après chaque tour, le moteur estime la taille et la corrige à partir des réponses du serveur. « Compter exactement » utilise le tokenizer du serveur de modèle (`/tokenize` pour llama.cpp et Strata). « Compresser maintenant » est disponible au même endroit.
- **Extensions** (**Paramètres → Extensions**). Les extensions intégrées (« Répartition du contexte » et « Chronologie du tour ») sont actives au départ. Décochez-les pour les désactiver. Elles ne peuvent pas être supprimées. Un bloc personnalisé est un dossier `extensions/<id>` dans le dossier de données contenant `extension.json` et `block.js`. Le manifeste déclare un ou plusieurs emplacements : `activity` pour le panneau Statistiques, `panel` pour l’onglet Extensions du panneau latéral (épinglable), `tab` pour un onglet à côté de **Code**, `composer` pour une ligne sous la zone de saisie. Le bloc peut demander d’ouvrir son onglet (`AgentSim.openTab()`) et s’affiche seulement dans son propre cadre avec titre. Il tourne dans une fenêtre isolée (`extension.html`), sans réseau ni accès à l’application, à son jeton ou aux fichiers. Il ne reçoit que les données déclarées dans le manifeste (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). Les paramètres montrent lesquelles et mettent en évidence l’accès à la conversation. Activez une nouvelle extension en cochant sa case. Pour les boutons d’un bloc, l’application peut recalculer le contexte, le compter exactement ou le compresser dans le chat actif. Seules les actions déclarées dans le manifeste (`actions`) sont disponibles, indiquées dans les paramètres par « Peut : … ». Il existe trois exemples (`context-bars`, `tool-usage` et `context-line`, une ligne sous la zone de saisie qui ouvre son onglet au clic) et « Copier la documentation pour une IA ». Le format est décrit dans [docs/EXTENSIONS.en.md](EXTENSIONS.en.md) afin qu’une autre IA puisse écrire un bloc.
- **Conserver le contexte entre les messages** (**Paramètres → Agent**, désactivé). En mode `agent`, seul le texte final reste généralement dans l’historique après une réponse. Les appels d’outils et leurs résultats sont écartés, donc le contexte est plus court au prochain message. Si l’option est active, le tour complet est conservé, appels, résultats et réponse, sans les réflexions. Il survit à un redémarrage du moteur. L’agent se souvient des résultats, mais le contexte grandit plus vite. Pour les longs chats, la compression est utile.
- **Fenêtre des paramètres.** Redimensionnez-la par le coin inférieur droit, ou agrandissez-la avec le bouton ou un double-clic sur la barre de titre. La taille est mémorisée. Les onglets sont groupés dans Application, Modèle, Agent et Outils.
- **Recherche dans les paramètres.** Le champ au-dessus des onglets (`Ctrl+F` dans la fenêtre des paramètres) cherche par nom, description et onglet. Sélectionner un résultat ouvre son onglet et met le paramètre en évidence. Un paramètre différent de sa valeur initiale est marqué « modifié » et propose « réinitialiser ». L’infobulle montre la valeur par défaut venant de l’application ou de `config.ini` du moteur.
- **Onglets au-dessus du chat.** Les onglets du navigateur et des modifications restent de leur côté pendant le défilement, à gauche après **Code** ou à droite au bord. Choisissez le côté dans **Paramètres → Apparence → Onglets au-dessus du chat** ou via un clic droit sur l’onglet. Vous pouvez choisir « Épingler à gauche » ou « Épingler à droite » sur un onglet de sous-agent ou d’extension. Il ne défile plus avec les autres et perd sa croix. « Désépingler » le remet à sa place. Les sous-agents sont épinglés par nom dans tous les chats. La liste et les boutons de désépinglage sont dans les mêmes paramètres.
- **Modifications dans un onglet.** Le bouton encadré du panneau « Modifications », ou d’un diff ouvert, ouvre un onglet au-dessus du chat. À gauche figurent les fichiers de la session ou de Git avec le nombre de lignes. À droite, le diff sélectionné occupe toute la largeur. La liste suit les nouvelles modifications et le diff ouvert s’actualise quand le fichier change. Avec « Ouvrir les modifications dans un onglet » (**Paramètres → Apparence**), « Voir les modifications » mène aussi à cet onglet. Il reste ouvert quand vous changez de chat et montre les modifications du nouveau chat.
- **Un cache KV par chat** (**Paramètres → Connexion**, « Slots llama.cpp », désactivé). Chaque chat garde un slot sur le serveur (`id_slot` dans la requête). Les sous-agents occupent les slots libres, puis ceux des chats ouverts il y a longtemps. Si tous sont pris, le chat ouvert le moins récemment cède le sien. Utilisez `llama-server -np 4` pour avoir plusieurs slots. Le contexte est partagé entre les slots (`ctx-size / np` chacun), sauf si le serveur a été lancé avec `--kv-unified`. L’application demande le nombre au serveur (`/props` → `total_slots` ou `/slots`), sans se fier au fournisseur. Un serveur qui ne signale pas de slots, comme Strata, reçoit les requêtes comme avant. Le numéro du slot figure dans « Répartition du contexte ».
- **Taille de la fenêtre.** Elle se rouvre à l’endroit et à la taille de fermeture. Une fenêtre agrandie le reste. La position enregistrée est vérifiée selon les écrans connectés. La fenêtre mesure au moins 640×420, tient dans l’écran et reste visible en entier. Si son écran est déconnecté, elle se déplace au centre de l’écran principal.

## Statistiques et panneaux

**Statistiques de tous les chats** (**Paramètres → Statistiques**. Désactivez la page dans **Apparence → Dans le chat**). Sur 7, 30 ou 90 jours, consultez les tours, jetons lus et écrits, temps, part des invites lues depuis le cache et quantité perdue du cache. Le graphique journalier affiche les jetons lus ou écrits, le temps, les tours ou le cache, avec une infobulle sur les barres. Le tableau par modèle montre tours, jetons, temps, jetons/s sur le tour entier et cache. La page liste les tours les plus longs et les chats qui ont consommé le plus de jetons. Cliquez pour ouvrir le chat sur cette réponse. Le calcul porte sur l’agent principal et les données déjà enregistrées avec la réponse. Les réponses d’avant le comptage des jetons ne contribuent qu’au temps. Depuis cette version, la réponse enregistre son modèle. Les anciennes utilisent le modèle du chat.

**Chronologie du tour** est une extension intégrée avec son propre onglet au-dessus du chat. Désactivez-la dans **Paramètres → Extensions**. Les pistes sont « Modèle » (attente du modèle, lecture de l’invite, réflexion et génération), « Outils », « Vous » (attente de votre autorisation ou réponse) et une piste par sous-agent. Les barres sont disposées sur l’axe du temps, les appels parallèles sur des lignes distinctes. En haut figurent les derniers tours et leurs mini-barres, le total et la part de chaque activité, le temps « Autre » pour le moteur et l’application et la part des invites prises dans le cache du serveur. L’infobulle indique le début et la durée, ainsi que, pour la lecture de l’invite, la part tirée du cache et le motif d’une perte. Zoomez avec « − », « Ajuster à la largeur », « + » ou Ctrl et la molette. Le tour en cours s’actualise seul.

Sous la zone de saisie se trouvent l’anneau d’occupation du contexte, les jetons et la vitesse. Cliquez pour ouvrir les statistiques : contexte, temps de travail, vitesse, jetons d’entrée et de sortie, nombre d’appels et modifications de fichiers. Le temps de travail inclut l’attente d’un outil ou d’une autorisation. La vitesse compte uniquement la génération, sans attente des outils ni lecture de l’invite.

Pour Strata, « Serveur du modèle » apparaît en dessous à partir de `/metrics`. Il montre ce que fait le modèle (lecture de l’invite avec barre et pourcentage, réflexion ou écriture), les vitesses de génération et de lecture, la proportion de brouillons acceptés et d’accès au cache réussis, la charge GPU, la mémoire vidéo, le processeur, la RAM et un graphique de vitesse. La phase est aussi dans la ligne d’état sous la saisie. Pendant le travail, les données sont rafraîchies toutes les 1,5 secondes. Un serveur sans `/metrics` est interrogé rarement et n’a pas ce panneau.

Le fournisseur « Auto » interroge `/health`. Si la réponse contient `"service": "strata"`, le moteur se comporte comme pour Strata et envoie `reasoning_effort` (low/medium/high ou `none` sans raisonnement). Sinon une adresse avec `/v1` est traitée comme llama.cpp, comme auparavant. Le fournisseur sélectionné et le niveau de raisonnement sont visibles dans le panneau d’activité.

**Paramètres de génération** se trouve dans **Paramètres → Génération**. En tête, les préréglages (« Valeurs par défaut du serveur », « Précis », « Équilibré », « Créatif », qui ne changent que température, top-p, top-k et min-p) et le résumé de chaque requête. En dessous, les cartes « Aléa », « Répétition » et « Longueur et reproductibilité ». Chaque paramètre a un curseur avec sa valeur exacte et un interrupteur « valeur personnalisée ». Désactivé, le paramètre n’est pas envoyé et la ligne indique en gris la valeur du serveur (depuis `/props` pour llama.cpp et Strata). Dans « Avancé », d’autres champs JSON peuvent être saisis, avec validation à la frappe. `messages`, `model`, `tools` et `stream` ne sont pas modifiables. Les valeurs sont injectées dans chaque requête (tour principal, planification, sous-agents, reprise après « Arrêter la réflexion ») et remplacent celles du moteur. La pénalité de répétition est envoyée aussi bien comme `repetition_penalty` que comme `repeat_penalty` (nom llama.cpp). Les changements s’appliquent au prochain message sans redémarrer le moteur.

« Une requête au modèle à la fois » (**Paramètres → Connexion**, activé par défaut) met en file les demandes de génération de tous les chats, sous-agents et phases du tour via un fichier de verrou commun dans le dossier de données. « En attente de la disponibilité du modèle » apparaît alors sous la zone de saisie. Les listes de modèles et les vérifications d’état ne passent pas par cette file.

La taille de contexte est lue auprès du serveur au démarrage de la session. Pour llama.cpp et Strata elle vient de `/props` ou `/slots` (contexte réellement alloué, sans utiliser `n_ctx_train` de la liste de modèles), pour les autres de `/v1/models`, pour Ollama de `/api/show`.

Le chat reste en bas jusqu’à ce que vous remontiez, puis suit de nouveau le bas quand vous y revenez. Les appels déroulés, les images et la croissance de la zone de saisie n’interrompent pas le suivi.

Les blocs de code `svg` et `html` peuvent être affichés avec leur rendu. Le bouton voisin de « Copier » remplace le code par son résultat, avec animations et scripts. Le rendu a lieu dans un cadre isolé (`sandbox="allow-scripts"` sans origine partagée). Il ne peut atteindre ni la fenêtre de l’application, ni son jeton, ni les services HTTP locaux. Il peut seulement charger des ressources HTTPS.

Le menu **Options** sous la zone de saisie regroupe les interrupteurs « Planification » et « Recherche » (en mode `agent`) et le réglage « Invite système » de la discussion, et le nombre affiché sur son bouton indique ce qui y est activé : la recherche et une invite système choisie. « Planification » active ou désactive une phase de planification distincte dès le message suivant, sans redémarrage du moteur. Le plan apparaît sous l’étape `planning` parmi les appels. Le nombre dans **Paramètres → Agent** reste la valeur de secours. Vous pouvez y désactiver la détection automatique.

Une fois la réponse prête, tout ce qui précède le texte final (texte intermédiaire, réflexion, appels) se replie dans « Travail · temps · N appels ». Cliquez pour déplier. La carte des fichiers modifiés se ferme avec la croix et le bouton dans l’en-tête du chat la réaffiche.

L’épingle place l’onglet actuel du panneau à côté du chat. Vous pouvez en épingler plusieurs. La flèche dans l’en-tête place chaque onglet à gauche ou à droite.

## Outils, MCP et autorisations

**Paramètres → Outils** affiche tous les outils avec descriptions, recherche et interrupteurs. L’application récupère la liste du moteur en arrière-plan et la conserve en cache sans créer de chat. Le moteur répond même si le serveur de modèle est arrêté.

**Paramètres → Serveurs MCP :**

- L’application est livrée avec trois serveurs. **network** donne à l’agent accès à Internet via `http_request` (pages sous forme de texte épuré, JSON, redirections, proxys et sessions avec cookies), `dns_lookup` et `check_internet`. Il est activé après la configuration du premier lancement, sauf si vous le décochez à ce moment-là. **browser** pilote votre navigateur Chrome ou Edge. Vous pouvez observer son activité dans le panneau de droite. **desktop-pilot** voit le bureau et interagit avec lui sur Windows et Linux. Ces deux serveurs restent désactivés jusqu’à ce que vous les sélectionniez.
- Ajoutez un serveur par formulaire ou collez du JSON avec la clé `mcpServers`. Modifiez, supprimez ou restaurez des serveurs.
- Consultez l’état, l’erreur et les outils d’un serveur. Le redémarrage s’applique à la session active. Sans session, le serveur est vérifié en arrière-plan.
- Cochez « Sans confirmation » pour un outil ou autorisez tout le serveur. Même dans ce cas, vous pouvez décocher un outil afin qu’il continue de demander.
- Définissez des règles pour des appels particuliers avec correspondance exacte des arguments.

Créez aussi une règle depuis la carte d’autorisation avec **Toujours autoriser cet outil** ou **Toujours autoriser cet appel**. Elle prend effet immédiatement dans les sessions ouvertes. Les réglages sont stockés dans Desktop. Le fichier du moteur reste intact.

**Toujours refuser**, sur la carte, bloque au choix l’outil, les commandes qui commencent de la même façon (`run_command(git push*)`) ou ce chemin. La règle est ajoutée à `deny` (**Paramètres → Autorisations**), agit aussitôt dans les sessions et refuse l’appel actuel.

**Hooks** (**Paramètres → Hooks**, désactivé) sont des commandes exécutées avant ou après l’appel d’un outil dont le nom correspond à une expression régulière (`write_file|edit_file`, `run_command`, `mcp__.*`). La commande tourne dans le dossier du projet et reçoit l’appel en JSON sur l’entrée standard (`event`, `tool`, `args`, puis `result` après l’appel). Avant l’appel, le code 0 poursuit, et le JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` peut décider ou changer les arguments. Le code 2 refuse avec le motif lu dans stderr. Après l’appel, le code 2 transmet stderr à l’agent pour correction, par exemple si un linter a échoué. Avec le code 0, `{"message": "..."}` est également transmis. En cas d’autre code ou de dépassement de délai, l’application l’indique et continue. « allow » ne passe pas outre une règle de refus dans les autorisations. La documentation complète se trouve au même endroit.

**Profils de paramètres** (**Paramètres → Profils**). Enregistrez les réglages de connexion et d’agent sous un nom (« Local, un slot », « Cloud, rapide ») et appliquez-les en un clic dans les paramètres ou via le sélecteur sous la saisie. L’astérisque signale un changement depuis l’application. Le profil comprend serveur, modèle, paramètres de génération, modes, sous-agents, MCP, limites et une copie chiffrée de la clé API qui n’est pas transmise à la page. L’application d’un profil agit comme un changement de réglages. Les chats l’utilisent au message suivant.

**Outils MCP en arrière-plan** (**Paramètres → Serveurs MCP**, désactivé). Chaque outil MCP reçoit `run_in_background` comme une commande en arrière-plan, et l’agent reçoit un bref indice. L’appel est contrôlé et autorisé comme d’habitude. Les règles, « Sans confirmation » et la carte voient seulement les arguments de l’outil. Puis l’appel tourne seul. L’agent obtient immédiatement un numéro de tâche et continue. À la fin, il reçoit le résultat comme pour une commande d’arrière-plan. L’appel est visible sous la saisie parmi les tâches en cours (« MCP serveur/outil … ») avec « Arrêter ». `task_output`, `task_wait` et `task_stop` fonctionnent pour lui aussi. Après une heure, un appel inachevé est annulé. Les images ne sont pas conservées dans le résultat en arrière-plan. Pour les obtenir, utilisez un appel normal. `ask_user` ne fonctionne pas en arrière-plan. Le réglage prend effet au prochain message, lorsque le moteur redémarre.

**Paramètres → Autorisations** définit le mode et vos règles `allow`, `ask` et `deny` au format `run_command(git status*)`. Une règle de refus prime sur les autres.

Outils de l’agent :

| Outil | Action |
| --- | --- |
| `agent_pause` | Attend jusqu’à 300 secondes par appel et 900 secondes par tour. Le chat montre un compte à rebours et « Reprendre maintenant ». « Arrêter » met fin à l’attente. |
| `mcp_restart`, `mcp_status` | Redémarrent les serveurs MCP choisis ou vérifient leur état sans redémarrer l’agent. |
| `session_mcp` | Connecte votre propre serveur MCP pour la session, via un script Python des dossiers du projet ou une adresse HTTP `localhost`, de bouclage ou de réseau privé. Les commandes add, restart, disable et remove s’appliquent seulement aux serveurs créés par la session. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Carnet partagé : recherche par mots, lecture complète par pages, édition d’un passage, ajout de texte et changement de nom. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Uniquement en mode « Recherche » : lancer plusieurs requêtes à la fois, lire les pages en texte nettoyé et conserver hors du contexte des observations accompagnées de citations. Voir « Recherche ». |
| `send_notification` | Envoie un message sur votre téléphone via votre bot Telegram, avant une action soumise à autorisation, avant une question ou après une longue tâche. Disponible uniquement si les notifications sont activées. |

## Recherche

Le mode **Recherche** s’adresse aux questions qui demandent des sources. L’agent lance plusieurs requêtes à la fois, lit les pages trouvées, prend des notes avec des citations et joint à sa réponse des liens vers ce qu’il a lu. Activez ou désactivez ce mode dans le menu **Options** sous la zone de saisie (en mode `agent`) ou dans **Paramètres → Recherche**, où se trouvent aussi les profils et les services de recherche. Le changement s’applique dès le prochain message.

- **Profils** : le profil définit le but de la recherche. L’application en propose six : Général, Technique, Scientifique, Comparaison, Actualités et OSINT. Vous formulez le but dans vos propres mots et choisissez la profondeur (Rapide, Normale ou Approfondie), qui détermine le nombre de sources et de séries de recherches. Vous choisissez aussi la forme de la réponse (Réponse courte, Rapport détaillé, Tableau comparatif ou Votre modèle), les sources intégrées, les sites prioritaires ou exclus, la langue de recherche, la priorité éventuelle des fichiers du projet sur le Web et l’enregistrement éventuel de la réponse dans le dossier `research` du projet. Vous pouvez modifier un profil intégré, le réinitialiser en un clic ou ajouter le vôtre. Quand la recherche est activée, le menu « Options » affiche le profil en cours et permet d’en changer directement.
- **Plan de recherche.** Avant la première recherche d’une discussion, l’agent affiche une carte : comment il a compris votre question, ce qu’il va établir, ses premières requêtes, ce qu’il suppose et où il cherchera. Cliquez sur **Lancer**, choisissez une autre profondeur pour cette recherche ou écrivez ce qu’il faut changer. La recherche ne fonctionne pas tant que vous n’avez pas répondu. Les questions suivantes de la même discussion se passent de carte, sauf si l’agent y voit un nouveau sujet. Le même plan est envoyé sur Telegram et sur vos canaux, où une réponse lance la recherche ou la modifie. Si un délai est fixé pour les questions de l’agent et qu’il expire, l’agent poursuit selon son plan. Les exécutions sans utilisateur (planification, webhook, schéma) n’ont pas de plan. L’interrupteur « Afficher le plan avant la recherche » du profil le désactive.
- **Services de recherche** : ils déterminent où l’agent cherche. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub et Stack Overflow sont intégrés et ne demandent pas de clé. Un service utilisé « pour chaque requête » répond par défaut. Avec « quand l’agent le désigne », il répond uniquement à cette condition. Dans chaque profil, cochez les services intégrés à utiliser.
- **Service personnel.** Il suffit d’une adresse contenant `{query}` à la place des termes à chercher : votre instance SearXNG (`http://127.0.0.1:8080/search?q={query}&format=json`), une API payante ou le moteur interne d’un site. Des formulaires préremplis sont disponibles pour SearXNG, Brave Search, Tavily, Google, Kagi et Exa. Les autres paramètres sont `{count}`, `{freshness}`, `{lang}` et `{key}`. Un paramètre dont la valeur reste vide est omis de la requête. La réponse peut être du JSON, un flux Atom ou RSS, ou une page de résultats. Pour le JSON, l’application repère la liste des résultats, mais vous pouvez indiquer les champs sous « Détails de la requête et de la réponse ». « Tester » lance une requête et affiche ce que le service renvoie. Vos services utilisés pour chaque requête répondent en premier. Les services intégrés prennent le relais si nécessaire.
- **Clés.** La clé d’un service est protégée lors du stockage, comme la clé API. Elle est envoyée uniquement à l’hôte du service, même en cas de redirection vers un autre hôte. Ni la page ni l’agent n’y ont accès.
- **Outils.** Dans ce mode, l’agent dispose de `web_search` (jusqu’à six requêtes par appel auprès du service par défaut ou des services qu’il désigne, avec une période et une langue si nécessaire), de `read_pages` (jusqu’à huit pages à la fois en texte nettoyé, ou seulement les passages se rapportant à une question), de `research_note` et de `research_notes`. Ces outils fonctionnent en lecture seule et ne demandent pas d’autorisation. Les fichiers PDF sont lisibles si le paquet `pypdf` est installé dans l’environnement Python de l’application. Vos serveurs MCP restent disponibles.
- **Adresses déjà rencontrées uniquement.** `read_pages` n’ouvre une adresse que si elle figure dans les résultats de recherche, sur une page lue, dans le résultat d’un autre outil ou dans votre message. Une adresse inventée par le modèle est refusée. Une page ne peut pas diriger l’agent vers votre réseau local : pour qu’une adresse de ce réseau puisse être ouverte, vous devez la fournir vous-même. Les sites exclus ne sont ni affichés ni ouverts.
- **Notes avec citations.** `research_note` enregistre une observation, son adresse et les mots exacts de la page. L’application compare la citation au texte de la page et prévient l’agent si elle ne l’y retrouve pas. Les notes sont conservées hors du contexte, dans le dossier de la discussion (`research-notes.json`). Elles subsistent après la compression du contexte et l’agent reçoit alors un rappel pour les relire.
- **Sources.** Une discussion qui a fait une recherche reçoit l’onglet **Sources** dans le panneau latéral. Il liste chaque page lue par l’agent, avec des marques : lue, utilisée dans la réponse, combien de notes la citent et combien de leurs citations ont été trouvées sur la page (✓) ou non (✗). Une page citée par une note mais jamais lue est signalée elle aussi. En dessous figurent les notes avec leurs citations et les requêtes envoyées. Un clic sur une source ouvre la page dans le navigateur ; « Copier en Markdown » et « Enregistrer dans un fichier » fournissent toute la liste sous forme de document avec liens.
- **Liens jamais rencontrés.** Si la réponse contient un lien qui n’est apparu nulle part pendant la recherche, un avis dans la discussion vous le signale pour vérification.
- **Destination des requêtes.** Les requêtes sont envoyées aux services sélectionnés et les pages sont chargées depuis cet ordinateur. Si aucun service n’est coché, l’agent mène ses recherches à partir des fichiers du projet et de vos serveurs MCP.

## Expérimental

**Paramètres → Expérimental** regroupe des fonctions à l’essai. Chacune est désactivée tant que vous ne l’activez pas et peut changer ou disparaître.

- **Écritures étrangères dans les réponses.** Les modèles locaux glissent parfois un mot chinois, un mot en cyrillique ou une virgule pleine chasse dans une réponse rédigée dans une autre langue. L’application reconnaît un tel mot d’après ce que vous écrivez dans la discussion : une écriture dans laquelle vous écrivez est la vôtre, un lecteur du chinois garde donc ses caractères. Une citation de la conversation, une traduction après deux-points, du code et une ligne à part ne sont pas touchés. « Signaler seulement » énumère sous la réponse ce qui a été trouvé. « Retirer » coupe la réponse juste avant un tel mot et laisse le modèle reprendre à cet endroit : le mot n’arrive ni dans la discussion ni dans l’historique, et la ponctuation pleine chasse est remplacée sur place par la ponctuation ordinaire. Un mot que le modèle écrit de nouveau au même endroit reste, et l’avis sous la réponse le signale.
- **Lettres d’apparence identique dans les appels.** Avec « Retirer », un appel dont le nom de fichier ou la commande contient des lettres d’un autre alphabet qui ressemblent à leurs voisines (`соnfig.py` avec un « о » cyrillique) est retenu une fois, avec le nom tel qu’il était probablement voulu. Le même appel répété s’exécute, de même qu’un appel pour un fichier qui porte réellement ce nom.
- **Reprise d’une réponse coupée.** « Par la réponse elle-même » exige un serveur qui poursuit une réponse commencée, comme llama.cpp : rien n’est relu. « Par une note au modèle » fonctionne avec tout serveur. Les statistiques comptent ces mots par modèle.

## Carnet et instructions

Le **Carnet** est la mémoire personnelle à long terme de l’agent pour toutes les sessions. Il contient des informations sur vous et vos projets, des faits vérifiés sur les outils, des erreurs et des conclusions. Seules les règles de tenue du carnet entrent dans l’invite système. Les titres sont transmis avec votre premier message puis quand la liste change. Auparavant, les titres figuraient dans l’invite système, et une nouvelle note obligeait le serveur à relire tout le contexte. Rétablissez ce comportement dans **Paramètres → Agent** (« Titres du carnet dans l’invite système »). L’agent demande lui-même le texte des notes. Avec « Joindre des notes aux messages », les notes contenant des mots similaires sont jointes automatiquement. Le panneau latéral affiche les notes et permet de les modifier ou de les supprimer. Par défaut, l’agent tient le carnet sans autorisation. Activez les demandes dans **Paramètres → Agent**.

**Compétences** (**Paramètres → Compétences**). Une compétence est un dossier avec `SKILL.md` et les champs d’en-tête `name`, `description` et éventuellement `disable-model-invocation`. Installez-la avec « Depuis un dossier… », « Depuis un ZIP… » ou un lien GitHub vers un dépôt (`https://github.com/owner/repo`), un de ses dossiers (`…/tree/main/skills/name`) ou `SKILL.md` lui-même. Seuls les dossiers de compétences sont téléchargés. Si Git est installé, l’application clone avec `--depth 1 --filter=blob:none --sparse` et utilise `sparse-checkout` pour les dossiers nécessaires. Elle prend la liste dans l’arborescence sans télécharger les fichiers. Sans Git, elle lit l’arborescence via l’API GitHub et télécharge les fichiers des compétences seulement. Si la source contient plusieurs compétences, toutes celles qui conviennent sont installées, et les autres sont signalées comme ignorées. Un nom existant n’est écrasé qu’avec « Remplacer ». L’application copie les fichiers sans exécuter leur contenu. Elle vérifie que les entrées d’archive restent dans le dossier, et limite la taille et le nombre de fichiers.

Dans « Où installer », choisissez le **dossier de test** (`skills-test` dans le dossier de données, choix par défaut), le dossier principal `~/.agent_sim/skills`, le dossier du moteur `agent_sim/skills` ou **un dossier personnalisé** avec « Choisir un dossier ». Le moteur utilise le dossier de test ou personnalisé comme emplacement supplémentaire. Vous pouvez tester une compétence dans un chat, puis l’installer dans le dossier principal. La liste montre la source de chaque compétence. Si une compétence du même nom et de priorité plus élevée (principal > test > moteur) la masque, la mention « masqué » apparaît. Vous pouvez lire `SKILL.md`, ouvrir le dossier ou supprimer la compétence en deux clics. Les compétences du dossier moteur ne peuvent pas être supprimées depuis l’interface. Le moteur lit les compétences au démarrage, donc les changements prennent effet au prochain message.

**Deux mémoires pour l’agent.** Le carnet contient les informations valables d’un projet à l’autre : qui vous êtes, vos préférences et votre environnement, le comportement des outils, où chercher et les enseignements avec leurs causes. Les résultats d’outils, journaux, versions et erreurs ponctuelles en sont exclus parce qu’ils vieillissent et qu’une erreur unique peut ne pas se reproduire. Pour un projet, l’agent consigne dans `AGENTS.md` (ou le fichier `Agent.md` ou `CLAUDE.md` existant) la structure, les étapes de build et de vérification, le contexte de la tâche, les méthodes trouvées et les pièges. Si le fichier existe, l’agent reçoit la consigne de le lire avant de travailler. Sinon il doit le créer lorsqu’il a quelque chose à conserver. Désactivez cette fonction avec « L’agent tient des notes sur le projet » dans **Paramètres → Agent**. L’invite contient seulement l’information sur l’existence du fichier, de sorte que ses modifications ne vident pas le cache de l’invite.

**Un carnet pour chaque projet** (option « Carnet du projet » activée dans **Paramètres → Agent**). En plus du carnet partagé, l’agent tient un carnet pour le projet en cours. Il y consigne ses découvertes sur le code et la tâche, ses décisions et leurs raisons, l’emplacement des éléments utiles, le travail accompli et ce qui reste à faire. Les notes subsistent après la compression du contexte et dans les discussions ultérieures du même projet. Une discussion ouverte dans un arbre de travail utilise le carnet du projet correspondant. `AGENTS.md` reste le petit guide conservé dans le projet. Le carnet se trouve dans le dossier de données de l’application et n’ajoute aucun fichier au projet. Si les deux carnets sont activés, leurs outils acceptent le paramètre `scope` (`project` ou `global`). La recherche porte sur les deux carnets et les titres des deux accompagnent votre message. Dans la fenêtre du carnet, vous pouvez basculer entre « Tous les projets » et « Ce projet ».

Les **Instructions du projet** sont les règles de `AGENTS.md` (ou `Agent.md` ou `CLAUDE.md`) : comment construire le projet, quel style adopter et quoi laisser intact. Dans la fenêtre, vous pouvez lire le fichier, le créer, l’écrire à la main ou le demander à l’agent. L’ajout au contexte s’active là ou dans **Paramètres → Agent**. Son texte entre dans le prompt système tel qu’il était au début de la discussion. Si le fichier change ensuite, l’agent reçoit les changements avec votre message suivant, et le serveur garde son cache de la conversation.

## Langues, raccourcis et fréquence d’affichage

L’interface est traduite en 15 langues : anglais, russe, ukrainien, polonais, allemand, français, espagnol, portugais, chinois, coréen, vietnamien, hindi, bengali, arabe et ourdou. Les traductions sont dans [sim_gui/frontend/locales](../sim_gui/frontend/locales), avec `en.json` comme source. Pour ajouter une langue, copiez `en.json`, nommez le fichier par son code, par exemple `pt-BR.json`, traduisez les valeurs et renseignez le nom dans `languageName`. Après le lancement, la langue apparaît dans les paramètres. Une clé absente provient du dictionnaire anglais. Les pluriels sont des objets dont les clés représentent les formes de la langue (`one`, `few`, `many`, `other`, plus `zero` et `two` en arabe). `errors` traduit les messages Python.

Outil de traduction [scripts/locales.py](../scripts/locales.py) :

- `python scripts/locales.py check` vérifie que chaque langue contient toutes les chaînes de `en.json`, les mêmes substitutions `{...}` et les formes du pluriel requises. Un test fait la même vérification.
- `python scripts/locales.py missing <folder>` produit un fichier par langue contenant en anglais les chaînes à traduire séparément.
- `python scripts/locales.py merge <folder>` réintègre les fichiers traduits et remet les clés dans l’ordre de `en.json`.

Les cartes d’autorisation et les autres textes du moteur (questions, notifications et texte de la console) sont dans la langue de l’interface. La carte affiche les détails de l’appel, avec l’outil, ses arguments et le diff du fichier. Les indications du moteur sur les touches servent d’aide sur les boutons. Le texte de droite à gauche (arabe et ourdou) est lisible dans les messages et la saisie quelle que soit la langue. L’interface elle-même n’est pas encore inversée pour ces deux langues.

Modifiez les combinaisons dans **Paramètres → Raccourcis clavier**. Par défaut :

- `Enter` envoie un message ou une précision sur la tâche actuelle.
- `Shift+Enter` insère une nouvelle ligne.
- `Ctrl+N` ouvre une nouvelle session dans l’espace courant.
- `Ctrl+K` cherche dans les sessions et leurs contenus.
- `Ctrl+B` masque ou affiche la barre latérale.
- `Ctrl+,` ouvre les paramètres.
- `Ctrl+Shift+E` ouvre le panneau du projet.
- `Ctrl+P` arrête le tour en cours.
- `Escape` ferme un menu ou une boîte de dialogue, ou efface la sélection de chats.
- `Ctrl+Shift+P` ouvre la palette de commandes.
- `F1` ouvre l’aide des raccourcis clavier.
- `Ctrl+F` dans la fenêtre des paramètres cherche dans les paramètres.
- `Alt+↑` / `Alt+↓` passent au message précédent ou suivant.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` passent à l’onglet suivant ou précédent au-dessus du chat.
- ``Ctrl+` `` bascule entre le chat et sa console, y compris dans un nouveau chat.
- `↑` / `↓` dans un champ vide rappellent des messages précédents.
- `1`–`9` choisissent une réponse à l’agent lorsque le curseur est en dehors de la saisie.
- `Ctrl+click` et `Shift+click` sur les chats permettent d’en sélectionner plusieurs.

La fréquence de rafraîchissement du flux (5–60 images/s) se règle dans **Paramètres → Apparence**.

Tapez `/` pour voir la commande `/goal` (voir « Objectif ») et les commandes du moteur initial : `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session` et `/subagents`. Arrêtez le tour actif avant d’exécuter une commande. Le texte ordinaire est envoyé comme précision à la tâche.

## Fenêtre de l’application et rendu

L’interface s’ouvre dans une fenêtre d’application Chrome sans onglets ni barre d’adresse. Sans Chrome, elle utilise Edge fourni avec Windows. Choisissez manuellement via `--browser chrome` ou `--browser edge`. Chrome passe en premier parce qu’Edge ajoute des éléments sur les pages : bouton Copilot pendant la saisie, menu à la sélection et propositions de traduction. Ils sont désactivés dans le profil séparé de l’application, mais les mises à jour peuvent les réactiver. Votre navigateur habituel et ses réglages restent intacts. Python reste le backend. Les processus d’agents, fichiers, paramètres et clés fonctionnent comme avant. La page est reliée à Python par un WebSocket local sur `127.0.0.1`, avec jeton à usage unique et vérification d’origine. Fermer la fenêtre quitte l’application sauf si « Continuer après la fermeture de la fenêtre » est activé (**Paramètres → Icône de notification**). La fenêtre demande confirmation si des agents tournent.

Ce choix évite le compromis entre vitesse et sûreté du rendu dans Qt WebEngine :

| Fenêtre 2546×1318 (écran 4K, 150 %) | Du clic à l’écran : paramètres | Panneau | Défilement | Mémoire vidéo |
| --- | --- | --- | --- | --- |
| Qt, rendu logiciel | 709 ms | 230 ms | saccadé | 0 Mo |
| Qt, GPU (D3D11 ou Vulkan) | 70 ms | 58 ms | fluide | **fuite de 12,7–25 Mo par image** |
| Edge | moins de 16 ms | moins de 16 ms | 144 images/s, p95 7,3 ms | 290 Mo, stable |

La fuite se reproduit dans un `QWebEngineView` vide avec Qt 6.10.3 et 6.12.0, ainsi qu’en QML `WebEngineView`. Elle provient donc de Qt WebEngine lui-même. En 24 secondes d’animation elle a occupé 15 Go. Sur Edge, 30 secondes de flux et de défilement continus ont ajouté 5 Mo de mémoire vidéo.

**Paramètres → Apparence → Accélération matérielle** désactive le GPU pour laisser la mémoire à un modèle local. L’interface est alors plus lente.

La solution de repli est une fenêtre Qt intégrée avec rendu logiciel. Elle se lance automatiquement sans Edge ni Chrome, ou avec `--qt-window`. `tests/qt_vram_runner.py --backend auto` vérifie si la fuite a été corrigée dans une nouvelle version de Qt. `AGENT_SIM_GPU=1` active le GPU dans cette fenêtre pour ce test uniquement.

Autres améliorations : les indicateurs s’animent par étapes, le flux transmet seulement les changements, Markdown ne reconstruit que la fin inachevée de la réponse, l’écriture SQLite sort du thread Qt et les lignes des groupes d’outils repliés apparaissent à la première ouverture.

## Icône de notification et icônes personnalisées

**Paramètres → Icône de notification.** L’icône Workroom Agent près de l’horloge est activée par défaut. Cliquez pour afficher la fenêtre. Le menu contient « Afficher Workroom Agent », nouveau chat, paramètres, état des agents (au travail, en attente de réponse ou de commandes en arrière-plan), éléments personnalisés et « Quitter Workroom Agent ». Si des agents travaillent, quitter nécessite une confirmation.

- **Continuer après la fermeture de la fenêtre** (désactivé). Les agents et les tâches programmées continuent une fois la fenêtre fermée. Rouvrez la fenêtre depuis l’icône. Les réponses et questions arrivent en notifications.
- **Vos éléments de menu** ont un nom et une action : ouvrir un chat avec du texte dans la saisie, lancer une tâche programmée, ouvrir un lien (http/https) ou un dossier, ouvrir un onglet de paramètres ou un chat. Une commande pour une fenêtre fermée est exécutée quand elle s’ouvre.
- **Un deuxième lancement** affiche la fenêtre en cours au lieu d’ouvrir une deuxième copie.

**Paramètres → Icônes.** Remplacez par vos SVG les icônes de la barre latérale, sous la saisie, dans les menus, les messages et les paramètres. Le **Logo de l’application** devient l’icône de la fenêtre, de la barre des tâches, de notification et de l’onglet. Il remplace l’étincelle dans l’application. Seules les formes sont importées (jusqu’à 64 Ko). Scripts, styles, liens externes et gestionnaires d’événements sont ignorés. Les couleurs du fichier sont conservées. Une icône sans couleur prend celle du texte. « Rétablir l’icône standard » et « Rétablir toutes les icônes standard » annulent les remplacements.

## Paramètres et données

L’interface stocke ses réglages à part de la CLI. Sous Windows, ouvrez le dossier de données via **Paramètres → À propos → Ouvrir le dossier de données**. Le chemin Qt par défaut est `AppLocalDataLocation`, en général `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # paramètres et clé protégée de l’interface
├── agent-sim.log           # sortie au lancement sans console (journal précédent : agent-sim.old.log)
├── agent-sim.ico           # icône du raccourci depuis « À propos »
├── sessions.sqlite3        # historique, blocs de réponse, brouillons et métadonnées
├── interface-profile-*/    # profil de fenêtre distinct : taille et position
├── notebook.sqlite3        # carnet de l’agent partagé
├── projects/               # carnet de l’agent pour chaque projet (<id>/notebook.sqlite3)
├── tool_catalog.json       # cache de la liste d’outils
└── runtime/
    └── <session-id>/
        ├── project.txt     # chemin d’exécution distinct du projet
        ├── memory.json     # instantané de la mémoire du moteur d’origine
        ├── owned-mcp.json  # serveurs MCP créés par l’agent dans cette session
        ├── research-notes.json # résultats de recherche avec leurs citations
        ├── outputs/        # résultats complets des outils et images
        └── core/           # journal des outils, plans et sauvegardes
```

Une nouvelle clé API saisie sous Windows est chiffrée pour l’utilisateur courant avec Windows DPAPI. Elle n’est ni renvoyée à JavaScript ni incluse dans l’export de session. Laissez le champ vide pour conserver la clé existante ou pour laisser le moteur utiliser `config.ini` ou ses variables d’environnement. L’historique et les résultats d’outils sont enregistrés localement en texte brut.

Les réglages de l’agent s’appliquent au tour suivant. Si la connexion, le modèle ou les réglages de l’agent changent, le processus redémarre et charge la mémoire enregistrée. Le Python choisi dans les paramètres est prioritaire. Sinon, l’application utilise `.venv` de l’interface, puis son propre Python.

## Structure du projet

```text
agent_sim_gui/
├── main.py                 # point d’entrée de l’application
├── start.bat               # lancement Windows sans console (pythonw)
├── start-console.bat       # lancement avec console pour voir la sortie
├── setup.bat               # installation dans un environnement séparé
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # démarrage, fenêtre Qt de repli et icône
│   ├── web_host.py         # fenêtre Chrome/Edge, WebSocket local et pages
│   ├── bridge.py           # opérations RPC autorisées, sessions, changements du flux et import
│   ├── terminal_host.py    # consoles côté application : page et outils de l’agent
│   ├── tray.py             # icône de notification, menu et notifications fenêtre fermée
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, arrêt et diagnostic
│   │   ├── worker.py       # adaptateur du moteur agent_sim existant
│   │   ├── desktop_tools.py # pause, carnet, MCP de session et règles MCP
│   │   ├── research_tools.py # outils de recherche : requêtes, pages en texte et notes
│   │   ├── script_guard.py # écritures étrangères dans une réponse et lettres d’apparence identique dans les appels
│   │   ├── mcp_background.py # appels MCP en arrière-plan en tant que tâches du moteur
│   │   ├── turn_timeline.py # chronologie : modèle, outils, attente et sous-agents
│   │   ├── hunk_review.py  # révision des modifications par bloc avant l’écriture
│   │   ├── user_hooks.py   # commandes de hooks avant et après les appels d’outils
│   │   ├── command_snapshots.py # copies avant les commandes console (Git caché du chat)
│   │   ├── slot_keeper.py  # cache du chat sur disque llama.cpp pendant que le slot est occupé
│   │   ├── subagents.py    # observation de l’exécution d’origine des sous-agents
│   │   └── browser_server.py # lancement du navigateur MCP d’origine avec relais local
│   ├── services/
│   │   ├── settings.py     # paramètres de l’interface et lecture de la configuration CLI
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, corbeille, copies journalières et conversion des événements en historique
│   │   ├── search.py       # recherche dans tous les chats et filtres
│   │   ├── terminal.py     # console du chat : shell, file de commandes, saisie et arrêt
│   │   ├── stats.py        # statistiques de tous les chats : jours, modèles et tours longs
│   │   ├── voice.py        # enregistrement pour un serveur local de reconnaissance vocale
│   │   ├── turns.py        # fichiers du tour et annulation
│   │   ├── goals.py        # /goal : commande, vérification et poursuite de l’objectif
│   │   ├── icons.py        # nettoyage des icônes SVG et du logo personnalisés
│   │   ├── shortcut.py     # raccourci Windows sans console
│   │   ├── export.py       # export du chat en Markdown et HTML
│   │   ├── notifications.py # envoi de notifications Telegram
│   │   ├── extensions.py   # extensions : manifestes, exemples et documentation
│   │   ├── cli_import.py   # chats complets à partir des archives de console
│   │   ├── transfers.py    # export et import Desktop, dumps sans journal
│   │   ├── instructions.py # fichier d’instructions du projet
│   │   ├── notebook.py     # carnet partagé
│   │   ├── research.py     # services de recherche, pages en texte et profils de recherche
│   │   ├── scripts.py      # quelles écritures sont celles du lecteur et où une autre est un écart
│   │   ├── media.py        # médias dans les réponses : type du fichier d’après son contenu, tickets, fichiers du Web
│   │   ├── mcp.py          # configuration MCP et règles d’autorisation
│   │   ├── workspace.py    # lecture des fichiers, Git et liste de modèles
│   │   ├── changes.py      # instantanés et diffs par rapport au début de la session
│   │   ├── outputs.py      # résultats complets, pages de contexte et images
│   │   └── browser.py      # accès Python au relais MCP local
│   └── frontend/
│       ├── index.html      # structure de l’interface
│       ├── styles.css      # apparence, thèmes et dimensions
│       ├── app.js          # structure, actions, panneaux et application des changements
│       ├── sidebar.js      # arborescence des espaces et des chats
│       ├── controls.js     # boîtes de dialogue et pages de paramètres
│       ├── research.js     # Paramètres → Recherche et liste des profils du menu « Options »
│       ├── experimental.js # Paramètres → Expérimental
│       ├── media.js        # médias dans les réponses et la visionneuse
│       ├── transcript.js   # nœuds de messages stables et Markdown en flux
│       ├── select.js       # listes déroulantes dans la page
│       ├── browser.js      # vue et commandes du navigateur MCP intégré
│       ├── icons.js        # icônes SVG intégrées et remplacements personnalisés
│       ├── personal.js     # pages « Icône de notification » et « Icônes »
│       ├── workbench.js    # liste des tâches, sommaire du chat et profils
│       ├── split.js        # second chat ou sous-agent à côté
│       ├── terminal.js     # onglet « Console »
│       ├── chataids.js     # « Poser une question à ce sujet », liens, raccourcis et ordre des onglets
│       ├── stats.js        # page « Statistiques »
│       ├── voice.js        # saisie vocale : enregistrement WAV 16 kHz
│       ├── locales/        # traductions
│       └── vendor/         # Marked et DOMPurify locaux et leurs licences
├── scripts/
│   ├── locales.py          # vérification des traductions, export des chaînes manquantes et fusion
│   └── recover_chats.py    # recherche et restauration des chats supprimés à partir d’une copie de la base
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # services, moteur réel, Qt et interface navigateur
```

HTML/CSS/JavaScript affichent l’interface. Python gère le lancement, les processus d’agents, les autorisations, les fichiers, les paramètres, les clés et le stockage. Node.js, npm et la compilation du frontend ne sont pas nécessaires. Rust ne l’est pas non plus, car les ralentissements venaient du rendu.

## Fonctionnalités

- Réponse en flux du véritable `AgentModel`. Les séries d’appels et de réflexion se replient en blocs successifs, séparés par le texte ordinaire. Les outils ont des icônes adaptées, des résultats complets chargeables à la demande et des images.
- Modes de `agent_sim/models` : `agent`, `chat`, `debug`, `orchestrator` et tout autre dossier détecté avec `run.py`.
- Sessions simultanées avec leurs propres processus, autorisations, mémoire, fichiers d’exécution et connexions MCP.
- Reprise des conversations après fermeture et déchargement automatique des processus inactifs en surplus.
- Pièces jointes texte du projet choisi, jusqu’à 8 fichiers de 500 Ko et 700 000 caractères par message avec pièces jointes.
- Choix dans `/v1/models` ou saisie d’un identifiant libre.
- Le moteur d’origine applique `default`, `acceptEdits`, `plan` et `bypassPermissions`. Le mode peut changer pendant le travail. Avec « Accès complet » (`bypassPermissions`), l’application ne demande pas non plus l’accès aux chemins hors de la zone isolée. Le moteur vérifie ces accès séparément, donc Desktop répond à ces demandes. Si une carte est ouverte lors du changement de mode, elle se ferme en accordant l’autorisation. Vos règles explicites de demande continuent de s’appliquer.
- Arrêt d’un tour ou d’un outil précis, et précision de la tâche pendant l’exécution.
- Synthèse des modifications de session avec fichiers, lignes, caractères et diff détaillé. La référence est un instantané d’avant le premier tour. Git / HEAD est disponible à part.
- Sous-agents : activation, outils, MCP, demandes d’autorisation, limites d’accès et parallélisme.
- Navigateur intégré, avec les mêmes pages, onglets et cookies que l’agent. Activez MCP, sélectionnez **browser** et choisissez « Démarrer le navigateur » dans l’onglet « Navigateur ».
- Catalogue des compétences et réglages de RAG, thinking, mémoire, contexte, vision et parallélisme des outils.

## Vérification

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

Les tests d’interface requièrent Google Chrome ou, s’il manque (comme en CI), Chromium de Playwright. Installez-le avec `python -m playwright install chromium`. Les pages de test lèvent la politique de sécurité de page pour permettre les attentes Playwright. Un test distinct vérifie sa présence sur la page réelle. Les tests d’intégration utilisent le vrai `agent_sim` voisin et un serveur de test local déterministe compatible OpenAI. Ils n’appellent pas l’API de production et ne dépensent pas de jetons du modèle.

Vérifications propres à la fenêtre Qt réelle :

| Commande | Ce qu’elle vérifie |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | La stabilité des nœuds sur 200 mises à jour, la liste déroulante et le menu contextuel. |
| `tests/qt_repaint_runner.py --output <folder>` | Le rafraîchissement des interrupteurs sans seconde saisie. |
| `tests/qt_artifact_runner.py --output <folder>` | Les artefacts de clics rapides : flashs blancs sur l’écran et pixels périmés après un rafraîchissement complet. |
| `tests/qt_perf_runner.py --output <folder>` | La fréquence d’affichage, les délais du thread Qt, le changement de chat et la mémoire. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Le délai entre les clics et le défilement réels et l’apparition de nouveaux pixels dans Qt. |
| `tests/qt_vram_runner.py --backend auto` | La fuite de mémoire vidéo par image dans Qt. |
| `tests/browser_latency_runner.py --output <folder>` | La latence des clics, la fluidité du défilement et la mémoire dans Edge. |
| `tests/browser_vram_runner.py --output <folder>` | La stabilité de la mémoire vidéo Edge pendant un long flux. |

## Limites de la version actuelle

Les vues de fichiers et les diffs sont en lecture seule. L’agent effectue les modifications. L’exécution cloud et la création de PR ne sont pas implémentées. L’interface n’est pas encore inversée de droite à gauche pour l’arabe et l’ourdou, mais le texte des messages est lisible.

La prise en charge d’un modèle, d’une base RAG et des serveurs MCP dépend des réglages du moteur et de la disponibilité des services concernés.

Si un outil tiers ne répond pas à l’annulation, l’application termine le processus de session et ses enfants sous Windows au bout de six secondes. L’historique de l’interface est conservé. La mémoire de l’agent revient à l’état du dernier tour terminé.

La plateforme principale testée est Windows avec Python 3.13. Sous Linux, la clé API est stockée via keyring (KWallet, GNOME Keyring). macOS n’a pas été testé.
