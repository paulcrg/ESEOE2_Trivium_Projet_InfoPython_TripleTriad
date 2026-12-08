import asyncio
import logging
from weakref import WeakValueDictionary

import discord

from bot import preparations as base
from bot.catalogue import valeurs_chiffrees
from bot.manche import CASES, NOM_BOT, Manche
from bot.visuels import CASSIS, image_plateau, titre_partie

_verrous = WeakValueDictionary()

# Une réponse privée par joueur et par partie. Les jetons restent en mémoire.
_mains_ouvertes = {}


def oublier_main(cle):
    entree = _mains_ouvertes.pop(cle, None)
    if entree:
        entree[1].cancel()


def retenir_main(message, joueur, interaction):
    cle = (message.id, joueur)
    oublier_main(cle)
    delai = max(0, (interaction.expires_at - discord.utils.utcnow()).total_seconds())
    minuteur = asyncio.get_running_loop().call_later(delai, oublier_main, cle)
    _mains_ouvertes[cle] = (interaction, minuteur)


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
        return [pseudo if joueur else NOM_BOT for joueur, pseudo in zip(partie.joueurs, partie.pseudos)]
    noms = []
    for identifiant in partie.joueurs:
        membre = serveur.get_member(identifiant) if serveur and hasattr(serveur, "get_member") else None
        noms.append(membre.display_name if membre else (f"Joueur · {identifiant}" if identifiant else NOM_BOT))
    return noms


