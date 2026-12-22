"""Choix de l’adversaire et réponse à un défi."""

import asyncio
import logging

import discord
from pymongo.errors import PyMongoError

from bot.navigation import ajouter_menu, retour_regles, salon_de_jeu
from bot.parties import ouvrir_partie
from jeu.regles import resume


class Invitation(discord.ui.View):
    """
    Objet permettant au joueur défié de répondre à une invitation

    Attributs : auteur -> discord.User | discord.Member
                adversaire -> discord.User | discord.Member
                options -> tuple[str, ...]
                message -> discord.Message | None
                fermee -> bool
                verrou -> asyncio.Lock
    """

    def __init__(
        self,
        auteur: discord.User | discord.Member,
        adversaire: discord.User | discord.Member,
        options: tuple[str, ...] = (),
    ) -> None:
        self.options = tuple(options)
        super().__init__(timeout=120)
        self.auteur = auteur
        self.adversaire = adversaire
        self.message: discord.Message | None = None
        self.fermee = False
        self.verrou = asyncio.Lock()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Vérifie que seul le joueur invité répond au défi."""
        if interaction.user.id == self.adversaire.id:
            return True
        await interaction.response.send_message(
            "Seul le joueur défié peut répondre à cette invitation.",
            ephemeral=True,
        )
        return False

    async def repondre(self, interaction: discord.Interaction, accepte: bool) -> None:
        """Lance le duel en cas d’accord ou ferme l’invitation."""
        await interaction.response.defer()
        async with self.verrou:
            if self.fermee:
                await interaction.followup.send("Cette invitation est terminée.", ephemeral=True)
                return
            if accepte:
                try:
                    if interaction.message is None:
                        return
                    await ouvrir_partie(
                        interaction.message,
                        self.auteur.id,
                        self.adversaire.id,
                        pseudos=[self.auteur.display_name, self.adversaire.display_name],
                        options=self.options,
                    )
                except PyMongoError:
                    logging.exception("Création du duel impossible")
                    await interaction.followup.send("Création impossible. Réessaie.", ephemeral=True)
                    return
                except discord.HTTPException:
                    await interaction.followup.send(
                        "Duel enregistré. Ouvre /reprendre pour le retrouver.", ephemeral=True
                    )
                self.fermee = True
                self.stop()
                return
            texte = f"{self.adversaire.mention} a refusé le défi de {self.auteur.mention}."
            self.fermee = True
            self.stop()
            await interaction.edit_original_response(
                content=texte,
                view=None,
                allowed_mentions=discord.AllowedMentions.none(),
            )

    @discord.ui.button(label="Accepter", style=discord.ButtonStyle.success)
    async def accepter(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await self.repondre(interaction, True)

    @discord.ui.button(label="Refuser", style=discord.ButtonStyle.danger)
    async def refuser(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await self.repondre(interaction, False)

    async def on_timeout(self) -> None:
        """Ferme le défi si le joueur ne répond pas dans les deux minutes."""
        async with self.verrou:
            if self.fermee or self.message is None:
                return
            self.fermee = True
            try:
                await self.message.edit(content="Le délai de réponse au défi est écoulé.", view=None)
            except discord.HTTPException:
                logging.info("Impossible de modifier le message du défi expiré", exc_info=True)


class ChoixAdversaire(discord.ui.View):
    """
    Menu pour choisir le joueur à défier

    Attributs : options -> tuple[str, ...]
                envoi_en_cours -> bool
    """

    def __init__(self, options: tuple[str, ...] = ()) -> None:
        super().__init__(timeout=180)
        self.options = tuple(options)
        self.envoi_en_cours = False
        retour_regles(self, self.options)

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="Choisis ton adversaire")
    async def selectionner(self, interaction: discord.Interaction, selection: discord.ui.UserSelect) -> None:
        """Envoie une invitation au membre choisi."""
        adversaire = selection.values[0]
        if adversaire.id == interaction.user.id or adversaire.bot:
            await interaction.response.edit_message(
                content="Choisis un autre joueur du serveur, avec un compte humain.",
                view=self,
            )
            return
        if self.envoi_en_cours:
            await interaction.response.defer()
            return

        self.envoi_en_cours = True
        await interaction.response.defer()
        invitation = Invitation(interaction.user, adversaire, self.options)
        try:
            invitation.message = await salon_de_jeu(interaction).send(
                f"{adversaire.mention}, {interaction.user.mention} te défie à Triple Triad !\n"
                f"**{resume(self.options)}** · Tu as deux minutes pour répondre.",
                view=invitation,
                allowed_mentions=discord.AllowedMentions(users=[adversaire]),
            )
        except discord.HTTPException:
            self.envoi_en_cours = False
            invitation.stop()
            await interaction.edit_original_response(
                content="Impossible de publier le défi dans ce salon. "
                "Vérifie que le bot peut y envoyer des messages, puis réessaie.",
                view=self,
            )
            return
        self.stop()
        await interaction.edit_original_response(
            content=f"Invitation publiée pour {adversaire.mention}.",
            view=ajouter_menu(discord.ui.View()),
        )
