# Trivium

Notre projet d’informatique de deuxième année à l’ESEO est un bot Discord.
On joue sur une grille de neuf cases avec des cartes illustrées par des plats.
On peut défier un autre joueur ou affronter le bot.

## Démarrer le bot sous Windows

Avec Python 3.12, depuis le dossier du projet dans PowerShell, exécuter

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
`/reprendre`. Les autres commandes sont `/aide`, `/ping`, `/regles`, `/plateau` et `/cartes`.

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

Minimax et Expert connaissent les deux mains, comme l’ancien mode Stratégique.
Les cartes adverses restent masquées dans Discord. Le calcul se fait en local.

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
complet. Il joue de façon optimale pour le score final quand il atteint la fin
de la partie. Il peut aussi perdre si la distribution est défavorable.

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
