import asyncio
import logging
from weakref import WeakValueDictionary

import discord

from bot import preparations as base
from bot.catalogue import valeurs_chiffrees
from bot.manche import CASES, Manche
from bot.visuels import CASSIS, image_plateau

_verrous = WeakValueDictionary()


def verrou(message):
    return _verrous.setdefault(message, asyncio.Lock())


def lien(serveur, salon, message):
    return f"https://discord.com/channels/{serveur}/{salon}/{message}"


def bouton_lien(url):
    vue = discord.ui.View()
    vue.add_item(discord.ui.Button(label="Revenir au plateau", url=url))
    return vue


def noms_plateau(partie, serveur=None):
    if partie.pseudos:
        return partie.pseudos
    noms = []
    for identifiant in partie.joueurs:
        membre = serveur.get_member(identifiant) if serveur and hasattr(serveur, "get_member") else None
        noms.append(membre.display_name if membre else (f"Joueur · {identifiant}" if identifiant else "Trivium"))
    return noms


def presentation(partie, serveur=None):
    pseudos = noms_plateau(partie, serveur)
    joueurs = [partie.nom_joueur(i) for i in range(2)]
    scores = [partie.score(i) for i in range(2)]
    entete = f"● {joueurs[0]} (pétrole)  ·  ◆ {joueurs[1]} (miel)"
    if partie.niveau_ia:
        entete += f" ({partie.niveau_ia})"
    if partie.coups == 9:
        titre = "Égalité" if scores[0] == scores[1] else f"Victoire de {joueurs[scores.index(max(scores))]}"
        statut = f"**{titre} · {scores[0]}–{scores[1]}**"
        vue = Fin(demande=bool(partie.demandeur_revanche))
    else:
        statut = f"**Tour {partie.coups+1}/9** · À {partie.nom_joueur(partie.tour)} de jouer."
        vue = Plateau()
    embed = discord.Embed(title="Trivium · Triple Triad", colour=CASSIS,
                          description=f"{entete}\n{statut}")
    if partie.dernier:
        embed.add_field(name="Dernier tour", value=partie.dernier, inline=False)
    if partie.demandeur_revanche:
        embed.add_field(name="Revanche", value=f"<@{partie.demandeur_revanche}> propose de rejouer.")
    embed.set_image(url="attachment://plateau.png")
    resume = ", ".join(f"{CASES[i]} {nom} · {pseudos[partie.camps[i]]}" for i, nom in enumerate(partie.plateau) if nom)
    fichier = discord.File(image_plateau(partie, pseudos), filename="plateau.png",
                           description=resume or "Grille vide de trois lignes et trois colonnes.")
    return dict(content=None, embed=embed, attachments=[fichier], view=vue,
                allowed_mentions=discord.AllowedMentions.none())


async def retrouver_pseudos(message, partie):
    """Complète les anciennes sauvegardes quand Discord connaît encore les membres."""
    if partie.pseudos or not hasattr(message.guild, "fetch_member"):
        return partie
    noms = []
    for identifiant in partie.joueurs:
        if identifiant == 0:
            noms.append("Trivium")
            continue
        membre = message.guild.get_member(identifiant)
        if membre is None:
            try:
                membre = await message.guild.fetch_member(identifiant)
            except discord.HTTPException:
                return partie
        noms.append(membre.display_name)

    def enregistrer(etat):
        etat.pseudos = noms
    return base.modifier_partie(message.id, enregistrer)


async def actualiser(message):
    partie = base.lire_partie(message.id)
    partie = await retrouver_pseudos(message, partie)
    rendu = presentation(partie, message.guild)
    suite = base.suite_revanche(message.id) if partie.coups == 9 else None
    if suite:
        vue = rendu["view"]
        vue.remove_item(vue.revanche)
        vue.add_item(discord.ui.Button(label="Voir la revanche",
                     url=lien(message.guild.id, message.channel.id, suite[0])))
        rendu["embed"].remove_field(1)
    await message.edit(**rendu)


async def ouvrir_partie(message, premier, second, niveau="", origine=None, pseudos=None):
    partie = Manche.nouvelle(premier, second, niveau)
    partie.pseudos = pseudos
    base.creer_partie(message.id, message.guild.id, message.channel.id, partie, origine)
    await message.edit(**presentation(partie, message.guild))


async def nouveau_plateau(salon, premier, second, niveau="", origine=None, pseudos=None):
    message = await salon.send("Distribution des cartes…")
    try:
        await ouvrir_partie(message, premier, second, niveau, origine, pseudos)
    except Exception:
        if base.lire_partie(message.id) is None:
            await message.delete()
        raise
    return message


