<p align="center"><img src="web/img/logo-complet.svg" alt="Parquet" width="380"></p>

<p align="center">
  <b>Le direct, l'histoire et les jeux de la NBA, en français.</b><br>
  Une application web à soi, qui tourne sur un ordinateur, un vieux téléphone Android ou un Raspberry Pi.
</p>

<p align="center">
  <a href="https://github.com/NoanHeinry/parquet-nba/actions/workflows/tests.yml"><img src="https://github.com/NoanHeinry/parquet-nba/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/JavaScript-sans%20framework-F7DF1E?logo=javascript&logoColor=black" alt="JavaScript sans framework">
  <img src="https://img.shields.io/badge/licence-MIT-F26B1D" alt="Licence MIT">
</p>

<p align="center">
  <a href="https://parquet-nba.fr"><b>parquet-nba.fr</b></a> (accès sur invitation) ·
  <a href="#essayer-en-30-secondes">Essayer</a> ·
  <a href="#visite-guidée">Visite guidée</a> ·
  <a href="docs/FONCTIONNALITES.md">Toutes les fonctionnalités</a> ·
  <a href="docs/GUIDE-UTILISATEUR.md">Guide d'utilisation</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a>
</p>

![Accueil : le joueur du match présenté en grand, portrait détouré et nom géant](docs/captures/01-accueil.png)

<sub>Captures prises en mode démo : joueurs fictifs, logos remplacés par des pastilles.</sub>

## En un coup d'œil

| Le direct | L'encyclopédie | Les jeux |
| --- | --- | --- |
| Scores en temps réel | 5 000+ joueurs depuis 1946 | Pronostics de la nuit |
| Scénario du match, carte des tirs | Les 30 franchises en profondeur | La grille (3 niveaux) |
| Multi-matchs, vidéos, clés du match | Drafts, palmarès, records | Le parcours mystère |
| Blessures et date de retour | Comparateur, face-à-face | Draft ton 5, Plus ou moins |
| Alertes push, mode anti-spoiler | Course aux playoffs et aux trophées | Qui est-ce ? |

