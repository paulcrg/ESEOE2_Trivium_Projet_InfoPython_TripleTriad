# Trivium

Notre projet d’informatique de deuxième année à l’ESEO est un bot Discord.
On joue sur une grille de neuf cases avec des cartes illustrées par des plats.
On peut défier un autre joueur ou affronter le bot.

## Démarrer le bot sous Windows

La version minimale du projet est **Python 3.12**.

Dans le [portail Discord](https://discord.com/developers/applications), créer une
application et récupérer le jeton dans Bot. Installer le bot sur son serveur avec
les autorisations `bot` et `applications.commands`. Dans le salon de jeu, il doit
pouvoir voir le salon, lire l'historique, envoyer des messages, intégrer des liens
et joindre des fichiers. Activer le mode développeur de Discord pour copier
l'identifiant du serveur depuis son menu contextuel.

Depuis le dossier du projet dans PowerShell, exécuter

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Si le projet a déjà un environnement virtuel et un fichier `.env`, on peut les garder.
Sinon, créer un fichier `.env` à côté de `main.py` et compléter ces deux lignes.

```dotenv
DISCORD_TOKEN=
DISCORD_GUILD_ID=
```

Le jeton reste sur la machine. L’identifiant est celui du serveur Discord où le bot
est invité. Pour lancer le bot, exécuter

```powershell
.\.venv\Scripts\python.exe main.py
```

Ouvrir `/menu` sur Discord. La commande `/jouer` permet de démarrer directement
une partie. Les sauvegardes sont dans `trivium.sqlite3` et se retrouvent avec
`/reprendre`. Utiliser `/help` ou `/aide` pour voir les commandes. Les commandes
`/ping`, `/regles`, `/plateau` et `/cartes` permettent de tester la connexion,
lire les règles, essayer une capture et consulter le catalogue.

## Jouer une partie

1. Dans `/jouer`, choisir **Classique** pour cacher les mains ou **Open** pour voir
   la main adverse au-dessus de la grille. Tes cartes numérotées restent en bas.
   Le plateau public ne montre aucune main. Chaque pose teste les quatre côtés
   et peut donc prendre quatre voisines en un seul coup.
2. Les options **Identique** et **Plus** permettent les combos. Avec **Mort subite**,
   un 5–5 relance une manche avec les cartes que chacun contrôle. Sinon, le nul est
   valide. La dernière carte en main compte pour le second joueur.
3. Choisir une difficulté ou défier un membre. En duel, la personne invitée voit les
   règles avant d’accepter. Chaque joueur ouvre ensuite **Ma main** sur le plateau.
4. Cliquer sur un plat puis sur une case libre. Le cadre clair indique la pose,
   les cadres verts montrent les captures. Les scores restent sur les côtés.
   En solo, le résultat de ta pose reste visible 1,8 seconde avant la réponse
   du bot dans le même message. En duel, aucune pause n’est imposée.
5. Pour reprendre après une déconnexion, utiliser `/reprendre`. Les sauvegardes
   antérieures à l’ajout des options conservent les anciens réglages.

Les deux vues privées sont au format paysage, 1 344 × 1 008 px en Open et
1 152 × 816 px en Classique. Sur un petit
écran, agrandir l’image pour lire les noms longs. La description de la pièce
jointe contient les valeurs des cartes de chaque main visible. Le texte de la
sélection rappelle les quatre valeurs du plat choisi.

## Consulter les coups sur l’ordinateur du bot

Le journal est local. Aucune commande Discord ne l’affiche. Depuis la racine
du projet avec l’environnement virtuel actif, exécuter par exemple

```powershell
py journal.py
py journal.py --liste
py journal.py 123456789
```

La première commande affiche la dernière partie jouée. La seconde fournit les
identifiants récents. Remplacer 123456789 par l’identifiant voulu pour la troisième.
La table `journal_coups` de `trivium.sqlite3` conserve une ligne par pose validée
avec l’heure UTC, le camp, les règles, les valeurs comparées, les prises et le score.
La sauvegarde et les coups sont écrits ensemble. Les anciennes poses ne sont pas
reconstituées. Garder la base en local, car les sauvegardes contiennent les mains,
les pseudos et les identifiants Discord.

## Répartition du travail

- Paul a travaillé sur l’intégration Discord, l’interface et le rendu des cartes.
- Philippe a travaillé sur le plateau et les règles de capture.
- Nils a travaillé sur le catalogue et le bot aléatoire. L’intégration du LLM avec Groq reste prévue.

## Comment le bot choisit sa carte

| Niveau | Décision |
| --- | --- |
| Facile | Tire au hasard une combinaison de carte et de case libre. |
| Intermédiaire | Retient les coups qui capturent le plus de cartes, puis les départage au hasard. |
| Minimax | Essaie chaque coup en tenant compte de la meilleure réponse adverse. |
| Expert | Cherche jusqu’à la fin de la partie, avec une limite de temps. |
| LLM · Groq | En développement. Le menu reste ouvert et aucune partie ne démarre. |

Les anciennes parties « Tactique » et « Stratégique » utilisent respectivement
Intermédiaire et Minimax. Les quatre niveaux locaux fonctionnent sans clé Groq.

En Open, Minimax et Expert connaissent les deux mains. En Classique, ils
simulent une main possible à chaque décision en excluant les cartes déjà visibles.
Le calcul se fait en local. Les anciennes sauvegardes sans options gardent le
comportement historique de l’IA, qui connaissait les deux mains.

### Exemple de décision

Un coup permet de capturer deux cartes, mais le joueur peut en reprendre trois.
Le bilan est de −1. Un autre coup capture une carte et empêche toute reprise
immédiate. Le bilan est de +1. Intermédiaire choisit le premier, Minimax le second.

Dans `ia/minimax.py`, poser une carte ne change pas le total du joueur car elle
quitte sa main pour rejoindre le plateau. Chaque capture lui rapporte un point
et en retire un à son adversaire. Le calcul change donc de signe quand on change
de joueur. C’est la variante Négamax de Minimax.

Pour gagner du temps, le programme essaie et annule les coups sur une copie du
plateau. Il abandonne une branche dès qu’une réponse suffit à écarter le coup
étudié. C’est l’élagage alpha-bêta.

Expert commence par deux poses, puis essaie quatre, six et huit poses si le
plateau le permet. Après le premier calcul, il dispose de 0,5 seconde pour
approfondir la recherche. Si le temps est écoulé, il garde le dernier résultat
complet. En Open, il optimise le score de la manche quand il atteint la fin
de la recherche. Il peut aussi perdre si la distribution est défavorable.

### Pour intégrer Groq

Le choix `Groq` est réservé dans `ChoixIA.choisir` de `bot/interface.py`.
Quand le modèle fonctionnera, ajouter son cas dans `Manche.coup_ia` de
`bot/manche.py`, puis retirer le message d’attente du menu.
Le résultat attendu est un couple `(nom_de_carte, indice_de_case)` qui appartient
à `self.choix()`. Les cases vont de 0 pour A1 à 8 pour C3.
Le fichier `ia/llm.py` reste indépendant des quatre niveaux locaux.

## Vérifier le projet

Ces deux commandes fonctionnent hors ligne, sans jeton Discord.

```powershell
.\.venv\Scripts\python.exe -m unittest discover
.\.venv\Scripts\python.exe -m tests.mesure_ia
```

Les tests utilisent des interactions Discord simulées et des bases temporaires.
La deuxième commande compare les quatre niveaux sur les mêmes 32 positions par
tour. Elle mesure uniquement la décision de l’IA, sans le réseau ni le rendu.
