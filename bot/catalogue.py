"""Recherche d’un plat et affichage de sa fiche."""

import asyncio
from collections.abc import Sequence

import discord
from discord import app_commands

from bot.navigation import Bouton, Liste, ajouter_menu, ouvrir
from bot.visuels import CASSIS, image_fiche
from jeu.carte import CATALOGUE_CARTES, Carte
from jeu.noms import ANCIENS_NOMS, cle_nom

PAR_NOM = {c.nom: c for c in CATALOGUE_CARTES}


PAR_NIVEAU = {
    n: [c.nom for c in CATALOGUE_CARTES if c.niveau == n]
    for n in sorted({c.niveau for c in CATALOGUE_CARTES})
}


NOMS_RECHERCHE = {c.nom: {cle_nom(c.nom)} for c in CATALOGUE_CARTES}
for ancien, nouveau in ANCIENS_NOMS.items():
    NOMS_RECHERCHE[nouveau].add(cle_nom(ancien))


def trouver_carte(nom: str) -> Carte | None:
    """Retrouve un plat même si le joueur utilise son ancien nom."""
    if nom in PAR_NOM:
        return PAR_NOM[nom]
    if nom in ANCIENS_NOMS:
        return PAR_NOM[ANCIENS_NOMS[nom]]
    cle = cle_nom(nom)
    for plat, variantes in NOMS_RECHERCHE.items():
        if cle in variantes:
            return PAR_NOM[plat]
    return None


def valeurs_chiffrees(valeurs: Sequence[int]) -> str:
    """Associe une flèche à chaque côté de la carte."""
    return " · ".join(f"{fleche} {Carte.formater_valeur(v)}" for fleche, v in zip("↑→↓←", valeurs))


def fiche(carte: Carte) -> tuple[discord.Embed, discord.File]:
    """Prépare la fiche du plat avec son image et ses quatre valeurs."""
    embed = discord.Embed(
        title=carte.nom,
        colour=CASSIS,
        description=f"Niveau {carte.niveau} · "
        + valeurs_chiffrees((carte.haut, carte.droite, carte.bas, carte.gauche)),
    )
    plats = PAR_NIVEAU[carte.niveau]
    embed.set_footer(text=f"Plat {plats.index(carte.nom) + 1} sur {len(plats)} · Niveau {carte.niveau}")
    embed.set_image(url="attachment://plat.png")
    return embed, discord.File(image_fiche(carte), filename="plat.png")


async def suggestions(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Propose au plus 25 plats pendant la saisie du nom."""
    cle = cle_nom(current)
    return [
        app_commands.Choice(name=f"{c.nom} · niv. {c.niveau}", value=c.nom)
        for c in CATALOGUE_CARTES
        if any(cle in variante for variante in NOMS_RECHERCHE[c.nom])
    ][:25]


async def ouvrir_catalogue(
    interaction: discord.Interaction, carte: Carte | None = None, texte: str | None = None
) -> None:
    """Ouvre le catalogue sur la carte demandée."""
    carte = carte or CATALOGUE_CARTES[0]
    embed, fichier = await asyncio.to_thread(fiche, carte)
    await ouvrir(interaction, texte, embed=embed, fichier=fichier, vue=Catalogue(carte))


class Catalogue(discord.ui.View):
    """
    Objet qui garde en mémoire le dernier plat consulté dans chaque niveau

    Attributs : positions -> dict[int, str]
                en_cours -> bool
    """

    def __init__(self, carte: Carte, positions: dict[int, str] | None = None) -> None:
        super().__init__(timeout=600)
        niveau = carte.niveau
        plats = PAR_NIVEAU[niveau]
        index = plats.index(carte.nom)
        self.positions = dict(positions or {})
        self.positions[niveau] = carte.nom
        self.en_cours = False

        for n, noms in PAR_NIVEAU.items():
            actif = n == niveau
            style = discord.ButtonStyle.success if actif else discord.ButtonStyle.secondary
            self.bouton(f"Niv. {n}", self.positions.get(n, noms[0]), 0, style, actif)

        # Discord limite une liste à 25 choix.
        debut = index // 25 * 25
        menu = Liste(placeholder="Choisis un plat", row=1)
        for nom in plats[debut : debut + 25]:
            c = PAR_NOM[nom]
            menu.add_option(
                label=nom,
                default=nom == carte.nom,
                description=valeurs_chiffrees((c.haut, c.droite, c.bas, c.gauche)),
            )

        async def choisir(interaction: discord.Interaction) -> None:
            await self.afficher(interaction, menu.values[0])

        menu.action = choisir
        self.add_item(menu)
        self.bouton("← Précédent", plats[index - 1], 2, bloque=len(plats) == 1)
        self.bouton("Suivant →", plats[(index + 1) % len(plats)], 2, bloque=len(plats) == 1)
        ajouter_menu(self, 2)

    def bouton(
        self,
        label: str,
        nom: str,
        ligne: int,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        bloque: bool = False,
    ) -> None:
        """Ajoute un bouton qui mène à une autre fiche."""
        bouton = Bouton(label=label, row=ligne, style=style, disabled=bloque)

        async def clic(interaction: discord.Interaction) -> None:
            await self.afficher(interaction, nom)

        bouton.action = clic
        self.add_item(bouton)

    async def afficher(self, interaction: discord.Interaction, nom: str) -> None:
        """Remplace la fiche affichée par celle du plat choisi."""
        if self.en_cours or self.is_finished():
            await interaction.response.defer()
            return
        self.en_cours = True
        try:
            carte = PAR_NOM[nom]
            embed, fichier = await asyncio.to_thread(fiche, carte)
            await interaction.response.edit_message(
                content=None, embed=embed, attachments=[fichier], view=Catalogue(carte, self.positions)
            )
            self.stop()
        finally:
            self.en_cours = False
