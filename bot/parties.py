import asyncio
import logging
from time import perf_counter
from weakref import WeakValueDictionary

import discord

from bot import preparations as base
from bot.navigation import VueJeu, ajouter_menu, attendre, prive
from bot.catalogue import valeurs_chiffrees
from bot.manche import CASES, NOM_BOT, Manche
from jeu.regles import resume
from bot.visuels import CASSIS, dessiner_plateau, image_plateau, titre_partie

DUREE_POSE = 1.8
DELAI_RETOUR = 0.20
SEUIL_LENT = 0.8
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
    return ajouter_menu(vue)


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
    embed.set_footer(text=bilan(partie))
    if partie.demandeur_revanche:
        embed.add_field(name="Revanche", value=f"<@{partie.demandeur_revanche}> propose de rejouer.")
    embed.set_image(url="attachment://plateau.jpg")
    resume = ", ".join(f"{CASES[i]} {nom} · {pseudos[partie.camps[i]]}" for i, nom in enumerate(partie.plateau) if nom)
    if image is None:
        image = image_plateau(partie, pseudos)
    fichier = discord.File(image, filename="plateau.jpg",
                           description=f"{scores[0]} – {scores[1]}. " + (resume or "Grille vide de trois lignes et trois colonnes."))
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
    return await asyncio.to_thread(base.modifier_partie, message.id, enregistrer)


async def rendu_public(message, partie, plateau=None):
    image = await asyncio.to_thread(image_plateau, partie, noms_plateau(partie, message.guild), None, plateau)
    return presentation(partie, message.guild, image)


async def actualiser(message):
    partie = await asyncio.to_thread(base.lire_partie, message.id)
    partie = await retrouver_pseudos(message, partie)
    rendu = await rendu_public(message, partie)
    suite = await asyncio.to_thread(base.suite_revanche, message.id) if partie.coups == 9 else None
    if suite:
        vue = rendu["view"]
        vue.remove_item(vue.revanche)
        vue.add_item(discord.ui.Button(label="Voir la revanche",
                     url=lien(message.guild.id, message.channel.id, suite[0])))
        rendu["embed"].clear_fields()
    await message.edit(**rendu)
    return partie


async def ouvrir_partie(message, premier, second, niveau="", origine=None, pseudos=None, options=()):
    partie = Manche.nouvelle(premier, second, niveau, options)
    partie.pseudos = pseudos
    await asyncio.to_thread(base.creer_partie, message.id, message.guild.id, message.channel.id, partie, origine)
    rendu = await rendu_public(message, partie)
    await message.edit(**rendu)


async def creer_solo(interaction, niveau, origine=None, options=()):
    # Identifiant durable de la manche, indépendant du message privé utilisé à la reprise.
    message = interaction.channel.get_partial_message(interaction.id)
    partie = Manche.nouvelle(interaction.user.id, 0, niveau, options)
    partie.solo_prive = True
    partie.pseudos = [interaction.user.display_name, NOM_BOT]
    await asyncio.to_thread(base.creer_partie, message.id, interaction.guild_id, interaction.channel_id, partie, origine)
    return message


async def nouveau_plateau(salon, premier, second, niveau="", origine=None, pseudos=None, options=()):
    partie = Manche.nouvelle(premier, second, niveau, options)
    partie.pseudos = pseudos
    serveur = salon.guild
    image = await asyncio.to_thread(image_plateau, partie, noms_plateau(partie, serveur))
    rendu = presentation(partie, serveur, image)
    fichiers = rendu.pop("attachments")
    message = await salon.send(files=fichiers, **rendu)
    try:
        await asyncio.to_thread(base.creer_partie, message.id, serveur.id, salon.id, partie, origine)
    except Exception:
        await message.delete()
        raise
    return message


def bilan(partie: Manche) -> str:
    mention = "Score final · dernière carte incluse" if partie.coups == 9 else "Score · grille + main"
    if partie.source_ia == "Intermédiaire":
        mention += " · Groq indisponible, coup joué par l’IA locale"
    return f"{resume(partie.options)} · Manche {partie.numero} · {mention}"


