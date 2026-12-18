import asyncio

import discord
from discord import app_commands

from bot.visuels import CASSIS, image_fiche
from jeu.carte import CATALOGUE_CARTES, Carte
from jeu.noms import ANCIENS_NOMS, cle_nom

PAR_NOM = {c.nom: c for c in CATALOGUE_CARTES}


NOMS_RECHERCHE = {c.nom: {cle_nom(c.nom)} for c in CATALOGUE_CARTES}
for ancien, nouveau in ANCIENS_NOMS.items():
    NOMS_RECHERCHE[nouveau].add(cle_nom(ancien))


def trouver_carte(nom):
    if nom in PAR_NOM:
        return PAR_NOM[nom]
    if nom in ANCIENS_NOMS:
        return PAR_NOM[ANCIENS_NOMS[nom]]
    cle = cle_nom(nom)
    return next((PAR_NOM[n] for n, cles in NOMS_RECHERCHE.items() if cle in cles), None)


def valeurs_chiffrees(valeurs):
    return " · ".join(f"{fleche} {Carte.formaterValeur(v)}" for fleche, v in zip("↑→↓←", valeurs))


def fiche(carte):
    embed = discord.Embed(title=carte.nom, colour=CASSIS,
                          description=f"Niveau {carte.niveau} · " + valeurs_chiffrees(
                              (carte.haut, carte.droite, carte.bas, carte.gauche)))
    embed.set_image(url="attachment://plat.png")
    return embed, discord.File(image_fiche(carte), filename="plat.png")


async def suggestions(interaction: discord.Interaction, current: str):
    cle = cle_nom(current)
    return [app_commands.Choice(name=f"{c.nom} · niv. {c.niveau}", value=c.nom)
            for c in CATALOGUE_CARTES if any(cle in variante for variante in NOMS_RECHERCHE[c.nom])][:25]


class Catalogue(discord.ui.View):
    def __init__(self, niveau=1, page=0):
        super().__init__(timeout=300)
        niveaux = sorted({c.niveau for c in CATALOGUE_CARTES})
        niveaux_menu = discord.ui.Select(placeholder="Choisis un niveau", row=0, options=[
            discord.SelectOption(label=f"Niveau {n}", value=str(n), default=n == niveau) for n in niveaux])
        async def changer(interaction):
            await interaction.response.edit_message(content="Choisis un plat pour voir sa fiche.",
                embed=None, attachments=[], view=Catalogue(int(niveaux_menu.values[0])))
        niveaux_menu.callback = changer
        self.add_item(niveaux_menu)
        plats = [c for c in CATALOGUE_CARTES if c.niveau == niveau]
        menu = discord.ui.Select(placeholder="Choisis un plat", row=1, options=[
            discord.SelectOption(label=c.nom) for c in plats[page*25:(page+1)*25]])
        async def ouvrir(interaction):
            embed, fichier = await asyncio.to_thread(fiche, PAR_NOM[menu.values[0]])
            await interaction.response.edit_message(content=None, embed=embed, attachments=[fichier], view=self)
        menu.callback = ouvrir
        self.add_item(menu)
        for suivant, label in ((page-1, "Précédent"), (page+1, "Suivant")):
            if 0 <= suivant < (len(plats)+24)//25:
                bouton = discord.ui.Button(label=label, row=2)
                async def tourner(interaction, p=suivant):
                    await interaction.response.edit_message(view=Catalogue(niveau, p))
                bouton.callback = tourner
                self.add_item(bouton)
