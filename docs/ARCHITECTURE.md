# Architecture

Parquet est composé de deux parties qui tournent sur la même machine :

1. un **serveur Python** (`parquet/`) qui interroge les sources, normalise les données et les met en cache ;
2. une **interface web** (`web/`) en JavaScript sans framework, servie par ce même serveur.

Le navigateur n'appelle jamais NBA.com directement pour les données : les sources ne l'autorisent pas depuis une autre origine (CORS) et certaines exigent des en-têtes précis. Seuls les logos et les photos sont chargés directement depuis le CDN de NBA.com, par de simples balises `<img>`.

## Parcours d'une requête

```mermaid
sequenceDiagram
    participant UI as Interface
    participant S as server.py
    participant N as nba.py
    participant C as cache.py
    participant R as net.py
    participant NBA as NBA.com

    UI->>S: GET /api/game/0012600051
    S->>N: game_box("0012600051")
    N->>C: get("box:…", ttl, fetch)
    alt donnée fraîche en cache
        C-->>N: données
    else donnée absente ou périmée
        C->>R: fetch()
        R->>NBA: boxscore_0012600051.json
        NBA-->>R: JSON brut
        R-->>C: JSON normalisé par nba.py
        C-->>N: données (enregistrées en mémoire et dans SQLite)
    end
    N-->>S: (données, méta)
    S-->>UI: {"data": …, "meta": {"fetchedAt", "stale"}}
```

Toutes les réponses de l'API ont la forme `{"data": …, "meta": {"fetchedAt": …, "stale": false}}`. En cas d'échec sans donnée de repli : `{"error": "message en français", "source": "stats.nba.com"}` avec un code 502 (404 pour une ressource introuvable).

## Routes de l'API