async def presentation_main(message, partie, camp, plateau=None):
    """La main adverse est réservée aux participants ayant choisi Open."""
    main = partie.mains[camp]
    pseudos = noms_plateau(partie, message.guild)
    image = await asyncio.to_thread(image_plateau, partie, pseudos, camp, plateau)
    cases = [f"{CASES[i]} : {nom} ({pseudos[partie.camps[i]]})"
             for i, nom in enumerate(partie.plateau) if nom]
    cartes = [f"{i+1}. {nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for i, nom in enumerate(main)]
    description = (f"{pseudos[0]} {partie.score(0)} – {partie.score(1)} {pseudos[1]}. "
                   "Plateau : " + (", ".join(cases) or "vide") + ". Ta main : " + ", ".join(cartes))
    if "open" in partie.options:
        # L'image contient les deux mains. Leur texte reste disponible aux lecteurs d'écran.
        autres = [f"{nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for nom in partie.mains[1-camp]]
        description += ". Main adverse : " + (", ".join(autres) or "vide")
    fichier = discord.File(image, filename="main.jpg", description=description[:1024])
    embed = discord.Embed(title=titre_partie(partie, pseudos), colour=CASSIS)
    embed.set_image(url="attachment://main.jpg")
    embed.set_footer(text=bilan(partie))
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
        vue = Attente(message, partie.joueurs[camp], partie.version)
    else:
        texte = f"Tour {partie.coups+1}/9 · Choisis un plat, puis sa case."
        vue = MainPrivee(message, partie, camp)
    if partie.numero > 1 and not partie.coups:
        texte = f"Mort subite · Manche {partie.numero}\n{texte}"
    return dict(content=texte, embed=embed, attachments=[fichier], view=vue,
                allowed_mentions=discord.AllowedMentions.none())


async def afficher_main(interaction, message, partie, joueur):
    camp = partie.joueurs.index(joueur)
    rendu = await presentation_main(message, partie, camp)
    await envoyer_main(interaction, message, partie, joueur, rendu)


async def envoyer_main(interaction, message, partie, joueur, rendu, direct=False):
    try:
        if direct:
            await interaction.response.edit_message(**rendu)
        else:
            await interaction.edit_original_response(**rendu)
    except (discord.NotFound, TimeoutError):
        # Si le clic a expiré pendant l'envoi, essayer le jeton de la sélection
        # précédente. On ne rejoue jamais le tour et on reste sur la même main.
        precedente = _mains_ouvertes.get((message.id, joueur))
        if not direct or not precedente or precedente[0] is interaction:
            raise
        if not interaction.message or not precedente[0].message:
            raise
        if precedente[0].message.id != interaction.message.id:
            raise
        interaction = precedente[0]
        for fichier in rendu["attachments"]:
            fichier.reset()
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
    # Deux clics sur le même plateau public ouvrent deux réponses privées distinctes.
    if precedente and not (prive(interaction) and prive(precedente[0])
                           and precedente[0].message.id == interaction.message.id):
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
    async with tour_en_cours:
        lecture = asyncio.create_task(asyncio.to_thread(base.lire_partie, message.id))
        if not differe and not (await asyncio.wait([lecture], timeout=DELAI_RETOUR))[0]:
            await interaction.response.defer()
            differe = True
        partie = await lecture
        editer = interaction.edit_original_response if differe else interaction.response.edit_message
        if partie is None:
            await editer(content="Partie introuvable.", embed=None, attachments=[], view=None)
            return
        if partie.version != coups:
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


class Attente(VueJeu):
    def __init__(self, message, joueur, coups):
        super().__init__(timeout=900)
        self.message = message
        self.joueur = joueur
        self.coups = coups

    @discord.ui.button(label="Actualiser")
    async def actualiser(self, interaction, bouton):
        await changer_selection(interaction, self.message, self.joueur, self.coups)


async def mettre_a_jour_ecrans(message, partie, interaction, plateau, main, direct):
    async def public():
        rendu = await rendu_public(message, partie, plateau)
        await message.edit(**rendu)

    async def prive(joueur, reponse):
        try:
            if joueur == interaction.user.id:
                await envoyer_main(reponse, message, partie, joueur, main, direct)
            else:
                camp = partie.joueurs.index(joueur)
                rendu = await presentation_main(message, partie, camp, plateau)
                await envoyer_main(reponse, message, partie, joueur, rendu)
        except (discord.NotFound, discord.Forbidden):
            oublier_main((message.id, joueur))
        except (discord.HTTPException, TimeoutError):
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


class CasesPrivees(VueJeu):
    def __init__(self, message, partie, joueur, nom):
        super().__init__(timeout=900)
        self.message = message
        self.joueur = joueur
        self.nom = nom
        self.tour = partie.version
        self.etapes = []
        self.attendre_groq = partie.niveau_ia == "Groq" and partie.solo_prive and partie.coups < 8
        self.en_cours = False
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

    async def preparer(self, case, avant_ia=None):
        debut = perf_counter()
        self.etapes.clear()
        partie = await asyncio.to_thread(
            base.jouer_tour, self.message.id, self.tour, self.joueur, self.nom, case, self.etapes, avant_ia
        )
        jeu = perf_counter() - debut
        partie = await retrouver_pseudos(self.message, partie)

        # En duel, la même grille sert au message public et aux deux mains.
        plateau = None
        if not partie.solo_prive:
            noms = noms_plateau(partie, self.message.guild)
            plateau = await asyncio.to_thread(dessiner_plateau, partie, noms)
        camp = partie.joueurs.index(self.joueur)
        # On prépare uniquement l'image à afficher en premier.
        etat = self.etapes[-1] if self.etapes else partie
        main = await presentation_main(self.message, etat, camp, None if self.etapes else plateau)
        return partie, plateau, main, jeu, perf_counter() - debut - jeu

    async def poser(self, interaction, case):
        if interaction.user.id != self.joueur:
            await interaction.response.send_message("Cette main appartient à un autre joueur.", ephemeral=True)
            return
        if self.en_cours:
            await interaction.response.defer()
            return

        self.en_cours = True
        try:
            await self.traiter_clic(interaction, case)
        finally:
            self.en_cours = False

    async def apercu_groq(self, interaction, calcul, pose):
        # La pose a été validée sur la version lue en base. Si le clic est
        # périmé, le calcul se termine sans produire de pose.
        await asyncio.wait([calcul, pose], return_when=asyncio.FIRST_COMPLETED)
        if not pose.done():
            return 0
        etat = pose.result()
        rendu = await presentation_main(self.message, etat, etat.joueurs.index(self.joueur))
        rendu.update(view=None, content="**Groq prépare sa réponse…**")
        try:
            await interaction.edit_original_response(**rendu)
        except (discord.HTTPException, TimeoutError):
            logging.warning("Aperçu Groq indisponible")
            return 0
        return perf_counter() + DUREE_POSE

    async def traiter_clic(self, interaction, case):
        debut = perf_counter()
        tour = verrou(self.message.id)
        direct = not tour.locked() and not self.attendre_groq
        if not direct:
            await interaction.response.defer()

        async with tour:
            attente = perf_counter() - debut
            fin_apercu = 0
            if self.attendre_groq:
                boucle = asyncio.get_running_loop()
                pose = boucle.create_future()

                def signaler(etat):
                    boucle.call_soon_threadsafe(pose.set_result, etat)

                calcul = asyncio.create_task(self.preparer(case, signaler))
                fin_apercu = await self.apercu_groq(interaction, calcul, pose)
            else:
                calcul = asyncio.create_task(self.preparer(case))
            # Réponse unique dans le cas courant. Si le calcul dure, donner
            # un retour sur la même main pendant que le bot continue à jouer.
            confirmation = 0
            if direct:
                finis, _ = await asyncio.wait([calcul], timeout=DELAI_RETOUR)
                if not finis:
                    direct = False
                    debut_confirmation = perf_counter()
                    try:
                        await interaction.response.edit_message(
                            content=f"**{self.nom}** en **{CASES[case]}** · Calcul du tour…",
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                    except (discord.HTTPException, TimeoutError):
                        logging.warning("Confirmation du clic impossible", exc_info=True)
                    confirmation = perf_counter() - debut_confirmation

            try:
                partie, plateau, main, jeu, rendu = await calcul
            except ValueError:
                if direct:
                    await interaction.response.defer()
                partie = await asyncio.to_thread(base.lire_partie, self.message.id)
                if partie is None:
                    await interaction.edit_original_response(content="Partie introuvable.", embed=None, attachments=[], view=None)
                else:
                    await afficher_main(interaction, self.message, partie, self.joueur)
                return

            pause = max(0, fin_apercu - perf_counter())
            if pause:
                await asyncio.sleep(pause)
            if self.etapes:
                intermediaire = self.etapes.pop()
                apercu = main
                apercu["view"] = None
                annonce = "5–5 · Mort subite…" if intermediaire.coups == 9 else "Trivium prépare sa réponse…"
                apercu["content"] = f"**{annonce}**"
                editer = interaction.response.edit_message if direct else interaction.edit_original_response
                try:
                    await editer(**apercu)
                except (discord.HTTPException, TimeoutError):
                    logging.warning("Affichage intermédiaire indisponible", exc_info=True)
                else:
                    direct = False
                    pause = DUREE_POSE

                # La génération du plateau final se fait pendant la pause, sans
                # attendre 1,8 s de plus si l'aperçu n'a pas pu être envoyé.
                camp = partie.joueurs.index(self.joueur)
                final = presentation_main(self.message, partie, camp, plateau)
                if pause:
                    main, _ = await asyncio.gather(final, asyncio.sleep(pause))
                else:
                    main = await final

            debut_envoi = perf_counter()
            await mettre_a_jour_ecrans(self.message, partie, interaction, plateau, main, direct)
            fin = perf_counter()
            if fin - debut - pause >= SEUIL_LENT:
                logging.warning(
                    "Tour lent (%s) | attente %.0f ms | jeu et MongoDB %.0f ms | "
                    "rendu joueur %.0f ms | confirmation en parallèle %.0f ms | "
                    "mise à jour des écrans %.0f ms | total %.0f ms",
                    partie.niveau_ia or "Duel", attente * 1000, jeu * 1000, rendu * 1000,
                    confirmation * 1000, (fin - debut_envoi) * 1000, (fin - debut - pause) * 1000,
                )


class MainPrivee(VueJeu):
    def __init__(self, message, partie, camp):
        super().__init__(timeout=900)
        for numero, nom in enumerate(partie.mains[camp], start=1):
            bouton = discord.ui.Button(label=f"{numero} · {nom}", row=0)

            async def choisir(interaction, plat=nom):
                await changer_selection(interaction, message, partie.joueurs[camp], partie.version, plat)
                self.stop()

            bouton.callback = choisir
            self.add_item(bouton)


class Plateau(VueJeu):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ma main", style=discord.ButtonStyle.primary, custom_id="trivium:main")
    async def main(self, interaction, bouton):
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with verrou(interaction.message.id):
            partie = await asyncio.to_thread(base.lire_partie, interaction.message.id)
            if not partie or interaction.user.id not in partie.joueurs:
                await interaction.edit_original_response(content="Cette main est réservée aux joueurs.")
                return
            await ouvrir_main(interaction, interaction.message, partie)


class FinSolo(VueJeu):
    def __init__(self, message):
        super().__init__(timeout=900)
        self.message = message

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary)
    async def revanche(self, interaction, bouton):
        await interaction.response.defer()
        async with verrou(self.message.id):
            partie = await asyncio.to_thread(base.lire_partie, self.message.id)
            if not partie or interaction.user.id != partie.joueurs[0] or partie.coups != 9:
                return
            suite = await asyncio.to_thread(base.suite_revanche, self.message.id)
            if suite:
                message = interaction.channel.get_partial_message(suite[0])
            else:
                message = await creer_solo(interaction, partie.niveau_ia, self.message.id, partie.options)
            async with verrou(message.id):
                await afficher_main(interaction, message, await asyncio.to_thread(base.lire_partie, message.id), interaction.user.id)

    @discord.ui.button(label="Menu")
    async def menu(self, interaction, bouton):
        from bot.interface import MenuAccueil, creer_embed_accueil
        await interaction.response.edit_message(content=None, embed=creer_embed_accueil(),
                                                attachments=[], view=MenuAccueil())


class Fin(VueJeu):
    def __init__(self, demande=False):
        super().__init__(timeout=None)
        self.revanche.label = "Accepter la revanche" if demande else "Revanche"

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary, custom_id="trivium:revanche")
    async def revanche(self, interaction, bouton):
        await interaction.response.defer()
        avant = interaction.message
        joueur = interaction.user.id
        async with verrou(avant.id):
            partie = await asyncio.to_thread(base.lire_partie, avant.id)
            if not partie or partie.coups != 9 or joueur not in partie.joueurs:
                await interaction.followup.send("Réservé aux joueurs d’une partie terminée.", ephemeral=True)
                return
            suite = await asyncio.to_thread(base.suite_revanche, avant.id)
            if suite:
                await actualiser(avant)
                return
            if partie.niveau_ia or (partie.demandeur_revanche and partie.demandeur_revanche != joueur):
                premier, second = partie.joueurs if partie.niveau_ia else reversed(partie.joueurs)
                noms = noms_plateau(partie, avant.guild)
                if not partie.niveau_ia:
                    noms = list(reversed(noms))
                await nouveau_plateau(avant.channel, premier, second, partie.niveau_ia, avant.id, noms, partie.options)
                await actualiser(avant)
            else:
                def demander(manche):
                    manche.demandeur_revanche = joueur
                await asyncio.to_thread(base.modifier_partie, avant.id, demander)
                await actualiser(avant)

    @discord.ui.button(label="Menu", custom_id="trivium:fin-menu")
    async def menu(self, interaction, bouton):
        from bot.interface import MenuAccueil, creer_embed_accueil
        await interaction.response.send_message(embed=creer_embed_accueil(), view=MenuAccueil(), ephemeral=True)


class Reprises(VueJeu):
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
        ajouter_menu(self)
        for suivant, label in ((page-1, "Précédent"), (page+1, "Suivant")):
            if 0 <= suivant < (len(lignes)+24)//25:
                bouton = discord.ui.Button(label=label)
                async def tourner(interaction, p=suivant):
                    await interaction.response.edit_message(view=Reprises(lignes, p))
                bouton.callback = tourner
                self.add_item(bouton)


async def retourner(interaction, salon, message, *, acquitte=False):
    if not acquitte:
        await attendre(interaction)
    canal = interaction.client.get_partial_messageable(salon, guild_id=interaction.guild_id)
    plateau = canal.get_partial_message(message)
    async with verrou(message):
        partie = await asyncio.to_thread(base.lire_partie, message)
        if partie is None or interaction.user.id not in partie.joueurs:
            await interaction.edit_original_response(content="Partie introuvable.", embed=None, attachments=[], view=ajouter_menu(discord.ui.View()))
            return
        if partie.solo_prive:
            await ouvrir_main(interaction, plateau, partie)
            return
        try:
            partie = await actualiser(plateau)
        except discord.NotFound:
            await interaction.edit_original_response(content="Le plateau de cette partie a été supprimé.", embed=None, attachments=[], view=ajouter_menu(discord.ui.View()))
            return
        except discord.HTTPException:
            logging.warning("Impossible de rafraîchir le plateau public", exc_info=True)
        await ouvrir_main(interaction, plateau, partie)
