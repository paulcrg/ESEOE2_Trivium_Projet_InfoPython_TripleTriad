import logging
import sqlite3

import discord

from bot.duels import ChoixAdversaire
from bot.entrainement import ouvrir_entrainement
from bot.preparations import lire_partie, parties_joueur, retrouver
from bot.parties import Reprises, retourner, creer_solo, ouvrir_main, verrou
from bot.catalogue import Catalogue
from bot.visuels import CASSIS


REGLES = (
    "**Triple Triad — règles de base**\n"
    "Chaque joueur reçoit **5 cartes**. Posez à tour de rôle une carte sur une case "
    "libre du plateau **3 × 3**.\n\n"
    "Chaque carte a quatre valeurs : **haut, droite, bas, gauche**. "
    "Le **A** vaut **10**. Si ta carte touche une carte adverse par un côté, "
    "compare les deux valeurs en contact. Si la tienne est strictement supérieure, "
    "tu captures cette carte. Une égalité ne change rien.\n\n"
    "Après neuf poses, compte les cartes de chaque camp, y compris la carte encore "
    "en main. Le meilleur score gagne. À 5–5, il y a égalité."
)


def creer_embed_accueil():
    return discord.Embed(
        title="Trivium • Triple Triad", colour=CASSIS,
        description=(
            "**Jouer** pour défier un membre ou affronter l’IA.\n"
            "**Entraînement** pour essayer une capture sur le plateau."
        ),
    )


async def afficher_preparation(interaction):
    lignes = parties_joueur(interaction.guild_id, interaction.user.id)
    actives = [ligne for ligne in lignes if ligne[4] < 9]
    if len(actives) == 1 or len(lignes) == 1:
        salon, message, *_ = (actives or lignes)[0]
        await retourner(interaction, salon, message)
        return
    if lignes:
        await interaction.response.send_message("Tes parties sur ce serveur", view=Reprises(lignes), ephemeral=True)
        return
    preparation = retrouver(interaction.guild_id, interaction.user.id)
    if preparation is None:
        texte = "Tu n’as encore aucune préparation sur ce serveur. Commence avec /jouer."
    else:
        adversaire, ia = preparation
        mode = f"Duel avec <@{adversaire}>" if adversaire is not None else f"IA · {ia}"
        texte = (
            f"**Ta dernière préparation**\n{mode}\n"
            "Cette préparation date de l’ancienne version. Lance une partie avec /jouer."
        )
    await interaction.response.send_message(texte, ephemeral=True)


class ChoixIA(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
        self.lancement = False

    @discord.ui.select(
        placeholder="Choisis la difficulté",
        options=[
            discord.SelectOption(label="Facile", value="Facile",
                                 description="Joue un coup au hasard"),
            discord.SelectOption(label="Intermédiaire", value="Intermédiaire",
                                 description="Cherche le coup qui capture le plus de cartes"),
            discord.SelectOption(label="Minimax", value="Minimax",
                                 description="Choisit son coup en anticipant ta meilleure réponse"),
            discord.SelectOption(label="Expert", value="Expert",
                                 description="Analyse plusieurs tours et cherche à prévoir la fin de partie"),
            discord.SelectOption(label="LLM · Groq (à venir)", value="Groq",
                                 description="En développement · Choisis un autre niveau pour jouer"),
        ],
    )
    async def choisir(self, interaction, selection):
        niveau = selection.values[0]
        if self.lancement:
            await interaction.response.defer()
            return
        if niveau == "Groq":
            await interaction.response.edit_message(
                content="Groq est en développement. Choisis l’un des quatre autres niveaux.",
                view=self,
            )
            return
        self.lancement = True
        if interaction.message.flags.ephemeral:
            await interaction.response.defer()
        else:
            await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            message = creer_solo(interaction, niveau)
        except (discord.HTTPException, sqlite3.Error):
            self.lancement = False
            logging.exception("Impossible d’ouvrir le plateau IA")
            await interaction.edit_original_response(content="Échec du lancement. Choisis à nouveau une difficulté.", view=self)
            return
        async with verrou(message.id):
            await ouvrir_main(interaction, message, lire_partie(message.id))
        self.stop()


class ChoixMode(discord.ui.View):
    @discord.ui.button(label="Défier un joueur", style=discord.ButtonStyle.primary)
    async def choisir_duel(self, interaction, bouton):
        await interaction.response.edit_message(content="Qui veux-tu défier ?", view=ChoixAdversaire())

    @discord.ui.button(label="Affronter l’IA", style=discord.ButtonStyle.primary)
    async def choisir_ia(self, interaction, bouton):
        await interaction.response.edit_message(content="Quelle IA veux-tu affronter ?", view=ChoixIA())


class MenuAccueil(discord.ui.View):
    # Des identifiants stables permettent aux menus publics de survivre au redémarrage.
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Jouer", style=discord.ButtonStyle.success, custom_id="trivium:jouer")
    async def jouer(self, interaction, bouton):
        if interaction.message.flags.ephemeral:
            await interaction.response.edit_message(content="Contre qui veux-tu jouer ?", embed=None, view=ChoixMode())
        else:
            await interaction.response.send_message("Contre qui veux-tu jouer ?", view=ChoixMode(), ephemeral=True)

    @discord.ui.button(label="Règles du jeu", style=discord.ButtonStyle.secondary, custom_id="trivium:regles")
    async def regles(self, interaction, bouton):
        await interaction.response.send_message(REGLES, ephemeral=True)

    @discord.ui.button(label="Entraînement", style=discord.ButtonStyle.primary, custom_id="trivium:plateau")
    async def plateau(self, interaction, bouton):
        await ouvrir_entrainement(interaction)

    @discord.ui.button(label="Reprendre", style=discord.ButtonStyle.secondary, custom_id="trivium:reprendre")
    async def reprendre(self, interaction, bouton):
        await afficher_preparation(interaction)

    @discord.ui.button(label="Cartes", style=discord.ButtonStyle.secondary, custom_id="trivium:catalogue")
    async def cartes(self, interaction, bouton):
        await interaction.response.send_message("Choisis un niveau puis un plat.", view=Catalogue(), ephemeral=True)
