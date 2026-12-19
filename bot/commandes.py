import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from bot.catalogue import Catalogue, fiche, suggestions, trouver_carte
from bot.entrainement import ouvrir_entrainement
from bot.interface import ChoixMode, MenuAccueil, REGLES, afficher_preparation, creer_embed_accueil


class Commandes(commands.Cog):
    @app_commands.command(name="ping", description="Vérifier que Trivium est en ligne")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message("Pong ! Trivium est en ligne.")

    @app_commands.command(name="aide", description="Afficher les commandes de Trivium")
    async def aide(self, interaction: discord.Interaction) -> None:
        await self.afficher_aide(interaction)

    @app_commands.command(name="help", description="Afficher les commandes de Trivium")
    async def help(self, interaction: discord.Interaction) -> None:
        await self.afficher_aide(interaction)

    async def afficher_aide(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            "**Commandes de Trivium**\n"
            "/menu — Ouvrir le menu\n"
            "/jouer — Défier un joueur ou affronter l’IA\n"
            "/regles — Lire les règles de base\n"
            "/plateau — Essayer une capture en un coup\n"
            "/reprendre — Retrouver ton plateau sauvegardé\n"
            "/cartes — Parcourir les plats ou chercher une carte par nom\n"
            "/ping — Vérifier que le bot répond\n"
            "/aide ou /help — Afficher cette liste",
            ephemeral=True,
        )

    @app_commands.command(name="menu", description="Ouvrir le menu de Trivium")
    async def menu(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=creer_embed_accueil(), view=MenuAccueil())

    @app_commands.command(name="jouer", description="Défier un membre ou choisir une IA")
    async def jouer(self, interaction: discord.Interaction):
        choix = ChoixMode()
        await interaction.response.send_message(choix.texte(), view=choix, ephemeral=True)

    @app_commands.command(name="regles", description="Lire les règles de Triple Triad")
    async def regles(self, interaction: discord.Interaction):
        await interaction.response.send_message(REGLES, ephemeral=True)

    @app_commands.command(name="plateau", description="T’entraîner à capturer une carte en un coup")
    async def plateau(self, interaction: discord.Interaction):
        await ouvrir_entrainement(interaction)

    @app_commands.command(name="reprendre", description="Retrouver une partie sur ce serveur")
    async def reprendre(self, interaction: discord.Interaction):
        await afficher_preparation(interaction)

    @app_commands.command(name="cartes", description="Parcourir les plats de Trivium ou afficher une fiche")
    @app_commands.describe(plat="Nom du plat")
    @app_commands.autocomplete(plat=suggestions)
    async def cartes(self, interaction: discord.Interaction, plat: str | None = None):
        if plat is None:
            await interaction.response.send_message("Choisis un niveau puis un plat.", view=Catalogue(), ephemeral=True)
            return
        carte = trouver_carte(plat)
        if carte is None:
            await interaction.response.send_message("Plat introuvable. Choisis une suggestion ou ouvre /cartes.", ephemeral=True)
            return
        embed, fichier = await asyncio.to_thread(fiche, carte)
        await interaction.response.send_message(embed=embed, file=fichier, ephemeral=True)