| Route | Contenu | Source principale |
| --- | --- | --- |
| `GET /api/scoreboard?date=AAAA-MM-JJ` | Matchs d'une journée NBA, journées précédente et suivante | CDN (scoreboard du jour, calendrier), sinon `scoreboardv3` |
| `GET /api/game/{id}` | En-tête du match, statistiques d'équipe, box score | CDN `boxscore`, sinon `boxscoretraditionalv3` |
| `GET /api/game/{id}/pbp` | Fil des actions, avec score courant et coordonnées des tirs | CDN `playbyplay`, sinon `playbyplayv3` |
| `GET /api/standings?season=AAAA-AA` | Classement (bascule sur la saison précédente avant le début de saison) | `leaguestandingsv3` |
| `GET /api/teams` | Les 30 équipes avec leur bilan (`?meta=1` : données fixes seulement) | `teams_meta.py` + classement |
| `GET /api/team/{id}` | Salle, staff, propriétaire, titres, maillots retirés, Hall of Fame, liens | `teamdetails` |
| `GET /api/team/{id}/roster` | Effectif et staff de la saison | `commonteamroster` |
| `GET /api/team/{id}/history` | Bilans saison par saison et totaux de la franchise | `teamyearbyyearstats`, `franchisehistory` |
| `GET /api/team/{id}/schedule` | Calendrier de la saison avec résultats | CDN calendrier |
| `GET /api/team/{id}/bio` | Introduction de l'article Wikipédia | Wikipédia |
| `GET /api/players/index` | Index compact de tous les joueurs de l'histoire | `playerindex`, sinon `commonallplayers` |
| `GET /api/player/{id}` | Identité, mensurations, draft, statistiques de la saison | `commonplayerinfo` |
| `GET /api/player/{id}/career` | Saisons, totaux de carrière, records | `playercareerstats` |
| `GET /api/player/{id}/awards` | Récompenses regroupées | `playerawards` |
| `GET /api/player/{id}/gamelog` | Derniers matchs (saison, présaison ou saison précédente) | `playergamelog` |
| `GET /api/player/{id}/bio` | Biographie Wikipédia | Wikidata (P3647) puis Wikipédia |
| `GET /api/leaders?season=AAAA-AA` | Top 10 par catégorie | `leaguedashplayerstats` |
| `GET /api/playoffs?season=AAAA-AA` | Arbre des playoffs, séries et matchs (bascule sur la saison précédente avant les playoffs) | `commonplayoffseries`, `leaguegamefinder` |
| `GET /api/recap?date=AAAA-MM-JJ` | Résumé d'une journée : joueur du match de chaque rencontre (Game Score), meilleurs de la nuit, meilleurs par catégorie, triples-doubles, match le plus serré, plus large victoire, prolongations | box scores des matchs terminés |
| `GET /api/team/{id}/calendar.ics` | Calendrier de la saison au format iCalendar (fichier à télécharger) | CDN calendrier |
| `GET /api/game/{id}/extras` | Résumé vidéo NBA.com, moments décisifs (extraits vidéo), clés du match, article, faits marquants | page du match sur www.nba.com (données `__NEXT_DATA__`) + fil des actions |
| `GET /api/game/{id}/video` | Résumé officiel du match sur YouTube (identifiant, intégrable ou non) et lien de recherche | flux de la chaîne NBA, puis API YouTube si une clé est réglée |
| `GET /api/videos/night?date=AAAA-MM-JJ` | « Nightly Recap » et « Top 10 Plays of the Night » de la journée | idem |
| `GET /api/injuries?team=&game=` | Dernier rapport officiel des blessures, lu et traduit | PDF publié par la NBA toutes les 15 minutes |
| `GET /api/transactions?team=&player=&type=&days=` | Signatures, échanges, joueurs libérés, contrats | liste officielle des mouvements (`NBA_Player_Movement.json`) |
| `GET /api/draft?year=AAAA` · `GET /api/draft?team={id}` | Une draft complète dans l'ordre (la plus récente par défaut) ou tous les choix d'une équipe, avec le devenir de chaque joueur (saisons, en activité, moyennes) et la liste des années disponibles | `drafthistory` (mis en cache 24 h), index des joueurs |
| `GET /api/race` | Course aux playoffs : matchs restants, victoires au mieux, rythme, statut, nombres magiques et d'élimination, retard sur la 6e et la 10e place, difficulté du calendrier restant | classement, calendrier de la saison (`parquet/season.py`) |
| `GET /api/awards/race?season=AAAA-AA` | Course aux trophées : favoris du MVP, rookie, défenseur, sixième homme et meilleure progression (indice pondéré expliqué) | `leaguedashplayerstats` (classiques, avancées, en sortie de banc, saison précédente), classement, index des joueurs |
| `GET /api/records?type=playoffs` | Les 50 meilleurs de tous les temps dans huit catégories (saison régulière ou playoffs), écart des joueurs en activité avec le joueur devant eux et matchs nécessaires à leur rythme | `alltimeleadersgrids`, `leaguedashplayerstats` (`parquet/history.py`) |
| `GET /api/palmares` | Champions et lauréats des grands trophées depuis 1947, plus titrés, titres par franchise | `parquet/palmares.py` (liste fixe tirée de NBA.com, mise à jour une fois par an), index des joueurs pour retrouver les identifiants |
| `GET /api/player/{id}/season?season=AAAA-AA` | Saison d'un joueur en détail : tous ses tirs (position, réussite, zone), adresse par zone comparée à la ligue, moyennes selon le contexte (forme, lieu, résultat, repos, mois, adversaire) | `shotchartdetail`, `playergamelog` (`parquet/player_season.py`) |
| `GET /api/verify` | Vérification complète : chaque source interrogée sans cache, réponse contrôlée (champs, volumes), niveau ok / format inattendu / injoignable | `parquet/verify.py` (aussi `run.py --verifier`) |
| `GET /api/teams/advanced?season=AAAA-AA` | Statistiques avancées des 30 équipes (pour 100 possessions) et leur rang dans chaque catégorie | `leaguedashteamstats` (`parquet/teamstats.py`) |
| `GET /api/team/{id}/profile` | Profil de jeu d'une équipe et ses cinq les plus utilisés | `leaguedashteamstats`, `leaguedashlineups` |
| `GET /api/h2h/{a}/{b}` | Face-à-face : bilans, séries de playoffs, derniers matchs, prochains rendez-vous | `leaguegamefinder`, calendrier |
| `GET /api/pronos?date=` · `GET /api/pronos/bilan` · `POST /api/pronos` | Pronostics : matchs du jour avec le pronostic de chacun, bilan de la saison ; enregistrement refusé après le coup d'envoi | `data/pronos.json` |
| `GET /api/jeux/grille` · `/api/jeux/parcours` · `/api/jeux/draft` (`?graine=`) | Jeux : grille, parcours mystère, draft, tirés d'une graine (la date de Paris par défaut). Réponse `{ready: false, done, total}` tant que les 30 listes `franchiseplayers` ne sont pas prêtes | cache (`games:*`) |
| `GET /api/agenda/lien?equipes=` · `GET /agenda/<jeton>/<équipes>.ics` | Abonnement à l'agenda des équipes favorites (webcal, Google Agenda). L'adresse `/agenda/…` passe sans session : un jeton HMAC (secret `agendaSecret` de `data/settings.json`) lié à la liste des équipes la protège | `data/settings.json` |
| `GET /api/injuries/all?team=` | Tous les blessés de la ligue (ou d'une équipe) avec la nature de la blessure, le dernier point médical et la date de retour estimée (RotoWire, via l'API publique d'ESPN) ; aussi joints aux joueurs de `/api/injuries` et à l'état de santé de `/api/player/<id>/actu` | cache 30 min (`injuries:espn`) |
| `POST /api/video/bloquee` | Le lecteur YouTube du navigateur a refusé une vidéo (bloquée dans le pays) : Parquet ne la propose plus et, avec une clé, cherche le résumé d'un diffuseur français | cache (`yt:blocked`) |
| `GET /api/settings` · `POST /api/settings/youtube` | État de la clé YouTube (jamais la clé elle-même) ; enregistrement après vérification | `data/settings.json` |
| `GET /api/status` | Version, saison, journée NBA, mode démo | Parquet |
| `GET /api/diagnostic` | Test de chaque source | toutes |


## Durées de cache

| Donnée | Fraîcheur |
| --- | --- |
| Scores du jour | 8 s si un match est en cours, 20 s juste avant un coup d'envoi, 60 s sinon |
| Box score et actions | 8 s en direct, 6 h une fois le match terminé |
| Calendrier de la saison | 30 min |
| Scores d'une journée passée | 6 h, puis 7 jours au-delà de trois jours |
| Classement | 20 min (saison en cours), 24 h (saisons passées) |
| Effectif | 6 h |
| Fiche, carrière d'un joueur | 6 h |
| Derniers matchs d'un joueur | 20 min |
| Leaders | 1 h |
| Playoffs | 1 h (saison en cours), 24 h (saisons passées) |
| Résumé d'une journée | recalculé dès qu'un match se termine ; 6 h une fois tous les matchs terminés (mémoire seule) |
| Histoire, palmarès, index des joueurs | 24 h |
| Textes Wikipédia | 7 jours |
| Page d'un match sur NBA.com | 5 min pendant le match, 10 min ensuite, 7 jours une fois les vidéos publiées |
| Vidéo YouTube d'un match | 60 jours une fois trouvée, nouvel essai toutes les 20 min sinon |
| Flux de la chaîne YouTube de la NBA | 15 min (mémoire seule) |
| Rapport des blessures | 15 min |
| Transactions | 1 h |

Le cache (`parquet/cache.py`) garde les entrées récentes en mémoire et toutes les entrées dans `data/cache.sqlite3`. Un verrou par clé évite de lancer deux fois la même requête quand plusieurs onglets demandent la même donnée. Quand la source échoue, la dernière version connue est renvoyée avec `"stale": true`.

## Stratégie réseau

- **En-têtes** : les requêtes reproduisent celles du site www.nba.com (`Origin`, `Referer`, `Sec-Fetch-*`, agent utilisateur récent). En cas d'échec, un second jeu d'en-têtes est essayé.
- **Cadence** : au plus deux requêtes simultanées vers `stats.nba.com`, espacées d'au moins 350 ms. Les paramètres sont envoyés triés, l'API y étant sensible.
- **Bascule** : si le scoreboard du CDN est refusé, le CDN est mis de côté pendant 10 minutes et toutes les données de match passent par `stats.nba.com`.
- **Ressources pas encore publiées** : un 403 du CDN sur le box score d'un match à venir n'est pas une erreur ; la page affiche l'avant-match et se met à jour seule au coup d'envoi.

## Saison en cours (`parquet/season.py`)

Rien d'officiel : la NBA ne publie ni nombre magique ni favoris aux trophées. `race_rows` calcule, pour une conférence, les matchs restants, le nombre de victoires au mieux, le statut (qualifié si au plus 5 équipes peuvent encore l'égaler ou le dépasser, éliminé si au moins 10 équipes ont déjà plus de victoires qu'il ne peut en compter ; les égalités comptent contre l'équipe faute de départages), les nombres magiques et d'élimination (82 + 1 − victoires − défaites du poursuivant) et le retard sur la 6e et la 10e place. La difficulté du calendrier restant est le pourcentage de victoires moyen des adversaires encore à jouer. `build_awards` classe les candidats par une somme pondérée d'écarts à la moyenne (z-scores) ; les poids sont affichés dans l'interface.

