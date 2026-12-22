"""Commandes que les joueurs peuvent taper dans Discord."""

import discord
from discord import app_commands
from discord.ext import commands

from bot.catalogue import ouvrir_catalogue, suggestions, trouver_carte
from bot.entrainement import ouvrir_entrainement
from bot.interface import REGLES, ChoixMode, afficher_preparation
from bot.navigation import accueil, ajouter_menu


class Commandes(commands.Cog):
    """
    Classe qui regroupe les commandes disponibles sur Discord
    """

    @app_commands.command(name="ping", description="Vérifier que Trivium est en ligne")
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            "Pong ! Trivium est en ligne.", ephemeral=True, view=ajouter_menu(discord.ui.View())
        )

    @app_commands.command(name="aide", description="Afficher les commandes de Trivium")
    async def aide(self, interaction: discord.Interaction) -> None:
        await self.afficher_aide(interaction)

    @app_commands.command(name="help", description="Afficher les commandes de Trivium")
    async def help(self, interaction: discord.Interaction) -> None:
        await self.afficher_aide(interaction)

    async def afficher_aide(self, interaction: discord.Interaction) -> None:
        """Affiche la même liste de commandes pour /aide et /help."""
        await interaction.response.send_message(
            "**Commandes de Trivium**\n"
            "/menu — Ouvrir le menu\n"
            "/jouer — Défier un joueur ou affronter l’IA\n"
            "/regles — Lire les règles de base\n"
            "/plateau — Résoudre trois défis de capture\n"
            "/reprendre — Retrouver ton plateau sauvegardé\n"
            "/cartes — Parcourir les plats ou chercher une carte par nom\n"
            "/ping — Vérifier que le bot répond\n"
            "/aide ou /help — Afficher cette liste",
            ephemeral=True,
            view=ajouter_menu(discord.ui.View()),
        )

    @app_commands.command(name="menu", description="Ouvrir le menu de Trivium")
    async def menu(self, interaction: discord.Interaction) -> None:
        await accueil(interaction)

    @app_commands.command(name="jouer", description="Défier un membre ou choisir une IA")
    async def jouer(self, interaction: discord.Interaction) -> None:
        choix = ChoixMode()
        await interaction.response.send_message(choix.texte(), view=choix, ephemeral=True)

    @app_commands.command(name="regles", description="Lire les règles de Triple Triad")
    async def regles(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(REGLES, ephemeral=True, view=ajouter_menu(discord.ui.View()))

    @app_commands.command(name="plateau", description="Résoudre trois défis de capture")
    async def plateau(self, interaction: discord.Interaction) -> None:
        await ouvrir_entrainement(interaction)

    @app_commands.command(name="reprendre", description="Retrouver une partie sur ce serveur")
    async def reprendre(self, interaction: discord.Interaction) -> None:
        await afficher_preparation(interaction)

    @app_commands.command(name="cartes", description="Parcourir les plats de Trivium ou afficher une fiche")
    @app_commands.describe(plat="Nom du plat")
    @app_commands.autocomplete(plat=suggestions)
    async def cartes(self, interaction: discord.Interaction, plat: str | None = None) -> None:
        carte = trouver_carte(plat) if plat else None
        texte = "Plat introuvable. Choisis un plat dans la liste." if plat and carte is None else None
        await ouvrir_catalogue(interaction, carte, texte)