def presentation_main(message, partie, camp, selection=None):
    """Le fichier contient seulement les cartes du joueur qui a ouvert sa main."""
    main = partie.mains[camp]
    pseudos = noms_plateau(partie, message.guild)
    image = image_plateau(partie, pseudos, camp, selection)
    cases = [f"{CASES[i]} : {nom} ({pseudos[partie.camps[i]]})"
             for i, nom in enumerate(partie.plateau) if nom]
    cartes = [f"{i+1}. {nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for i, nom in enumerate(main)]
    description = "Plateau : " + (", ".join(cases) or "vide") + ". Ta main : " + ", ".join(cartes)
    fichier = discord.File(image, filename="main.png", description=description[:1024])
    embed = discord.Embed(colour=CASSIS)
    embed.set_image(url="attachment://main.png")
    vue = None
    if partie.coups == 9:
        texte = "La partie est terminée."
    elif partie.tour != camp:
        texte = "Ton adversaire est en train de jouer."
    elif selection is None:
        texte = f"Tour {partie.coups+1}/9 · Choisis un plat sous ta main."
        vue = MainPrivee(message, partie, camp)
    else:
        texte = f"**{selection}** · {valeurs_chiffrees(partie.valeurs[selection])}\nChoisis une case libre."
        vue = CasesPrivees(message, partie, partie.joueurs[camp], selection)
    return texte, embed, fichier, vue


async def changer_selection(interaction, message, joueur, coups, selection=None):
    if interaction.user.id != joueur:
        await interaction.response.send_message("Cette main appartient à un autre joueur.", ephemeral=True)
        return
    partie = base.lire_partie(message.id)
    if partie is None or partie.coups != coups:
        await interaction.response.edit_message(content="Le tour a changé. Rouvre ta main.",
                                                embed=None, attachments=[], view=None)
        return
    camp = partie.joueurs.index(joueur)
    texte, embed, fichier, vue = presentation_main(message, partie, camp, selection)
    await interaction.response.edit_message(content=texte, embed=embed, attachments=[fichier], view=vue)


class CasesPrivees(discord.ui.View):
    def __init__(self, message, partie, joueur, nom):
        super().__init__(timeout=300)
        self.message = message
        self.joueur = joueur
        self.nom = nom
        self.tour = partie.coups
        for i, position in enumerate(CASES):
            bouton = discord.ui.Button(label=position, row=i//3, disabled=partie.plateau[i] is not None)
            async def placer(interaction, case=i):
                await self.poser(interaction, case)
            bouton.callback = placer
            self.add_item(bouton)

    @discord.ui.button(label="Changer de carte", row=3)
    async def retour(self, interaction, bouton):
        await changer_selection(interaction, self.message, self.joueur, self.tour)
        self.stop()

    async def poser(self, interaction, case):
        if interaction.user.id != self.joueur:
            await interaction.response.send_message("Cette main appartient à un autre joueur.", ephemeral=True)
            return
        await interaction.response.defer()
        async with verrou(self.message.id):
            def appliquer(partie):
                if partie.coups != self.tour:
                    raise ValueError("Ce choix appartient à un ancien tour. Rouvre ta main.")
                partie.jouer_tour(self.joueur, self.nom, case)
            try:
                partie = base.modifier_partie(self.message.id, appliquer)
            except ValueError as erreur:
                await interaction.edit_original_response(content=str(erreur), embed=None, attachments=[], view=None)
                return
            try:
                partie = await retrouver_pseudos(self.message, partie)
                await self.message.edit(**presentation(partie, self.message.guild))
                texte = f"**{self.nom}** posée en **{CASES[case]}**."
            except discord.HTTPException:
                texte = "Coup enregistré. Utilise /reprendre pour rafraîchir le plateau."
            await interaction.edit_original_response(content=texte, embed=None, attachments=[], view=None)
            self.stop()


class MainPrivee(discord.ui.View):
    def __init__(self, message, partie, camp):
        super().__init__(timeout=300)
        for numero, nom in enumerate(partie.mains[camp], start=1):
            bouton = discord.ui.Button(label=f"{numero} · {nom}", row=0)

            async def choisir(interaction, plat=nom):
                await changer_selection(interaction, message, partie.joueurs[camp], partie.coups, plat)
                self.stop()

            bouton.callback = choisir
            self.add_item(bouton)


class Plateau(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ma main", style=discord.ButtonStyle.primary, custom_id="trivium:main")
    async def main(self, interaction, bouton):
        partie = base.lire_partie(interaction.message.id)
        if not partie or interaction.user.id not in partie.joueurs:
            await interaction.response.send_message("Cette main est réservée aux joueurs.", ephemeral=True)
            return
        camp = partie.joueurs.index(interaction.user.id)
        texte, embed, fichier, vue = presentation_main(interaction.message, partie, camp)
        if vue is None:
            await interaction.response.send_message(texte, embed=embed, file=fichier, ephemeral=True)
        else:
            await interaction.response.send_message(texte, embed=embed, file=fichier, view=vue, ephemeral=True)


class Fin(discord.ui.View):
    def __init__(self, demande=False):
        super().__init__(timeout=None)
        self.revanche.label = "Accepter la revanche" if demande else "Revanche"

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary, custom_id="trivium:revanche")
    async def revanche(self, interaction, bouton):
        await interaction.response.defer(ephemeral=True, thinking=True)
        avant = interaction.message
        joueur = interaction.user.id
        async with verrou(avant.id):
            partie = base.lire_partie(avant.id)
            if not partie or partie.coups != 9 or joueur not in partie.joueurs:
                await interaction.followup.send("Réservé aux joueurs d’une partie terminée.", ephemeral=True)
                return
            suite = base.suite_revanche(avant.id)
            if suite:
                url = lien(interaction.guild_id, interaction.channel_id, suite[0])
            elif partie.niveau_ia or (partie.demandeur_revanche and partie.demandeur_revanche != joueur):
                premier, second = partie.joueurs if partie.niveau_ia else reversed(partie.joueurs)
                noms = noms_plateau(partie, avant.guild)
                if not partie.niveau_ia:
                    noms = list(reversed(noms))
                message = await nouveau_plateau(avant.channel, premier, second, partie.niveau_ia, avant.id, noms)
                url = message.jump_url
                await actualiser(avant)
            else:
                def demander(manche):
                    manche.demandeur_revanche = joueur
                base.modifier_partie(avant.id, demander)
                await actualiser(avant)
                await interaction.followup.send("Revanche proposée. Ton adversaire peut cliquer sur **Accepter la revanche**.", ephemeral=True)
                return
            await interaction.followup.send("La revanche est ouverte.", view=bouton_lien(url), ephemeral=True)

    @discord.ui.button(label="Menu", custom_id="trivium:fin-menu")
    async def menu(self, interaction, bouton):
        from bot.interface import MenuAccueil, creer_embed_accueil
        await interaction.response.send_message(embed=creer_embed_accueil(), view=MenuAccueil(), ephemeral=True)


class Reprises(discord.ui.View):
    def __init__(self, lignes, page=0):
        super().__init__(timeout=300)
        options = []
        for salon, message, premier, second, coups in lignes[page*25:(page+1)*25]:
            statut = "terminée" if coups == 9 else f"tour {coups+1}/9"
            options.append(discord.SelectOption(label=f"{'Duel' if second else 'IA'} · {statut} · {message}",
                                                value=f"{salon}/{message}"))
        choix = discord.ui.Select(placeholder="Choisis une partie", options=options)
        async def choisir(interaction):
            salon, message = map(int, choix.values[0].split("/"))
            await retourner(interaction, salon, message)
        choix.callback = choisir
        self.add_item(choix)
        for suivant, label in ((page-1, "Précédent"), (page+1, "Suivant")):
            if 0 <= suivant < (len(lignes)+24)//25:
                bouton = discord.ui.Button(label=label)
                async def tourner(interaction, p=suivant):
                    await interaction.response.edit_message(view=Reprises(lignes, p))
                bouton.callback = tourner
                self.add_item(bouton)


async def retourner(interaction, salon, message):
    await interaction.response.defer(ephemeral=True, thinking=True)
    canal = interaction.client.get_partial_messageable(salon, guild_id=interaction.guild_id)
    async with verrou(message):
        try:
            await actualiser(canal.get_partial_message(message))
        except discord.NotFound:
            await interaction.followup.send("Le message du plateau a été supprimé.", ephemeral=True)
            return
        except discord.HTTPException:
            logging.warning("Rafraîchissement du plateau impossible", exc_info=True)
    await interaction.followup.send("Voici ton plateau.", ephemeral=True,
                                   view=bouton_lien(lien(interaction.guild_id, salon, message)))