## Palmarès et records (`parquet/palmares.py`, `parquet/history.py`)

La NBA ne publie aucune liste interrogeable des lauréats : `palmares.py` garde les champions (depuis 1947) et les grands trophées individuels, tels que publiés par NBA.com, à compléter chaque année après les trophées (mai) et les finales (juin). Les joueurs sont retrouvés dans l'index par leur nom (sans accents ni ponctuation, avec quelques noms d'usage comme Lew Alcindor) ; en cas d'homonymes, les années de carrière départagent, sinon le nom reste sans lien. Les anciens noms de franchises sont rattachés à la franchise d'aujourd'hui (Seattle SuperSonics → Thunder) ; les franchises disparues restent sans logo. Les records viennent d'`alltimeleadersgrids` (50 premiers par catégorie).

## Vidéos, blessures et transactions (`parquet/extras.py`)

- **Page d'un match sur www.nba.com.** Elle contient, dans le bloc `__NEXT_DATA__` intégré à la page, le résumé vidéo officiel (lien vers NBA.com : la vidéo elle-même demande un jeton, elle n'est pas intégrable), les « moments décisifs » avec des extraits MP4 lisibles directement depuis `videos.nba.com`, et le rapport d'analyse (meilleur défenseur, difficulté des tirs, hommes du match). Seuls les champs utiles sont extraits, et seuls les liens https vers des domaines de la NBA sont conservés.
- **Faits marquants.** Ils sont tirés du fil des actions déjà chargé : fautes techniques (sauf les trois secondes défensives), flagrantes 1 et 2, expulsions, challenges des entraîneurs.
- **YouTube.** Le flux public de la chaîne de la NBA (15 dernières vidéos) suffit pour les matchs de la nuit. Pour les autres, l'API YouTube est interrogée avec la clé de l'utilisateur (recherche limitée à la chaîne de la NBA et aux jours qui suivent le match). Un titre n'est retenu que s'il correspond exactement (« HEAT at CLIPPERS | FULL GAME HIGHLIGHTS | November 4, 2026 »). Le point oEmbed indique si la vidéo peut être intégrée. Dans la page, le lecteur ne se charge qu'au clic, depuis `youtube-nocookie.com`.
- **Rapport des blessures.** La NBA publie un PDF toutes les 15 minutes. La page officielle de la saison donne les rapports du jour ; à défaut, Parquet remonte le temps par tranches de 15 minutes. Le PDF est lu avec `pypdf` (pur Python, donc aussi sur Android) : chaque mot est récupéré avec sa position, les colonnes sont repérées grâce à l'en-tête du tableau, et les motifs écrits sur plusieurs lignes sont rattachés à la ligne de joueur la plus proche. Date, match et équipe ne sont écrits qu'une fois par bloc et valent pour les lignes suivantes, y compris d'une page à l'autre. Statuts et motifs sont traduits par dictionnaire (partie du corps, côté accordé, type de blessure) ; un motif contenant un mot inconnu reste en anglais plutôt que d'être mal traduit. Les joueurs sont reliés à leur fiche par leur nom, les matchs au calendrier.
- **Transactions.** Le fichier officiel liste tous les mouvements depuis 2015. Chaque description est réécrite en français quand sa forme est reconnue (signature et type de contrat, joueur libéré, récupéré via les waivers, contrat converti, échange avec choix de draft), sinon le texte original est affiché.
- **Vidéos bloquées dans le pays.** La NBA bloque une partie de ses vidéos YouTube là où elle a vendu les droits TV (en France : beIN SPORTS et Prime Video). Avec une clé, `videos.list` (1 unité) indique les pays bloqués de chaque vidéo ; si le résumé officiel l'est en France (`PARQUET_REGION`, `FR` par défaut), Parquet cherche une seule fois (100 unités, résultat gardé en cache) le résumé d'un diffuseur reconnu (beIN SPORTS, Prime Video…) qui nomme les deux équipes, dure entre 1 et 25 minutes et n'est pas bloqué. Sans clé, c'est le lecteur intégré qui signale l'erreur à la page (`postMessage`, `enablejsapi=1`) : la page affiche une recherche de résumé en français et prévient le serveur.
- **Clé YouTube.** Elle est stockée dans `data/settings.json` (droits limités au propriétaire), ou fournie par la variable `PARQUET_YOUTUBE_KEY`. L'API ne renvoie jamais la clé, seulement ses quatre derniers caractères. L'enregistrement (`POST`) vérifie la clé auprès de YouTube et refuse toute requête dont l'en-tête `Origin` ne correspond pas à Parquet, pour qu'aucun autre site ouvert dans le navigateur ne puisse modifier les réglages.

