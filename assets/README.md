# Trivium · Cassis

![Bannière Trivium](discord/banniere-cassis.png)

Le T raclette est le logo du bot Discord Trivium, un jeu de Triple Triad dont les cartes représentent des plats. Le rose pâle sur fond cassis est la version principale.

## Fichiers à utiliser

| Usage | Fichier |
| --- | --- |
| Avatar principal du bot | [PNG carré · 1024 × 1024](discord/avatar-cassis-1024.png) |
| Avatar pour les vignettes | [512 × 512](discord/avatar-cassis-512.png) · [128 × 128](discord/avatar-cassis-128.png) |
| Avatar inversé, T cassis sur fond rose | [PNG · 512 × 512](discord/avatar-inverse-512.png) |
| Bannière du projet ou en-tête de README | [PNG · 1360 × 480](discord/banniere-cassis.png) · [SVG](discord/banniere-cassis.svg) |
| Monogramme sur fond transparent | [Rose](logos/monogramme-rose.svg) · [Cassis](logos/monogramme-cassis.svg) · [Noir](logos/monogramme-noir.svg) · [Blanc](logos/monogramme-blanc.svg) |
| Signature horizontale avec le nom Trivium | [Rose sur fond sombre](logos/signature-rose.svg) · [Cassis sur fond clair](logos/signature-cassis.svg) |
| Dos de toutes les cartes du jeu | [PNG · 800 × 1140](cartes/dos-trivium.png) · [SVG](cartes/dos-trivium.svg) |
| Invitation et sélecteur de cartes en contexte | [Planche Cassis (PDF)](references/charte-cassis.pdf) |

Chaque monogramme et chaque signature existe aussi en PNG transparent dans le dossier `logos/`. Les avatars sont centrés pour le recadrage circulaire. Les SVG sont autonomes et le lettrage est converti en tracés.

## Palette

| Élément | Couleur | Application |
| --- | --- | --- |
| Cassis | `#452A45` | Fond de l’avatar, de la bannière et du dos de carte |
| Rose pâle | `#F4D4E1` | Monogramme et nom Trivium sur fond cassis |
| Mauve | `#A87998` | Liseré des messages enrichis et grille au dos des cartes |

Les trois couleurs et l’entier correspondant à l’accent Discord sont disponibles dans [palette.json](palette.json).

## Dans le dépôt

Depuis le README situé à la racine du dépôt, la bannière s’insère avec cette ligne.

```markdown
![Trivium](assets/trivium/discord/banniere-cassis.png)
```

Pour appliquer le mauve à une invitation créée avec `discord.py`, utilise la valeur hexadécimale de l’accent.

```python
import discord

invitation = discord.Embed(title="Invitation au duel", colour=0xA87998)
```

