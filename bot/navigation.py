"""Boutons et fonctions utilisés dans plusieurs menus Discord."""

from collections.abc import Awaitable, Callable

import discord
from pymongo.errors import PyMongoError

Salon = discord.TextChannel | discord.Thread | discord.VoiceChannel | discord.StageChannel
Action = Callable[[discord.Interaction], Awaitable[None]]


class Bouton(discord.ui.Button):
    """
    Bouton qui appelle la fonction choisie lors de sa création

    Attributs : action -> Action
    """

    action: Action

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.action(interaction)


class Liste(discord.ui.Select):
    """
    Liste qui appelle une fonction quand le joueur fait son choix

    Attributs : action -> Action
    """

    action: Action

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.action(interaction)


def salon_de_jeu(interaction: discord.Interaction) -> Salon:
    """Renvoie le salon de jeu si son type permet d’envoyer des messages."""
    salon = interaction.channel
    if salon is None or isinstance(
        salon, (discord.DMChannel, discord.GroupChannel, discord.ForumChannel, discord.CategoryChannel)
    ):
        raise ValueError("Il faut un salon de jeu sur le serveur.")
    return salon


def prive(interaction: discord.Interaction) -> bool:
    """Indique si le message est privé."""
    message = interaction.message
    flags = getattr(message, "flags", None)
    return bool(flags and flags.ephemeral)


async def attendre(interaction: discord.Interaction) -> None:
    """Prévient Discord que la réponse arrivera après le calcul."""
    if prive(interaction):
        await interaction.response.defer()
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)


async def ouvrir(
    interaction: discord.Interaction,
    texte: str | None = None,
    *,
    embed: discord.Embed | None = None,
    vue: discord.ui.View | None = None,
    fichier: discord.File | None = None,
) -> None:
    """Modifie le menu privé ou en ouvre un depuis un message public."""
    if prive(interaction):
        await interaction.response.edit_message(
            content=texte, embed=embed, view=vue, attachments=[fichier] if fichier else []
        )
    else:
        options: dict = {"ephemeral": True}
        if fichier is not None:
            options["file"] = fichier
        if embed is not None:
            options["embed"] = embed
        if vue is not None:
            options["view"] = vue
        await interaction.response.send_message(texte, **options)


async def accueil(interaction: discord.Interaction) -> None:
    """Affiche le menu principal."""
    from bot.interface import MenuAccueil, creer_embed_accueil

    await ouvrir(interaction, embed=creer_embed_accueil(), vue=MenuAccueil())


def ajouter_menu(vue: discord.ui.View, ligne: int = 4) -> discord.ui.View:
    """Ajoute un bouton pour revenir au menu principal."""
    bouton = Bouton(label="Menu", row=ligne)
    bouton.action = accueil
    vue.add_item(bouton)
    return vue


def retour_regles(vue: discord.ui.View, options: tuple[str, ...]) -> None:
    """Permet de revenir au choix des règles sans perdre la sélection."""
    bouton = Bouton(label="Retour aux règles", row=1)

    async def revenir(interaction: discord.Interaction) -> None:
        from bot.interface import ChoixMode

        choix = ChoixMode(options)
        await ouvrir(interaction, choix.texte(), vue=choix)

    bouton.action = revenir
    vue.add_item(bouton)
    ajouter_menu(vue, 1)


class VueJeu(discord.ui.View):
    """
    Classe commune aux menus qui utilisent MongoDB
    """

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        """Prévient le joueur si la sauvegarde est indisponible."""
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