## Sur Android, sans ordinateur

Le serveur est en Python standard (plus `requests`) : il tourne tel quel dans Termux, l'environnement Linux pour Android. `installer-android.sh` installe Python et Git avec le gestionnaire de paquets de Termux, sans aucune question (le script est lu depuis `curl | bash`, aucune commande ne doit lire l'entrée). Il clone le dépôt, crée un environnement Python dédié et installe la commande `parquet` (`android/parquet`) ainsi que deux raccourcis pour le widget Termux:Widget.

`parquet` vérifie d'abord si une instance répond déjà sur `/api/status` ; sinon il prend un verrou de veille (`termux-wake-lock`), lance `run.py` sur un port fixe (`--port-fixe` : pas de port de secours, qui ferait ouvrir une page vide) et ouvre le navigateur avec `termux-open-url` dès que le serveur répond. `parquet stop` envoie SIGTERM, que `run.py` traite comme Ctrl+C. Le serveur réutilise son adresse après un arrêt (`SO_REUSEADDR`, hors Windows), pour qu'un redémarrage immédiat retrouve le même port, donc la même origine, les mêmes favoris et la même application installée.

Sur le téléphone, l'adresse est `http://localhost` : les navigateurs la considèrent comme sécurisée, l'application s'installe et les notifications fonctionnent sans HTTPS.

