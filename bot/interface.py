"""Menu principal et choix des règles avant de jouer."""

import asyncio
import logging

import discord
from pymongo.errors import PyMongoError

from bot.catalogue import ouvrir_catalogue
from bot.duels import ChoixAdversaire
from bot.entrainement import ouvrir_entrainement
from bot.navigation import Bouton, VueJeu, ajouter_menu, attendre, ouvrir, retour_regles
from bot.parties import Reprises, creer_solo, ouvrir_main, retourner, verrou
from bot.preparations import lire_partie, parties_joueur
from bot.visuels import CASSIS
from ia.llm import cle_configuree
from jeu.regles import resume

REGLES = (
    "**Triple Triad — règles de base**\n"
    "Chaque joueur reçoit **5 cartes**. Posez à tour de rôle une carte sur une case "
    "libre du plateau **3 × 3**.\n\n"
    "Chaque carte a quatre valeurs : **haut, droite, bas, gauche**. "
    "Le **A** vaut **10**. Si ta carte touche une carte adverse par un côté, "
    "compare les deux valeurs en contact. Si la tienne est strictement supérieure, "
    "tu captures cette carte. Une égalité ne change rien.\n\n"
    "**Score initial · 5–5**. Chaque carte que tu contrôles vaut un point, "
    "en main comme sur la grille. Une pose seule ne change rien au score. "
    "Une capture te donne un point et en retire un à l’adversaire. "
    "La dernière carte en main compte aussi. À 5–5 après neuf poses, il y a égalité.\n\n"
    "**Chaque côté est testé**. Une pose peut prendre de 0 à 4 cartes, sans diagonale. "
    "Une carte peut être reprise dès le coup suivant.\n"
    "**Open** révèle les cartes restantes aux deux joueurs.\n"
    "**Identique** retourne les cartes adverses si au moins deux contacts sont à égalité.\n"
    "**Plus** retourne les cartes adverses dont les sommes en contact sont égales. "
    "Un allié peut compléter la paire. Ces prises spéciales déclenchent un **combo** "
    "par supériorité stricte à partir des cartes retournées.\n"
    "**Mort subite** relance à 5–5 avec les cinq cartes contrôlées par chaque camp."
)


def creer_embed_accueil() -> discord.Embed:
    """Prépare le message du menu principal."""
    return discord.Embed(
        title="Trivium • Triple Triad",
        colour=CASSIS,
        description=(
            "**Jouer** pour défier un membre ou affronter l’IA.\n"
            "**Entraînement** pour essayer une capture sur le plateau."
        ),
    )


async def afficher_preparation(interaction: discord.Interaction) -> None:
    """Ouvre la seule sauvegarde disponible ou propose une liste de parties."""
    await attendre(interaction)
    if interaction.guild_id is None:
        await interaction.edit_original_response(content="Ouvre cette commande depuis le serveur de jeu.")
        return
    try:
        lignes = await asyncio.to_thread(parties_joueur, interaction.guild_id, interaction.user.id)
        if len(lignes) == 1:
            salon, message, *_ = lignes[0]
            await retourner(interaction, salon, message, acquitte=True)
            return
        vue: discord.ui.View
        if lignes:
            texte, vue = "Tes parties sur ce serveur", Reprises(lignes)
        else:
            texte, vue = "Aucune partie sur ce serveur. Choisis tes règles pour commencer.", ChoixMode()
    except PyMongoError:
        texte, vue = "Sauvegardes indisponibles. Vérifie MongoDB puis réessaie.", MenuAccueil()
    await interaction.edit_original_response(content=texte, embed=None, attachments=[], view=vue)