**En ligne : [parquet-nba.fr](https://parquet-nba.fr)**, sur invitation. La page d'accueil indique comment demander un accès ; chaque invité reçoit un lien personnel, valable sur un seul appareil.

Les données viennent des sources publiques de NBA.com, de Wikipédia, d'ESPN et de YouTube, sans compte. Tout est en français : dates, mesures, postes, trophées, horaires à l'heure de Paris.

## Essayer en 30 secondes

```bash
git clone https://github.com/NoanHeinry/parquet-nba.git && cd parquet-nba
python -m pip install -r requirements.txt
python run.py --demo        # données fictives, sans connexion ; sans --demo pour les vrais matchs
```

L'application s'ouvre sur `http://localhost:8765/`. Ou en un double-clic :

| Windows | macOS | Android, sans ordinateur | Serveur permanent |
| --- | --- | --- | --- |
| `lancer.bat` | `lancer.command` | `installer-android.sh` (Termux) | `installer-serveur.sh` (Raspberry Pi, Linux) |

Le [guide d'utilisation](docs/GUIDE-UTILISATEUR.md) explique l'accès depuis le téléphone, l'hébergement permanent, l'adresse à soi avec Cloudflare et le dépannage.

## Visite guidée

### Le direct

| Les matchs du jour | La nuit en chiffres |
| --- | --- |
| ![Matchs du jour en grandes lignes, avec les meilleurs joueurs détourés](docs/captures/02-matchs.png) | ![Meilleurs de la nuit : le chiffre en grand, le joueur détouré devant](docs/captures/16-chiffres-de-la-nuit.png) |
| **Multi-matchs** | **Mode anti-spoiler** |
| ![Plusieurs matchs en direct côte à côte](docs/captures/05-multi-matchs.png) | ![Scores masqués sur la page des matchs](docs/captures/09-anti-spoiler.png) |

### Un match

| Scénario du match | Carte des tirs |
| --- | --- |
| ![Courbe de l'écart au score d'un match](docs/captures/03-scenario-du-match.png) | ![Carte des tirs des deux équipes](docs/captures/04-carte-des-tirs.png) |
| **Vidéos** | **Faits marquants et clés du match** |
| ![Résumé officiel et moments décisifs d'un match](docs/captures/12-videos-du-match.png) | ![Fautes techniques, challenges et clés du match](docs/captures/13-cles-du-match.png) |

### Joueurs et équipes

| Fiche joueur | Saison en détail |
| --- | --- |
| ![Courbe de carrière et stats avancées d'un joueur](docs/captures/07-fiche-joueur.png) | ![Saison d'un joueur : zones chaudes et adresse par zone](docs/captures/24-saison-joueur.png) |
| **Comparateur** | **Fiche d'équipe (thème clair)** |
| ![Face-à-face statistique de deux joueurs](docs/captures/08-comparateur.png) | ![Fiche d'une équipe en thème clair](docs/captures/10-equipe-theme-clair.png) |
| **Attaque et défense des 30 équipes** | **Face-à-face entre deux équipes** |
| ![Attaque et défense des 30 équipes](docs/captures/25-equipes-attaque-defense.png) | ![Face-à-face entre deux équipes](docs/captures/26-face-a-face.png) |

### La saison et l'histoire

| Arbre des playoffs | Course aux playoffs |
| --- | --- |
| ![Arbre complet des playoffs](docs/captures/06-playoffs.png) | ![Course aux playoffs : statut, nombre magique et calendrier de chaque équipe](docs/captures/21-course-aux-playoffs.png) |
| **Course aux trophées** | **Palmarès** |
| ![Course aux trophées : les favoris du MVP](docs/captures/20-trophees.png) | ![Palmarès : champion et lauréats de chaque saison](docs/captures/22-palmares.png) |
| **Records de tous les temps** | **Drafts** |
| ![Records de tous les temps, avec les joueurs en activité](docs/captures/23-records.png) | ![Ordre d'une draft, avec le devenir de chaque joueur](docs/captures/18-draft.png) |

### Infos

| Rapport officiel des blessures | Tous les blessés, retour estimé |
| --- | --- |
| ![Rapport officiel des blessures traduit en français](docs/captures/14-blessures.png) | ![Liste des blessés avec la nature de la blessure et la date de retour estimée](docs/captures/31-blessures-details.png) |
| **Transactions** | |
| ![Signatures, échanges et joueurs libérés](docs/captures/15-transactions.png) | |

### Jeux

| Pronostics | La grille |
| --- | --- |
| ![Pronostics : le vainqueur et l'écart choisis avant le coup d'envoi](docs/captures/27-pronostics.png) | ![La grille : cases trouvées, case avec indices, trois niveaux](docs/captures/28-grille.png) |
| **Le parcours** | **Draft ton 5** |
| ![Le parcours : la suite des équipes d'une carrière et les indices](docs/captures/29-parcours.png) | ![Draft ton 5 : la note finale et le meilleur choix de chaque tour](docs/captures/30-draft-ton-5.png) |
| **Qui est-ce ?** | |
| ![Jeu « Qui est-ce ? » : la silhouette, deux indices et quatre noms](docs/captures/19-qui-est-ce.png) | |

### Partout

| Le menu | Sur téléphone |
| --- | --- |
| ![Menu plein écran](docs/captures/17-menu.png) | <img src="docs/captures/11-mobile.png" alt="Accueil sur téléphone" width="260"> |

Le détail de chaque rubrique : **[toutes les fonctionnalités](docs/FONCTIONNALITES.md)**.

## Sous le capot

| Couche | Choix | Pourquoi |
| --- | --- | --- |
| Serveur | Python 3.9+, bibliothèque standard et `requests` | Une seule dépendance, installation en un double-clic |
| Cache | SQLite + mémoire | Réponses instantanées, repli hors ligne |
| Interface | HTML, CSS, JavaScript (modules ES), sans framework ni build | Code lisible, rien à installer |
| Graphiques | SVG écrit à la main | Contrôle total du rendu, accessibilité |
| Données | NBA.com, Wikipédia et Wikidata, ESPN, YouTube | Sources publiques et gratuites |

```mermaid
flowchart LR
    subgraph Navigateur
        UI["Interface<br/>(modules ES, routeur par ancre)"]
    end
    subgraph Serveur local Python
        API["Routes /api/…"]
        NBA["nba.py<br/>normalisation des données"]
        NET["net.py<br/>en-têtes, cadence, secours"]
        CACHE[("Cache<br/>mémoire + SQLite")]
    end
    CDN["cdn.nba.com<br/>scores live, box scores,<br/>actions, calendrier"]
    STATS["stats.nba.com<br/>effectifs, carrières,<br/>classements, palmarès"]
    WIKI["Wikipédia / Wikidata<br/>biographies"]
    ESPN["ESPN<br/>détail des blessures"]
    YT["YouTube<br/>résumés vidéo"]
    IMG["cdn.nba.com<br/>logos et photos"]

    UI -->|JSON| API --> NBA --> CACHE
    NBA --> NET
    NET --> CDN
    NET -->|secours si le CDN refuse| STATS
    NET --> WIKI
    NET --> ESPN
    NET --> YT
    UI -->|images chargées directement| IMG
```

Le navigateur ne parle qu'au serveur, qui interroge les sources, met les réponses dans un format stable et les garde en cache. Routes, durées de cache et modèle de données : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

<details>
<summary><b>Points techniques notables</b></summary>

- **API non documentées** : le format des flux de NBA.com a été relevé sur des réponses réelles et chaque champ est lu de façon défensive. En-têtes du site officiel (avec un second jeu en secours), cadence limitée vers `stats.nba.com`.
- **Résilience** : chaque donnée a sa durée de fraîcheur (8 s pour un match en cours, 6 h pour un match terminé, un jour pour l'histoire). Si une source tombe, la dernière version connue est servie avec un bandeau. Si le CDN refuse, bascule automatique sur `stats.nba.com`.
- **Temps réel sans WebSocket** : rythme d'actualisation selon l'état des matchs (15 s en direct, pause quand l'onglet est masqué).
- **Le bon article Wikipédia** : recherche par l'identifiant NBA.com dans Wikidata (P3647), en français s'il existe, pour ne pas confondre les homonymes.
- **Visualisation** : scénario du match en escalier, carte des tirs dans le repère de la NBA, couleurs d'équipe départagées dans l'espace OKLab quand elles se ressemblent trop.
- **Projection des playoffs** : fin de saison simulée par Monte-Carlo (méthode log5, avantage du terrain).
- **Mode démo** : données fictives au format exact de NBA.com, générées à graine fixe, pour essayer sans connexion, tester et régénérer les captures.
- **Calendrier** : export iCalendar (RFC 5545) et abonnement webcal protégé par un jeton HMAC.
- **Notifications push** : Web Push (RFC 8291, VAPID) en Python pur si besoin.
- **Sécurité** : textes des sources jamais insérés en HTML, serveur local par défaut, accès sur invitation (liens personnels à usage unique, session par appareil gardée en empreinte SHA-256, révocable à tout moment).

</details>

## Tests et déploiement

```bash
python -m unittest discover -s tests -t . -v      # tests unitaires et d'interface (Playwright + Chromium)
bash scripts/verifier-code.sh                     # vérifications rapides : JavaScript, shell, Python
python scripts/captures.py                        # régénère les captures de cette page
```

À chaque envoi sur GitHub, la pipeline lance les vérifications, les tests unitaires (Python 3.9, 3.11, 3.13) et les tests d'interface dans un vrai navigateur. Un serveur lancé avec `--auto-maj` n'installe une nouvelle version que si tout est vert, vérifie qu'elle démarre et revient en arrière sinon.

<details>
<summary><b>Options de <code>run.py</code></b></summary>

| Option | Effet |
| --- | --- |
| `--demo` | Données fictives, sans connexion |
| `--port` | Port d'écoute (8765 par défaut) |
| `--lan` | Accès depuis le Wi-Fi de la maison |
| `--no-browser` | Ne pas ouvrir le navigateur |
| `--code-acces` | Ferme Parquet aux inconnus : accès sur invitation (aussi `PARQUET_ACCES`) |
| `--lien-admin` | Crée ton lien de propriétaire (30 minutes, une seule fois) |
| `--auto-maj` | Mises à jour automatiques quand la pipeline est verte |
| `--diagnostic` / `--verifier` | Teste les sources (en détail, format compris) puis s'arrête |
| `--vider-cache` | Vide le cache |

</details>

<details>
<summary><b>Organisation du code</b></summary>

```
parquet-nba/
├── run.py                  point d'entrée (serveur, navigateur, diagnostic)
├── parquet/                serveur Python
│   ├── server.py           serveur HTTP, routes /api, fichiers statiques
│   ├── nba.py              récupération et normalisation des données NBA
│   ├── net.py              accès réseau : en-têtes, cadence, erreurs
│   ├── cache.py            cache mémoire + SQLite, repli sur données périmées
│   ├── extras.py           vidéos, YouTube, blessures, transactions
│   ├── season.py           courses aux trophées et aux playoffs, projection
│   ├── history.py          records, palmarès, drafts
│   ├── games.py            données des jeux (grille, parcours, draft)
│   ├── pronos.py           pronostics
│   ├── push.py, webpush.py notifications push
│   ├── access.py           accès sur invitation (personnes, appareils, liens)
│   ├── autodeploy.py       déploiement automatique avec retour arrière
│   ├── wiki.py             biographies (Wikidata, Wikipédia)
│   └── demo.py             données de démonstration
├── web/                    interface : index.html, sw.js (PWA), css/, js/ (une vue par page)
├── tests/                  tests unitaires et d'interface
├── scripts/                captures, vérifications, logo
├── android/, serveur/      commandes pour Termux et pour le service permanent
└── docs/                   guide, architecture, fonctionnalités, captures
```

</details>

## Données et licence

- **Code** : licence [MIT](LICENSE).
- **Polices** : Anton, Oswald et Barlow, sous licence SIL Open Font License (`web/fonts/`).
- **Données, logos et photos NBA** : ils ne sont pas dans ce dépôt. L'application les télécharge à l'usage depuis les sources publiques, et ils restent la propriété de la NBA et de leurs ayants droit. Parquet est fait pour être lancé par chacun chez soi, pour soi et ses proches.
- **Textes Wikipédia** : affichés avec un lien vers l'article et la licence CC BY-SA.

<sub>Parquet est un projet personnel indépendant, sans lien avec la NBA ni ses équipes.</sub>