def presentation(partie, serveur=None, image=None):
    pseudos = noms_plateau(partie, serveur)
    joueurs = [partie.nom_joueur(i) for i in range(2)]
    scores = [partie.score(i) for i in range(2)]
    entete = f"● {joueurs[0]} (pétrole)  ·  ◆ {joueurs[1]} (miel)"

    if partie.coups == 9:
        titre = "Égalité" if scores[0] == scores[1] else f"Victoire de {joueurs[scores.index(max(scores))]}"
        statut = f"**{titre} · {scores[0]}–{scores[1]}**"
        vue = Fin(demande=bool(partie.demandeur_revanche))
    else:
        statut = f"**Tour {partie.coups+1}/9** · À {partie.nom_joueur(partie.tour)} de jouer."
        vue = Plateau()
    embed = discord.Embed(title=titre_partie(partie, pseudos), colour=CASSIS,
                          description=f"{entete}\n{statut}")
    if partie.dernier:
        embed.add_field(name="Dernier tour", value=partie.dernier, inline=False)
    if partie.demandeur_revanche:
        embed.add_field(name="Revanche", value=f"<@{partie.demandeur_revanche}> propose de rejouer.")
    embed.set_image(url="attachment://plateau.jpg")
    resume = ", ".join(f"{CASES[i]} {nom} · {pseudos[partie.camps[i]]}" for i, nom in enumerate(partie.plateau) if nom)
    if image is None:
        image = image_plateau(partie, pseudos)
    fichier = discord.File(image, filename="plateau.jpg",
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
            noms.append(NOM_BOT)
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


async def rendu_public(message, partie):
    image = await asyncio.to_thread(image_plateau, partie, noms_plateau(partie, message.guild))
    return presentation(partie, message.guild, image)


async def actualiser(message):
    partie = base.lire_partie(message.id)
    partie = await retrouver_pseudos(message, partie)
    rendu = await rendu_public(message, partie)
    suite = base.suite_revanche(message.id) if partie.coups == 9 else None
    if suite:
        vue = rendu["view"]
        vue.remove_item(vue.revanche)
        vue.add_item(discord.ui.Button(label="Voir la revanche",
                     url=lien(message.guild.id, message.channel.id, suite[0])))
        rendu["embed"].remove_field(1)
    await message.edit(**rendu)
    return partie


async def ouvrir_partie(message, premier, second, niveau="", origine=None, pseudos=None):
    partie = Manche.nouvelle(premier, second, niveau)
    partie.pseudos = pseudos
    base.creer_partie(message.id, message.guild.id, message.channel.id, partie, origine)
    rendu = await rendu_public(message, partie)
    await message.edit(**rendu)


def creer_solo(interaction, niveau, origine=None):
    # Identifiant durable de la manche, indépendant du message privé utilisé à la reprise.
    message = interaction.channel.get_partial_message(interaction.id)
    partie = Manche.nouvelle(interaction.user.id, 0, niveau)
    partie.solo_prive = True
    partie.pseudos = [interaction.user.display_name, NOM_BOT]
    base.creer_partie(message.id, interaction.guild_id, interaction.channel_id, partie, origine)
    return message


async def nouveau_plateau(salon, premier, second, niveau="", origine=None, pseudos=None):
    partie = Manche.nouvelle(premier, second, niveau)
    partie.pseudos = pseudos
    serveur = salon.guild
    image = await asyncio.to_thread(image_plateau, partie, noms_plateau(partie, serveur))
    rendu = presentation(partie, serveur, image)
    fichiers = rendu.pop("attachments")
    message = await salon.send(files=fichiers, **rendu)
    try:
        base.creer_partie(message.id, serveur.id, salon.id, partie, origine)
    except Exception:
        await message.delete()
        raise
    return message


async def presentation_main(message, partie, camp):
    """Le fichier contient seulement les cartes du joueur qui a ouvert sa main."""
    main = partie.mains[camp]
    pseudos = noms_plateau(partie, message.guild)
    image = await asyncio.to_thread(image_plateau, partie, pseudos, camp)
    cases = [f"{CASES[i]} : {nom} ({pseudos[partie.camps[i]]})"
             for i, nom in enumerate(partie.plateau) if nom]
    cartes = [f"{i+1}. {nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for i, nom in enumerate(main)]
    description = "Plateau : " + (", ".join(cases) or "vide") + ". Ta main : " + ", ".join(cartes)
    fichier = discord.File(image, filename="main.jpg", description=description[:1024])
    embed = discord.Embed(title=titre_partie(partie, pseudos), colour=CASSIS)
    embed.set_image(url="attachment://main.jpg")
    if partie.coups == 9:
        premier, second = partie.score(0), partie.score(1)
        if premier == second:
            resultat = "Égalité"
        elif partie.score(camp) > partie.score(1-camp):
            resultat = "Tu as gagné !"
        else:
            resultat = "Ton adversaire a gagné."
        texte = f"{resultat} · {pseudos[0]} {premier} – {second} {pseudos[1]}"
        vue = FinSolo(message) if partie.solo_prive else bouton_lien(lien(message.guild.id, message.channel.id, message.id))
    elif partie.tour != camp:
        texte = "Au tour de ton adversaire. Ta main se mettra à jour ici."
        vue = Attente(message, partie.joueurs[camp], partie.coups)
    else:
        texte = f"Tour {partie.coups+1}/9 · Choisis un plat, puis sa case."
        vue = MainPrivee(message, partie, camp)
    if partie.dernier:
        texte = partie.dernier + "\n" + texte
    return dict(content=texte, embed=embed, attachments=[fichier], view=vue,
                allowed_mentions=discord.AllowedMentions.none())


async def afficher_main(interaction, message, partie, joueur):
    camp = partie.joueurs.index(joueur)
    rendu = await presentation_main(message, partie, camp)
    await interaction.edit_original_response(**rendu)
    if partie.coups == 9:
        oublier_main((message.id, joueur))
    else:
        retenir_main(message, joueur, interaction)


async def ouvrir_main(interaction, message, partie):
    """L'interaction a déjà été acquittée sur une réponse privée."""
    joueur = interaction.user.id
    precedente = _mains_ouvertes.get((message.id, joueur))
    await afficher_main(interaction, message, partie, joueur)
    if precedente:
        try:
            await precedente[0].delete_original_response()
        except discord.HTTPException:
            pass  # Discord peut déjà avoir fermé l'ancienne main.


async def changer_selection(interaction, message, joueur, coups, selection=None):
    if interaction.user.id != joueur:
        await interaction.response.send_message("Cette main appartient à un autre joueur.", ephemeral=True)
        return
    tour_en_cours = verrou(message.id)
    differe = tour_en_cours.locked()
    if differe:
        await interaction.response.defer()
    editer = interaction.edit_original_response if differe else interaction.response.edit_message
    async with tour_en_cours:
        partie = base.lire_partie(message.id)
        if partie is None:
            await editer(content="Partie introuvable.", embed=None, attachments=[], view=None)
            return
        if partie.coups != coups:
            if not differe:
                await interaction.response.defer()
            await afficher_main(interaction, message, partie, joueur)
            return
        camp = partie.joueurs.index(joueur)
        if partie.tour != camp:
            texte = "Au tour de ton adversaire. Ta main se mettra à jour ici."
            vue = Attente(message, joueur, coups)
        elif selection is None:
            texte = "Choisis le plat à poser."
            vue = MainPrivee(message, partie, camp)
        else:
            texte = f"**{selection}** · {valeurs_chiffrees(partie.valeurs[selection])}\nChoisis une case libre."
            vue = CasesPrivees(message, partie, joueur, selection)
        # Sans attachments ni embed, Discord garde l'image déjà affichée.
        await editer(content=texte, view=vue)
        retenir_main(message, joueur, interaction)


class Attente(discord.ui.View):
    def __init__(self, message, joueur, coups):
        super().__init__(timeout=900)
        self.message = message
        self.joueur = joueur
        self.coups = coups

    @discord.ui.button(label="Actualiser")
    async def actualiser(self, interaction, bouton):
        await changer_selection(interaction, self.message, self.joueur, self.coups)


async def mettre_a_jour_ecrans(message, partie, interaction):
    async def public():
        rendu = await rendu_public(message, partie)
        await message.edit(**rendu)

    async def prive(joueur, reponse):
        try:
            await afficher_main(reponse, message, partie, joueur)
        except (discord.NotFound, discord.Forbidden):
            oublier_main((message.id, joueur))
        except discord.HTTPException:
            # Au prochain clic, la vue relira le coup déjà enregistré en base.
            logging.warning("Mise à jour de la main impossible pour la partie %s", message.id, exc_info=True)

    if partie.solo_prive:
        await prive(interaction.user.id, interaction)
        return
    mises_a_jour = [public(), prive(interaction.user.id, interaction)]
    for joueur in partie.joueurs:
        if joueur != interaction.user.id:
            autre = _mains_ouvertes.get((message.id, joueur))
            if autre:
                mises_a_jour.append(prive(joueur, autre[0]))
    # Chaque écran reçoit le même tour, même si une autre édition échoue.
    resultats = await asyncio.gather(*mises_a_jour, return_exceptions=True)
    for erreur in resultats:
        if isinstance(erreur, discord.HTTPException):
            logging.warning("Plateau public indisponible pour la partie %s : %s", message.id, erreur)
        elif isinstance(erreur, BaseException):
            raise erreur


class CasesPrivees(discord.ui.View):
    def __init__(self, message, partie, joueur, nom):
        super().__init__(timeout=900)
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
                partie = await asyncio.to_thread(base.modifier_partie, self.message.id, appliquer)
            except ValueError:
                partie = base.lire_partie(self.message.id)
                if partie is None:
                    await interaction.edit_original_response(content="Partie introuvable.", embed=None, attachments=[], view=None)
                else:
                    await afficher_main(interaction, self.message, partie, self.joueur)
                return
            partie = await retrouver_pseudos(self.message, partie)
            await mettre_a_jour_ecrans(self.message, partie, interaction)


class MainPrivee(discord.ui.View):
    def __init__(self, message, partie, camp):
        super().__init__(timeout=900)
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
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with verrou(interaction.message.id):
            partie = base.lire_partie(interaction.message.id)
            await ouvrir_main(interaction, interaction.message, partie)


class FinSolo(discord.ui.View):
    def __init__(self, message):
        super().__init__(timeout=900)
        self.message = message

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary)
    async def revanche(self, interaction, bouton):
        await interaction.response.defer()
        async with verrou(self.message.id):
            partie = base.lire_partie(self.message.id)
            if not partie or interaction.user.id != partie.joueurs[0] or partie.coups != 9:
                return
            suite = base.suite_revanche(self.message.id)
            if suite:
                message = interaction.channel.get_partial_message(suite[0])
            else:
                message = creer_solo(interaction, partie.niveau_ia, self.message.id)
            async with verrou(message.id):
                await afficher_main(interaction, message, base.lire_partie(message.id), interaction.user.id)

    @discord.ui.button(label="Menu")
    async def menu(self, interaction, bouton):
        from bot.interface import MenuAccueil, creer_embed_accueil
        await interaction.response.edit_message(content=None, embed=creer_embed_accueil(),
                                                attachments=[], view=MenuAccueil())


class Fin(discord.ui.View):
    def __init__(self, demande=False):
        super().__init__(timeout=None)
        self.revanche.label = "Accepter la revanche" if demande else "Revanche"

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary, custom_id="trivium:revanche")
    async def revanche(self, interaction, bouton):
        await interaction.response.defer()
        avant = interaction.message
        joueur = interaction.user.id
        async with verrou(avant.id):
            partie = base.lire_partie(avant.id)
            if not partie or partie.coups != 9 or joueur not in partie.joueurs:
                await interaction.followup.send("Réservé aux joueurs d’une partie terminée.", ephemeral=True)
                return
            suite = base.suite_revanche(avant.id)
            if suite:
                await actualiser(avant)
                return
            if partie.niveau_ia or (partie.demandeur_revanche and partie.demandeur_revanche != joueur):
                premier, second = partie.joueurs if partie.niveau_ia else reversed(partie.joueurs)
                noms = noms_plateau(partie, avant.guild)
                if not partie.niveau_ia:
                    noms = list(reversed(noms))
                await nouveau_plateau(avant.channel, premier, second, partie.niveau_ia, avant.id, noms)
                await actualiser(avant)
            else:
                def demander(manche):
                    manche.demandeur_revanche = joueur
                base.modifier_partie(avant.id, demander)
                await actualiser(avant)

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
            await retourner(interaction, salon, message, depuis_liste=True)
        choix.callback = choisir
        self.add_item(choix)
        for suivant, label in ((page-1, "Précédent"), (page+1, "Suivant")):
            if 0 <= suivant < (len(lignes)+24)//25:
                bouton = discord.ui.Button(label=label)
                async def tourner(interaction, p=suivant):
                    await interaction.response.edit_message(view=Reprises(lignes, p))
                bouton.callback = tourner
                self.add_item(bouton)


async def retourner(interaction, salon, message, depuis_liste=False):
    if depuis_liste:
        await interaction.response.defer()
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)
    canal = interaction.client.get_partial_messageable(salon, guild_id=interaction.guild_id)
    plateau = canal.get_partial_message(message)
    async with verrou(message):
        partie = base.lire_partie(message)
        if partie is None or interaction.user.id not in partie.joueurs:
            await interaction.edit_original_response(content="Partie introuvable.", view=None)
            return
        if partie.solo_prive:
            await ouvrir_main(interaction, plateau, partie)
            return
        try:
            partie = await actualiser(plateau)
        except discord.NotFound:
            await interaction.edit_original_response(content="Le plateau de cette partie a été supprimé.", view=None)
            return
        except discord.HTTPException:
            logging.warning("Impossible de rafraîchir le plateau public", exc_info=True)
        await ouvrir_main(interaction, plateau, partie)