## Hébergement permanent et accès sur invitation

`installer-serveur.sh` (Debian, Ubuntu, Raspberry Pi OS) clone le dépôt, crée l'environnement Python et écrit l'unité systemd `parquet.service` (`run.py --no-browser --port-fixe --lan --auto-maj`, sous l'utilisateur qui a installé, `Restart=on-failure`, `ProtectSystem=full`) et retire l'ancien minuteur nocturne `parquet-maj.timer` s'il existe. La configuration est dans `/etc/parquet/` : `serveur.conf` (utilisateur, dossier, port) et `parquet.env` (droits 600, lu par systemd : `PARQUET_ACCES`, `PARQUET_YOUTUBE_KEY`). La commande `parquet-serveur` (`serveur/parquet-serveur`) fait la mise à jour (`git pull --ff-only`, puis dépendances et redémarrage seulement si le code a changé), active l'accès sur invitation, crée le lien du propriétaire (`admin`) et configure `tailscale serve` (HTTPS automatique, visible du seul réseau privé).

Sur Android, `parquet serveur` lance `run.py --lan` sans ouvrir le navigateur, sous verrou de veille ; `parquet demarrage oui` écrit `~/.termux/boot/parquet-serveur`, exécuté par Termux:Boot au démarrage du téléphone ; `parquet code` enregistre la protection dans `~/.parquet-acces` (droits 600) ; `parquet admin [adresse]` lance `run.py --lien-admin` (adresse retenue dans `~/.parquet-adresse`). `parquet tunnel` extrait le jeton Cloudflare (`eyJ…`) de la commande collée, le garde dans `~/.parquet-tunnel` (droits 600) et refuse sans protection ; `parquet serveur` lance alors `cloudflared tunnel --no-autoupdate run` à côté de Parquet, jeton passé par la variable `TUNNEL_TOKEN` (jamais sur la ligne de commande), et l'arrête avec lui. Derrière un tunnel, la vérification d'origine des envois (`POST`) accepte aussi l'hôte public transmis dans `X-Forwarded-Host`, et le cookie de session reçoit `Secure` quand `X-Forwarded-Proto` vaut `https`.

L'accès sur invitation (`parquet/access.py`) est vérifié par `server.py` avant toute route, sauf quelques fichiers publics (icônes, polices de la page fermée), `/api/sante`, `/agenda/…` (jeton propre) et les liens `/acces/<jeton>`. Sans session valide, une page de l'interface renvoie la page « accès sur invitation » (401, avec l'adresse de contact choisie), une route d'API un JSON 401 `{"access": true}` (l'interface recharge alors la page) et un autre fichier un 401 simple. Aucun 401 n'entre dans le cache du service worker. `PARQUET_ACCES` (ou `--code-acces`) ne sert plus que d'interrupteur : sa valeur n'ouvre rien. Les personnes, leurs appareils et leurs invitations sont dans `data/acces.json` (droits 600) : une invitation est un jeton aléatoire de 192 bits gardé en empreinte SHA-256, valable 48 h et effacé au premier usage. `GET /acces/<jeton>` ne fait que montrer la page d'invitation (sans rien consommer : les messageries ouvrent les liens pour en faire un aperçu) ; c'est son bouton, `POST` de même origine, qui l'utilise et crée un appareil (empreinte SHA-256 d'un jeton de session de 256 bits, libellé tiré du `User-Agent`, dates d'ajout et de dernier passage, notée au plus toutes les 10 minutes) et pose le cookie `parquet_session` (`HttpOnly`, `SameSite=Lax`, `Secure` derrière HTTPS, 400 jours). Le premier propriétaire est créé par un lien à usage unique écrit dans `data/acces-admin.jeton` par `run.py --lien-admin` (30 minutes, fichier séparé pour ne pas écrire `acces.json` pendant que le serveur tourne ; le serveur relit `acces.json` quand sa date change). `POST /api/acces` (même origine, propriétaire seulement) ajoute une personne et son lien, crée un lien pour un autre appareil, retire un appareil, une invitation ou une personne, renomme, change l'adresse de contact ; `GET /api/acces` liste le tout et `GET /api/moi` dit qui est connecté. La personne de la requête est gardée par fil d'exécution (`access.current()`) : chaque invité a son fichier de pronostics (`data/pronos-<id>.json`, le propriétaire garde `pronos.json`), et seul le propriétaire change les photos et la clé YouTube.

## Notifications push

`parquet/push.py` démarre avec le serveur (`run.py`) un fil qui suit le tableau des scores en direct (`nba.live_scoreboard`, déjà en cache) : toutes les 20 s quand un match est en cours, 1 min avant un coup d'envoi, 5 min sinon, et seulement s'il y a des abonnés. Il compare chaque match à son état précédent : passage de « à venir » à « en cours » (coup d'envoi), fin de match serrée (définition NBA), passage à « terminé » (résultat, puis box score pour les performances à 40 points ou triple-double). Le premier passage relève l'état sans rien envoyer ; les alertes envoyées sont gardées trois jours dans `data/push-envoyees.json`, donc un redémarrage n'en renvoie aucune. Il lit aussi le journal du déploiement automatique (`data/deploiement.json`) et transmet retours arrière, mises à jour ignorées ou bloquées et redémarrages aux appareils qui ont coché les alertes du serveur.

Les abonnements (`data/push.json`) gardent l'adresse du service de notification du navigateur, ses deux clés et les préférences de l'appareil (équipes favorites, alertes, mode anti-spoiler), envoyées par l'interface à chaque changement (`POST /api/push/abonnement`, origine vérifiée). Un service qui répond 404 ou 410 retire l'abonnement. `parquet/webpush.py` chiffre chaque message (RFC 8291, `aes128gcm`, un enregistrement) et signe l'en-tête VAPID (RFC 8292, ES256, jeton gardé 12 h par service) avec la clé du serveur (`data/vapid.json`, droits 600). Si la bibliothèque `cryptography` est installée, elle fait les calculs ; sinon, une implémentation en Python pur (P-256, ECDSA à nonce déterministe RFC 6979, AES-128-GCM) prend le relais, ce qui évite une dépendance difficile à installer sous Termux. Les tests vérifient les deux voies sur le vecteur officiel de la RFC 8291, l'une contre l'autre, puis de bout en bout : l'interface s'abonne, le serveur envoie à un faux service de notification local, et le message est déchiffré avec la clé privée de l'« appareil ». Le service worker affiche la notification (`push`) et ouvre la bonne page au clic.

## Visuel de partage

`web/js/share-card.js` dessine dans un `canvas` de 1080 × 1350 le résultat d'un match terminé à partir du box score déjà chargé : logo (le SVG de l'en-tête, couleurs figées), type de match et date, sigles, noms et scores (vainqueur en clair avec un trait orange), quart-temps, meilleur marqueur de chaque équipe, et en pied la mention « Source : NBA.com », la précision « compte fan » et l'adresse du site. Aucun logo d'équipe ni photo. L'aperçu propose `navigator.share` avec le fichier (téléphone) et le téléchargement.

## Déploiement automatique

`run.py --auto-maj` démarre `parquet/autodeploy.py` : ce processus ne sert rien lui-même, il lance `run.py` (mêmes options, sans `--auto-maj`) dans un processus enfant et le surveille. Arrêt imprévu de l'enfant : relance avec une attente croissante (3 s, puis jusqu'à 2 min). Toutes les `PARQUET_MAJ_MINUTES` (10 par défaut, première fois une minute après le démarrage) : `git fetch`, puis si `origin/<branche>` est en avance, lecture des *check runs* GitHub du commit (`/repos/{dépôt}/commits/{sha}/check-runs`, sans authentification). Tous terminés avec `success`, `skipped` ou `neutral` : `git merge --ff-only`, `pip install` si `requirements.txt` a changé, redémarrage de l'enfant, attente que `/api/sante` (route publique, même avec l'accès sur invitation) renvoie la nouvelle version dans les 60 s. Échec : `git reset --hard` sur l'ancien commit, redémarrage, commit noté comme défaillant (plus retenté). Si `run.py` ou `autodeploy.py` ont changé, le superviseur s'arrête et se relance par `execv` pour utiliser sa propre nouvelle version. Sous Termux, la commande `$PREFIX/bin/parquet` est recopiée si `android/parquet` a changé. L'état est écrit dans `data/deploiement.json` (`PARQUET_ETAT_DEPLOIEMENT` pour un autre chemin) et lu par `/api/deploiement`, qui ne le dit actif que si le processus noté existe encore. `parquet stop` arrête superviseur et serveur, qui partagent le début de leur ligne de commande.

La pipeline (`.github/workflows/tests.yml`) compte cinq contrôles, tous exigés par le déploiement : vérifications rapides (`scripts/verifier-code.sh` ; chaque fichier JavaScript est vérifié comme un module, car `node --check` sur un `.js` ne signale rien pour un module invalide), tests unitaires sous Python 3.9, 3.11 et 3.13, tests d'interface dans Chromium.

## Mode démonstration

`python run.py --demo` remplace la fonction d'accès réseau de `net.py` par `parquet/demo.py`, qui répond à la place de NBA.com et de Wikipédia avec des données fictives au même format : scores en direct, box scores, fil des actions, calendrier, carrières, palmarès, classements, leaders, playoffs, biographies, page d'un match (sans vraie vidéo), rapport des blessures, transactions. Le générateur pseudo-aléatoire a une graine fixe : les données sont identiques à chaque lancement, ce qui permet les tests d'interface et la génération des captures. Les identifiants des joueurs fictifs ne correspondent à aucun vrai joueur, pour ne jamais associer la photo d'un joueur réel à des données inventées.

## Modèle de données normalisé

Les trois formats de match de NBA.com (scoreboard live, calendrier, `scoreboardv3`) sont ramenés à une seule forme :

```json
{
  "id": "0012600051",
  "kind": "pre",
  "status": 2,
  "statusText": "Q3 5:23",
  "period": 3,
  "clock": "5:23",
  "start": "2026-10-14T23:30:00Z",
  "etDate": "2026-10-14",
  "label": "Preseason",
  "arena": "…",
  "tv": ["NBA TV"],
  "away": {"id": 1610612743, "tri": "DEN", "score": 78, "periods": [23, 29, 26], "wins": 2, "losses": 1},
  "home": {"id": 1610612756, "tri": "PHX", "score": 74, "periods": [22, 24, 28], "wins": 3, "losses": 0},
  "leaders": {"away": {"id": 0, "name": "…", "pts": 0, "reb": 0, "ast": 0}, "home": null}
}
```

`kind` vient du troisième caractère de l'identifiant du match : `1` présaison, `2` saison régulière, `4` playoffs, `5` play-in, `6` finale de la NBA Cup. `etDate` est la « journée NBA » en heure de New York, l'interface convertit ensuite les horaires dans le fuseau du navigateur.

## Interface

| Fichier | Rôle |
| --- | --- |
| `js/app.js` | Démarrage, thème, déclaration des routes |
| `js/router.js` | Routeur par ancre (`#/joueur/2544`) ; chaque page reçoit un contexte qui annule ses requêtes et ses minuteries quand on la quitte |
| `js/dom.js` | Création d'éléments sans `innerHTML` pour les données |
| `js/components.js` | Logos, photos, tuiles de match, tableaux triables, onglets, états de chargement et d'erreur |
| `js/charts.js` | Courbe, colonnes, duel d'équipes, carte des tirs (SVG) |
| `js/format.js` | Formats français : nombres, dates, tailles, postes, pays, statuts de match |
| `js/teams.js` | Données des équipes, choix de couleurs lisibles (contraste, distance OKLab) |
| `js/search.js` | Recherche globale (joueurs et équipes, sans accents) |
| `js/spoiler.js` | Mode anti-spoiler : état global et mémoire de session des scores révélés |
| `js/notifications.js` | Alertes de match (coup d'envoi, fin serrée selon la définition NBA, résultat), mémoire des alertes envoyées, détection des connexions non sécurisées |
| `js/icons.js` | Icônes SVG |
| `js/views/stage.js` | Scène d'ouverture de l'accueil : le joueur du match de chaque rencontre (photo en pied « silos » de NBA.com, portrait en secours, nom ajusté à la largeur, couleurs d'équipe, défilement automatique, onglets, glissement au doigt) |
| `js/views/recap.js` | « La nuit en chiffres » sur l'accueil, avec les vidéos de la nuit |
| `js/menu.js` | Site sans en-tête : logo et bouton flottants, menu plein écran qui reprend la recherche et les boutons de l'en-tête |
| `js/poster.js` | En-tête « affiche » commun aux pages : titre ajusté à la largeur, visuel détouré ou logo, chiffre fantôme, statistiques, actions, mis à jour quand les données arrivent |
| `js/scroll.js` | Sommaire numéroté de la page, apparition des sections, compteurs ; le défilement reste celui du navigateur et toutes les animations passent par le compositeur (déplacement, transparence) ; coupé quand les animations sont réduites |
| `js/quiz.js` | Moteur du jeu « Qui est-ce ? » : tirage des joueurs (reproductible pour le défi du jour), noms proposés, indices, points, photos préparées à l'avance, progression gardée dans le navigateur |
| `js/views/quiz.js` | Pages du jeu : accueil (défi, modes, réglages, historique, album), partie (silhouette dessinée sur un canevas puis révélée), bilan, encart de l'accueil |
| `js/views/race.js` | Page « Course aux playoffs » : statut, barre des victoires possibles, nombres magiques, calendrier restant |
| `js/views/awards.js` | Page « Trophées » : course aux trophées de la saison |
| `js/views/palmares.js` | Page « Palmarès » : saisons, trophées, titres par franchise |
| `js/views/records.js` | Page « Records » : podium, joueurs en activité, top 50 |
| `js/views/player-season.js` | Onglet « Saison en détail » de la fiche joueur : carte des tirs (zones chaudes en hexagones ou tir par tir), zones, moyennes selon le contexte |
| `js/views/h2h.js` | Page « Face-à-face » entre deux équipes |
| `js/views/draft.js` | Page « Draft » : ordre de chaque draft par tour, ou tous les choix d'une équipe par année ; filtres, recherche, 1er choix en pied dans l'en-tête |
| `js/views/infos.js` | Page « Infos » : rapport des blessures et transactions |
| `js/media.js` | Lecteur YouTube léger (chargé au clic), extraits des moments décisifs, carte du résumé NBA.com |
| `js/news.js` | Affichage partagé des blessures (statuts colorés) et des transactions |
| `js/views/multi.js` | Mode multi-matchs |
| `js/views/*.js` | Une vue par page |
| `sw.js` | Service worker : réseau d'abord, cache en secours hors ligne, cache d'API limité à 150 réponses, version par numéro de version |

Les logos existent en deux versions sur le CDN de NBA.com, pour fond clair (`L`) et pour fond sombre (`D`) : l'interface choisit selon le thème et revient à la version claire si l'autre manque. Sur les bandeaux aux couleurs d'une équipe, le logo est posé sur une pastille claire pour rester lisible.
