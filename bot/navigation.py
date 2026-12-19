"""Navigation privée. Seule l’entrée depuis une commande ou un panneau public crée un message."""
import discord
from pymongo.errors import PyMongoError


def prive(interaction):
    return bool(getattr(getattr(getattr(interaction, "message", None), "flags", None), "ephemeral", False))


async def attendre(interaction):
    if prive(interaction):
        await interaction.response.defer()
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)


async def ouvrir(interaction, texte=None, *, embed=None, vue=None, fichier=None):
    if prive(interaction):
        await interaction.response.edit_message(content=texte, embed=embed, view=vue,
                                                attachments=[fichier] if fichier else [])
    else:
        options = {"file": fichier} if fichier else {}
        await interaction.response.send_message(texte, embed=embed, view=vue, ephemeral=True, **options)


async def accueil(interaction):
    from bot.interface import MenuAccueil, creer_embed_accueil
    await ouvrir(interaction, embed=creer_embed_accueil(), vue=MenuAccueil())


def ajouter_menu(vue, ligne=4):
    bouton = discord.ui.Button(label="Menu", row=ligne)
    bouton.callback = accueil
    vue.add_item(bouton)
    return vue


def retour_regles(vue):
    bouton = discord.ui.Button(label="Retour aux règles", row=1)

    async def revenir(interaction):
        from bot.interface import ChoixMode
        choix = ChoixMode(vue.options)
        await ouvrir(interaction, choix.texte(), vue=choix)

    bouton.callback = revenir
    vue.add_item(bouton)
    ajouter_menu(vue, 1)


class VueJeu(discord.ui.View):
    async def on_error(self, interaction, error, item):
        if not isinstance(error, PyMongoError):
            return await super().on_error(interaction, error, item)
        texte = "MongoDB est indisponible. Vérifie le tour avec Reprendre avant de rejouer."
        if prive(interaction):
            if interaction.response.is_done():
                await interaction.edit_original_response(content=texte)
            else:
                await interaction.response.edit_message(content=texte)
        elif interaction.response.is_done():
            await interaction.followup.send(texte, ephemeral=True)
        else:
            await interaction.response.send_message(texte, ephemeral=True)
