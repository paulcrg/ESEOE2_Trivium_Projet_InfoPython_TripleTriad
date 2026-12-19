import asyncio
import logging
from pymongo.errors import PyMongoError

import discord

from bot.navigation import ajouter_menu, retour_regles
from bot.parties import ouvrir_partie
from jeu.regles import resume


class Invitation(discord.ui.View):
    def __init__(self, serveur, auteur, adversaire, options=()):
        self.options = tuple(options)
        super().__init__(timeout=120)
        self.serveur = serveur
        self.auteur = auteur
        self.adversaire = adversaire
        self.message = None
        self.fermee = False
        self.verrou = asyncio.Lock()

    async def interaction_check(self, interaction):
        if interaction.user.id == self.adversaire.id:
            return True
        await interaction.response.send_message(
            "Seul le joueur défié peut répondre à cette invitation.", ephemeral=True,
        )
        return False

    async def repondre(self, interaction, accepte):
        await interaction.response.defer()
        async with self.verrou:
            if self.fermee:
                await interaction.followup.send("Cette invitation est terminée.", ephemeral=True)
                return
            if accepte:
                try:
                    await ouvrir_partie(interaction.message, self.auteur.id, self.adversaire.id,
                                        pseudos=[self.auteur.display_name, self.adversaire.display_name],
                                        options=self.options)
                except PyMongoError:
                    logging.exception("Création du duel impossible")
                    await interaction.followup.send("Création impossible. Réessaie.", ephemeral=True)
                    return
                except discord.HTTPException:
                    await interaction.followup.send("Duel enregistré. Ouvre /reprendre pour le retrouver.", ephemeral=True)
                self.fermee = True
                self.stop()
                return
            else:
                texte = f"{self.adversaire.mention} a refusé le défi de {self.auteur.mention}."
            self.fermee = True
            self.stop()
            await interaction.edit_original_response(
                content=texte, view=None, allowed_mentions=discord.AllowedMentions.none(),
            )

    @discord.ui.button(label="Accepter", style=discord.ButtonStyle.success)
    async def accepter(self, interaction, bouton):
        await self.repondre(interaction, True)

    @discord.ui.button(label="Refuser", style=discord.ButtonStyle.danger)
    async def refuser(self, interaction, bouton):
        await self.repondre(interaction, False)

    async def on_timeout(self):
        async with self.verrou:
            if self.fermee or self.message is None:
                return
            self.fermee = True
            try:
                await self.message.edit(content="Le délai de réponse au défi est écoulé.", view=None)
            except discord.HTTPException:
                logging.info("Impossible de modifier le message du défi expiré", exc_info=True)


class ChoixAdversaire(discord.ui.View):
    def __init__(self, options=()):
        super().__init__(timeout=180)
        self.options = tuple(options)
        self.envoi_en_cours = False
        retour_regles(self)

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="Choisis ton adversaire")
    async def selectionner(self, interaction, selection):
        adversaire = selection.values[0]
        if adversaire.id == interaction.user.id or adversaire.bot:
            await interaction.response.edit_message(
                content="Choisis un autre joueur du serveur, avec un compte humain.", view=self,
            )
            return
        if self.envoi_en_cours:
            await interaction.response.defer()
            return

        self.envoi_en_cours = True
        await interaction.response.defer()
        invitation = Invitation(interaction.guild_id, interaction.user, adversaire, self.options)
        try:
            invitation.message = await interaction.channel.send(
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
            content=f"Invitation publiée pour {adversaire.mention}.", view=ajouter_menu(discord.ui.View()),
        )