class ChoixIA(VueJeu):
    """
    Menu pour choisir le niveau du bot avant de lancer une partie

    Attributs : options -> tuple[str, ...]
                lancement -> bool
    """

    def __init__(self, options: tuple[str, ...] = ()) -> None:
        self.options = tuple(options)
        super().__init__(timeout=180)
        self.lancement = False
        retour_regles(self, self.options)

    @discord.ui.select(
        placeholder="Choisis la difficulté",
        options=[
            discord.SelectOption(label="Facile", value="Facile", description="Joue un coup au hasard"),
            discord.SelectOption(
                label="Intermédiaire",
                value="Intermédiaire",
                description="Random · Tire au sort parmi les coups qui capturent le plus de cartes",
            ),
            discord.SelectOption(
                label="Minimax",
                value="Minimax",
                description="Choisit son coup en anticipant ta meilleure réponse",
            ),
            discord.SelectOption(
                label="Expert",
                value="Expert",
                description="Analyse plusieurs tours et cherche à prévoir la fin de partie",
            ),
            discord.SelectOption(
                label="LLM · Groq",
                value="Groq",
                description="Le modèle choisit son coup à partir des cartes visibles",
            ),
        ],
    )
    async def choisir(self, interaction: discord.Interaction, selection: discord.ui.Select) -> None:
        """Lance la partie avec le niveau choisi."""
        niveau = selection.values[0]
        if self.lancement:
            await interaction.response.defer()
            return
        if niveau == "Groq" and not cle_configuree():
            await interaction.response.edit_message(
                content="Groq n’est pas configuré. Choisis un autre niveau ou demande au responsable du bot d’ajouter GROQ_API_KEY.",
                view=self,
            )
            return
        self.lancement = True
        await attendre(interaction)
        try:
            message = await creer_solo(interaction, niveau, options=self.options)
            partie = await asyncio.to_thread(lire_partie, message.id)
            if partie is None:
                self.lancement = False
                await interaction.edit_original_response(
                    content="Sauvegarde introuvable. Réessaie.", view=self
                )
                return
        except (discord.HTTPException, PyMongoError):
            self.lancement = False
            logging.exception("Impossible d’ouvrir le plateau IA")
            await interaction.edit_original_response(
                content="Échec du lancement. Choisis à nouveau une difficulté.", view=self
            )
            return
        async with verrou(message.id):
            await ouvrir_main(interaction, message, partie)
        self.stop()


class ChoixMode(VueJeu):
    """
    Menu permettant de choisir les règles de la partie

    Attributs : options -> tuple[str, ...]
    """

    def __init__(self, options: tuple[str, ...] = ("cache",)) -> None:
        super().__init__(timeout=180)
        self.options = options
        for cle, label, ligne in (
            ("cache", "Classique", 0),
            ("open", "Open", 0),
            ("identique", "Identique", 1),
            ("plus", "Plus", 1),
            ("mort", "Mort subite", 1),
        ):
            style = discord.ButtonStyle.success if cle in options else discord.ButtonStyle.secondary
            bouton = Bouton(label=label, style=style, row=ligne)

            async def modifier(interaction: discord.Interaction, choix: str = cle) -> None:
                options = list(self.options)
                if choix in ("cache", "open"):
                    options[0] = choix
                elif choix in options:
                    options.remove(choix)
                else:
                    options.append(choix)
                nouvelle = ChoixMode(tuple(options))
                await interaction.response.edit_message(content=nouvelle.texte(), view=nouvelle)
                self.stop()

            bouton.action = modifier
            self.add_item(bouton)
        ajouter_menu(self, 2)

    def texte(self) -> str:
        """Résume les règles sélectionnées par le joueur."""
        return (
            f"**Règles de la partie**  ·  {resume(self.options)}\n"
            "**Mains** · Classique les cache. Open les révèle.\n"
            "**Captures** · Identique exige deux égalités. Plus exige deux sommes égales.\n"
            "**À 5–5** · "
            + (
                "Nouvelle manche avec les cartes contrôlées."
                if "mort" in self.options
                else "Match nul. Active Mort subite pour rejouer."
            )
            + "\nLes choix actifs sont en vert. Choisis ensuite ton adversaire."
        )

    @discord.ui.button(label="Défier un joueur", style=discord.ButtonStyle.primary, row=2)
    async def choisir_duel(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=f"**{resume(self.options)}** · Qui veux-tu défier ?", view=ChoixAdversaire(self.options)
        )

    @discord.ui.button(label="Affronter l’IA", style=discord.ButtonStyle.primary, row=2)
    async def choisir_ia(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content=f"**{resume(self.options)}** · Quelle difficulté ?", view=ChoixIA(self.options)
        )


class MenuAccueil(VueJeu):
    """
    Menu principal du bot Discord
    """

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Jouer", style=discord.ButtonStyle.success, custom_id="trivium:jouer")
    async def jouer(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        choix = ChoixMode()
        await ouvrir(interaction, choix.texte(), vue=choix)

    @discord.ui.button(label="Règles du jeu", style=discord.ButtonStyle.secondary, custom_id="trivium:regles")
    async def regles(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await ouvrir(interaction, REGLES, vue=ajouter_menu(discord.ui.View()))

    @discord.ui.button(label="Entraînement", style=discord.ButtonStyle.primary, custom_id="trivium:plateau")
    async def plateau(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await ouvrir_entrainement(interaction)

    @discord.ui.button(label="Reprendre", style=discord.ButtonStyle.secondary, custom_id="trivium:reprendre")
    async def reprendre(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await afficher_preparation(interaction)

    @discord.ui.button(label="Cartes", style=discord.ButtonStyle.secondary, custom_id="trivium:catalogue")
    async def cartes(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await ouvrir_catalogue(interaction)
