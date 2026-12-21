# Héberger Trivium sur Northflank

Le projet comprend un service Python et une base MongoDB privée. Le bot se connecte
à Discord et à Groq depuis le conteneur. Aucun site web ni port public à configurer.
Le Dockerfile lance les tests avant de produire l’image du bot. Northflank se charge
de construire cette image, même si Docker n’est pas installé sur le PC.

## 1. Créer la base

Dans **Northflank Cloud**, choisir **Sandbox**, puis créer le projet `trivium`
dans une région européenne disponible. Avant de valider chaque ressource, vérifier
que le plan reste gratuit. Ne pas activer de mise à niveau payante.

1. Dans le projet, ouvrir **Create new → Addon → MongoDB**.
2. Nommer la ressource `trivium-mongo`. Garder la version proposée et une instance.
3. Dans **Advanced options**, indiquer `trivium` comme **Custom database name**.
   Ce champ détermine le nom de la base utilisée par le bot. Il est distinct du nom
   de la ressource. Si la base existe déjà, relever son vrai nom pour la suite.
4. Activer TLS et laisser **Publicly accessible** désactivé. Créer la base et
   attendre qu’elle soit prête.

La base démarre vide. Les sauvegardes et journaux du PC restent dans le MongoDB
local. Pour conserver leur historique en ligne, faire une sauvegarde et suivre le
[guide d’import MongoDB](https://northflank.com/docs/v1/application/databases-and-persistence/migrate-data-to-northflank/migrate-your-mongodb-database-to-northflank)
avant la première partie. Conserver les mêmes identifiants de bot et de serveur pour
retrouver les messages existants. Ne jamais déposer une sauvegarde dans Git.

## 2. Configurer le bot

Après fusion des modifications dans `main`, ouvrir **Create new → Service → Combined**.
Connecter GitHub et autoriser uniquement le dépôt Trivium.

| Champ | Valeur |
| --- | --- |
| Nom du service | `trivium-bot` |
| Dépôt | `paulcrg/ESEOE2_Trivium_Projet_InfoPython_TripleTriad` |
| Branche suivie | `main` |
| Construction | Dockerfile à la racine du dépôt, contexte racine |
| Commande de départ | Garder celle de l’image, `python main.py` |
| Instances | 1 |
| Réseau | Aucun port exposé, aucune sonde HTTP |
| CI et CD | Activer les deux pour déployer les changements de `main` après les tests |

Renseigner les **variables d’exécution** (Runtime variables) avant le premier démarrage.
Ne jamais mettre les clés dans les arguments de construction, le code ou les captures
d’écran. Si la création du service démarre immédiatement, enregistrer les variables
puis redémarrer le service.

| Variable | Valeur à fournir |
| --- | --- |
| `DISCORD_TOKEN` | Jeton du bot qui doit rester en ligne |
| `DISCORD_GUILD_ID` | Identifiant numérique du serveur Discord de jeu |
| `MONGODB_URI` | Chaîne de connexion interne complète de l’utilisateur standard, fournie par l’addon |
| `MONGODB_DB` | `trivium`, ou le nom réel de la base si elle existe déjà |
| `GROQ_API_KEY` | Clé privée pour activer le mode Groq. Les autres modes fonctionnent sans elle |
| `GROQ_MODEL` | Facultatif. Par défaut, `openai/gpt-oss-20b` |

La chaîne MongoDB se trouve dans **Connection details**. On peut aussi lier
`mongoSrv` à un groupe de secrets d’exécution avec l’alias `MONGODB_URI`.
Conserver les paramètres de l’URI, dont ceux de TLS et d’authentification.
Éviter la chaîne administrateur, l’adresse publique et `127.0.0.1`.

## 3. Vérifier la première mise en ligne

1. Arrêter le bot local avec Ctrl+C avant d’activer le même jeton sur Northflank.
2. Dans les logs de construction, vérifier la réussite des tests. Dans les logs
   d’exécution, attendre la synchronisation des commandes puis « est en ligne ! ».
3. Sur Discord, essayer `/ping`, `/cartes`, un duel et une partie contre l’IA.
   Si Groq est configuré, vérifier que le bot joue sans utiliser le mode de secours.
4. Après une pose terminée, redémarrer le service et vérifier `/reprendre`.
   Éteindre le PC et refaire `/ping` depuis un téléphone.
5. Contrôler la mémoire et le CPU pendant plusieurs parties, notamment en Expert.

Si MongoDB échoue, vérifier l’URI interne, le nom de base et les droits de création
d’index. Si aucune commande n’apparaît, vérifier l’ID du serveur et les autorisations
de l’application Discord décrites dans le [README](../README.md).

## 4. Tester une modification sans perturber les joueurs

Les tests hors ligne fonctionnent pendant que le bot est en ligne.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover
```

Pour jouer en local en même temps, créer une **deuxième application Discord**
dans le [portail développeur](https://discord.com/developers/applications).
Inviter ce bot sur un serveur de test. Utiliser son propre jeton et l’ID du
serveur de test dans le `.env` du PC. Garder le MongoDB local avec une base
séparée, par exemple `trivium_dev`. Changer seulement l’ID du serveur ne suffit
pas pour faire tourner deux instances du même bot. Avec un seul jeton, arrêter
le service hébergé avant de lancer le bot local, puis faire l’inverse après le test.

```powershell
.\.venv\Scripts\python.exe main.py
```

Travailler sur une branche dédiée. Les changements locaux et les pushs sur cette
branche laissent la version en ligne intacte tant que seule `main` est suivie.
Après relecture, fusionner la pull request. Toute mise à jour de `main` déclenche
alors la construction. Un échec des tests bloque la nouvelle image.

Publier entre deux parties si possible. Northflank peut garder l’ancienne instance
active pendant le démarrage de la nouvelle. Si l’option **Recreate** est proposée,
elle évite ce chevauchement en acceptant une courte interruption. Si une version
pose problème, redéployer la dernière image fonctionnelle et corriger la branche
ou annuler le changement avec `git revert`. Un retour de version ne restaure pas la base.

## Références

- [Créer un service depuis GitHub](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code)
- [Créer MongoDB et lier ses secrets](https://northflank.com/docs/v1/application/databases-and-persistence/deploy-databases-on-northflank/deploy-mongodb-on-northflank)
- [Vérifier les limites de l’offre Sandbox](https://northflank.com/pricing)
