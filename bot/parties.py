"""Affichage du plateau et gestion des clics pendant une partie."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from io import BytesIO
from time import perf_counter
from weakref import WeakValueDictionary

import discord
from PIL import Image

from bot import preparations as base
from bot.catalogue import valeurs_chiffrees
from bot.manche import CASES, NOM_BOT, Manche
from bot.navigation import (
    Bouton,
    Liste,
    Salon,
    VueJeu,
    ajouter_menu,
    attendre,
    prive,
    salon_de_jeu,
)
from bot.visuels import CASSIS, dessiner_plateau, image_plateau, titre_partie
from jeu.regles import resume

DUREE_POSE = 1.8
DELAI_RETOUR = 0.20
SEUIL_LENT = 0.8
Message = discord.Message | discord.PartialMessage
CleMain = tuple[int, int]
TourPrepare = tuple[Manche, Image.Image | None, dict, float, float]
_verrous: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()

# La clé associe le numéro de la partie à celui du joueur.
_mains_ouvertes: dict[CleMain, tuple[discord.Interaction, asyncio.TimerHandle]] = {}


def oublier_main(cle: CleMain) -> None:
    """Annule le minuteur et retire la main des réponses à mettre à jour."""
    entree = _mains_ouvertes.pop(cle, None)
    if entree:
        entree[1].cancel()


def retenir_main(message: Message, joueur: int, interaction: discord.Interaction) -> None:
    """Garde la dernière main ouverte pour pouvoir la mettre à jour."""
    cle = (message.id, joueur)
    oublier_main(cle)
    delai = max(0, (interaction.expires_at - discord.utils.utcnow()).total_seconds())
    minuteur = asyncio.get_running_loop().call_later(delai, oublier_main, cle)
    _mains_ouvertes[cle] = (interaction, minuteur)


def verrou(message: int) -> asyncio.Lock:
    """Renvoie le verrou qui empêche deux clics de modifier la même partie en même temps."""
    return _verrous.setdefault(message, asyncio.Lock())


def lien(serveur: int, salon: int, message: int) -> str:
    """Construit le lien Discord vers le plateau."""
    return f"https://discord.com/channels/{serveur}/{salon}/{message}"


def bouton_lien(url: str) -> discord.ui.View:
    """Ajoute un bouton pour revenir au plateau du duel."""
    vue = discord.ui.View()
    vue.add_item(discord.ui.Button(label="Revenir au plateau", url=url))
    return ajouter_menu(vue)


def noms_plateau(partie: Manche, serveur: discord.Guild | None = None) -> list[str]:
    """Retrouve les deux pseudos à afficher sur l’image."""
    if partie.pseudos:
        return [pseudo if joueur else NOM_BOT for joueur, pseudo in zip(partie.joueurs, partie.pseudos)]
    noms = []
    for identifiant in partie.joueurs:
        membre = serveur.get_member(identifiant) if serveur and hasattr(serveur, "get_member") else None
        noms.append(
            membre.display_name if membre else (f"Joueur · {identifiant}" if identifiant else NOM_BOT)
        )
    return noms


def presentation(partie: Manche, serveur: discord.Guild | None = None, image: BytesIO | None = None) -> dict:
    """Prépare le message public sans montrer les mains."""
    pseudos = noms_plateau(partie, serveur)
    joueurs = [partie.nom_joueur(i) for i in range(2)]
    scores = [partie.score(i) for i in range(2)]
    vue: discord.ui.View
    entete = f"● {joueurs[0]} (pétrole)  ·  ◆ {joueurs[1]} (miel)"

    if partie.coups == 9:
        titre = "Égalité" if scores[0] == scores[1] else f"Victoire de {joueurs[scores.index(max(scores))]}"
        statut = f"**{titre} · {scores[0]}–{scores[1]}**"
        vue = Fin(demande=bool(partie.demandeur_revanche))
    else:
        statut = f"**Tour {partie.coups + 1}/9** · À {partie.nom_joueur(partie.tour)} de jouer."
        vue = Plateau()
    embed = discord.Embed(
        title=titre_partie(partie, pseudos), colour=CASSIS, description=f"{entete}\n{statut}"
    )
    embed.set_footer(text=bilan(partie))
    if partie.demandeur_revanche:
        embed.add_field(name="Revanche", value=f"<@{partie.demandeur_revanche}> propose de rejouer.")
    embed.set_image(url="attachment://plateau.jpg")
    resume = ", ".join(
        f"{CASES[i]} {nom} · {pseudos[partie.camp_de(i)]}" for i, nom in enumerate(partie.plateau) if nom
    )
    if image is None:
        image = image_plateau(partie, pseudos)
    fichier = discord.File(
        image,
        filename="plateau.jpg",
        description=f"{scores[0]} – {scores[1]}. "
        + (resume or "Grille vide de trois lignes et trois colonnes."),
    )
    return dict(
        content=None,
        embed=embed,
        attachments=[fichier],
        view=vue,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def retrouver_pseudos(message: Message, partie: Manche) -> Manche:
    """Complète les pseudos manquants dans les anciennes sauvegardes."""
    if partie.pseudos or message.guild is None or not hasattr(message.guild, "fetch_member"):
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

    def enregistrer(etat: Manche) -> None:
        etat.pseudos = noms

    return await asyncio.to_thread(base.modifier_partie, message.id, enregistrer)


async def rendu_public(message: Message, partie: Manche, plateau: Image.Image | None = None) -> dict:
    """Dessine la grille commune aux deux joueurs."""
    image = await asyncio.to_thread(image_plateau, partie, noms_plateau(partie, message.guild), None, plateau)
    return presentation(partie, message.guild, image)


async def actualiser(message: Message) -> Manche:
    """Recharge la partie et met à jour son message public."""
    partie = await asyncio.to_thread(base.lire_partie, message.id)
    if partie is None:
        raise ValueError("Partie introuvable.")
    partie = await retrouver_pseudos(message, partie)
    rendu = await rendu_public(message, partie)
    suite = await asyncio.to_thread(base.suite_revanche, message.id) if partie.coups == 9 else None
    if suite and message.guild is not None:
        vue = rendu["view"]
        vue.remove_item(vue.revanche)
        vue.add_item(
            discord.ui.Button(
                label="Voir la revanche", url=lien(message.guild.id, message.channel.id, suite[0])
            )
        )
        rendu["embed"].clear_fields()
    await message.edit(**rendu)
    return partie


async def ouvrir_partie(
    message: Message,
    premier: int,
    second: int,
    niveau: str = "",
    origine: int | None = None,
    pseudos: list[str] | None = None,
    options: Sequence[str] = (),
) -> None:
    """Remplace l’invitation acceptée par le plateau."""
    partie = Manche.nouvelle(premier, second, niveau, options)
    partie.pseudos = pseudos
    if message.guild is None:
        raise ValueError("Le duel doit avoir lieu sur un serveur.")
    await asyncio.to_thread(
        base.creer_partie, message.id, message.guild.id, message.channel.id, partie, origine
    )
    rendu = await rendu_public(message, partie)
    await message.edit(**rendu)


async def creer_solo(
    interaction: discord.Interaction, niveau: str, origine: int | None = None, options: Sequence[str] = ()
) -> discord.PartialMessage:
    """Crée une partie privée contre le bot."""
    # /reprendre peut ouvrir un nouveau message. L’identifiant de départ reste le même.
    if interaction.guild_id is None or interaction.channel_id is None:
        raise ValueError("La partie doit avoir lieu sur un serveur.")
    message = salon_de_jeu(interaction).get_partial_message(interaction.id)
    partie = Manche.nouvelle(interaction.user.id, 0, niveau, options)
    partie.solo_prive = True
    partie.pseudos = [interaction.user.display_name, NOM_BOT]
    await asyncio.to_thread(
        base.creer_partie, message.id, interaction.guild_id, interaction.channel_id, partie, origine
    )
    return message


async def nouveau_plateau(
    salon: Salon,
    premier: int,
    second: int,
    niveau: str = "",
    origine: int | None = None,
    pseudos: list[str] | None = None,
    options: Sequence[str] = (),
) -> discord.Message:
    """Publie le plateau de la revanche et sauvegarde la nouvelle partie."""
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
    """Rappelle les règles, le numéro de manche et le calcul du score."""
    mention = "Score final · dernière carte incluse" if partie.coups == 9 else "Score · grille + main"
    if partie.source_ia == "Intermédiaire":
        mention += " · Groq indisponible, coup joué par l’IA locale"
    return f"{resume(partie.options)} · Manche {partie.numero} · {mention}"


async def presentation_main(
    message: Message, partie: Manche, camp: int, plateau: Image.Image | None = None
) -> dict:
    """Prépare la main du joueur et celle de son adversaire si Open est activé."""
    main = partie.mains[camp]
    pseudos = noms_plateau(partie, message.guild)
    image = await asyncio.to_thread(image_plateau, partie, pseudos, camp, plateau)
    cases = [
        f"{CASES[i]} : {nom} ({pseudos[partie.camp_de(i)]})" for i, nom in enumerate(partie.plateau) if nom
    ]
    cartes = [f"{i + 1}. {nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for i, nom in enumerate(main)]
    description = (
        f"{pseudos[0]} {partie.score(0)} – {partie.score(1)} {pseudos[1]}. "
        "Plateau : " + (", ".join(cases) or "vide") + ". Ta main : " + ", ".join(cartes)
    )
    if "open" in partie.options:
        # Le texte des deux mains est aussi accessible aux lecteurs d’écran.
        autres = [f"{nom} : {valeurs_chiffrees(partie.valeurs[nom])}" for nom in partie.mains[1 - camp]]
        description += ". Main adverse : " + (", ".join(autres) or "vide")
    fichier = discord.File(image, filename="main.jpg", description=description[:1024])
    embed = discord.Embed(title=titre_partie(partie, pseudos), colour=CASSIS)
    embed.set_image(url="attachment://main.jpg")
    embed.set_footer(text=bilan(partie))
    vue: discord.ui.View
    if partie.coups == 9:
        premier, second = partie.score(0), partie.score(1)
        if premier == second:
            resultat = "Égalité"
        elif partie.score(camp) > partie.score(1 - camp):
            resultat = "Tu as gagné !"
        else:
            resultat = "Ton adversaire a gagné."
        texte = f"{resultat} · {pseudos[0]} {premier} – {second} {pseudos[1]}"
        if partie.solo_prive:
            vue = FinSolo(message)
        elif message.guild is not None:
            vue = bouton_lien(lien(message.guild.id, message.channel.id, message.id))
        else:
            vue = ajouter_menu(discord.ui.View())
    elif partie.tour != camp:
        texte = "Au tour de ton adversaire. Ta main se mettra à jour ici."
        vue = Attente(message, partie.joueurs[camp], partie.version)
    else:
        texte = f"Tour {partie.coups + 1}/9 · Choisis un plat, puis sa case."
        vue = MainPrivee(message, partie, camp)
    if partie.numero > 1 and not partie.coups:
        texte = f"Mort subite · Manche {partie.numero}\n{texte}"
    return dict(
        content=texte,
        embed=embed,
        attachments=[fichier],
        view=vue,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def afficher_main(
    interaction: discord.Interaction, message: Message, partie: Manche, joueur: int
) -> None:
    """Dessine puis affiche la main du joueur."""
    camp = partie.joueurs.index(joueur)
    rendu = await presentation_main(message, partie, camp)
    await envoyer_main(interaction, message, partie, joueur, rendu)


async def envoyer_main(
    interaction: discord.Interaction,
    message: Message,
    partie: Manche,
    joueur: int,
    rendu: dict,
    direct: bool = False,
) -> None:
    """Met à jour le message privé sans rejouer le coup en cas d’erreur."""
    try:
        if direct:
            await interaction.response.edit_message(**rendu)
        else:
            await interaction.edit_original_response(**rendu)
    except (discord.NotFound, TimeoutError):
        # Si le clic a expiré, le bot peut encore modifier le même message
        # avec l’interaction précédente, sans rejouer le coup.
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


async def ouvrir_main(interaction: discord.Interaction, message: Message, partie: Manche) -> None:
    """Affiche la main et ferme l’ancienne si elle est encore ouverte."""
    joueur = interaction.user.id
    precedente = _mains_ouvertes.get((message.id, joueur))
    await afficher_main(interaction, message, partie, joueur)
    # Deux clics sur le même plateau public ouvrent deux réponses privées distinctes.
    if not precedente:
        return
    ancien = precedente[0].message
    actuel = interaction.message
    meme_main = ancien and actuel and ancien.id == actuel.id and prive(interaction) and prive(precedente[0])
    if not meme_main:
        try:
            await precedente[0].delete_original_response()
        except discord.HTTPException:
            pass  # La main peut déjà être fermée.


async def changer_selection(
    interaction: discord.Interaction, message: Message, joueur: int, coups: int, selection: str | None = None
) -> None:
    """Affiche les cases libres ou revient au choix de la carte."""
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
        if partie.version != coups or partie.coups == 9:
            if not differe:
                await interaction.response.defer()
            await afficher_main(interaction, message, partie, joueur)
            return
        camp = partie.joueurs.index(joueur)
        vue: discord.ui.View
        if partie.tour != camp:
            texte = "Au tour de ton adversaire. Ta main se mettra à jour ici."
            vue = Attente(message, joueur, coups)
        elif selection is None:
            texte = "Choisis le plat à poser."
            vue = MainPrivee(message, partie, camp)
        else:
            texte = (
                f"**{selection}** · {valeurs_chiffrees(partie.valeurs[selection])}\nChoisis une case libre."
            )
            vue = CasesPrivees(message, partie, joueur, selection)
        # Seuls le texte et les boutons changent. Discord conserve l’image.
        await editer(content=texte, view=vue)
        retenir_main(message, joueur, interaction)


class Attente(VueJeu):
    """
    Menu affiché pendant le tour de l’autre joueur

    Attributs : message -> Message
                joueur -> int
                coups -> int
    """

    def __init__(self, message: Message, joueur: int, coups: int) -> None:
        super().__init__(timeout=900)
        self.message = message
        self.joueur = joueur
        self.coups = coups

    @discord.ui.button(label="Actualiser")
    async def actualiser(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        """Vérifie si l’adversaire a joué depuis le dernier affichage."""
        await changer_selection(interaction, self.message, self.joueur, self.coups)


async def mettre_a_jour_ecrans(
    message: Message,
    partie: Manche,
    interaction: discord.Interaction,
    plateau: Image.Image | None,
    main: dict,
    direct: bool,
) -> None:
    """Envoie le même tour au plateau et aux mains encore ouvertes."""

    async def public() -> None:
        rendu = await rendu_public(message, partie, plateau)
        await message.edit(**rendu)

    async def prive(joueur: int, reponse: discord.Interaction) -> None:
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
            # Le coup est déjà enregistré. Le prochain clic recharge la partie.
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
    # Une erreur sur une main ne bloque pas la mise à jour des autres messages.
    resultats = await asyncio.gather(*mises_a_jour, return_exceptions=True)
    for erreur in resultats:
        if isinstance(erreur, discord.HTTPException):
            logging.warning("Plateau public indisponible pour la partie %s : %s", message.id, erreur)
        elif isinstance(erreur, BaseException):
            raise erreur


class CasesPrivees(VueJeu):
    """
    Objet permettant de choisir la case où poser le plat sélectionné

    Attributs : message -> Message
                joueur -> int
                nom -> str
                tour -> int
                etapes -> list[Manche]
                attendre_groq -> bool
                en_cours -> bool
    """

    def __init__(self, message: Message, partie: Manche, joueur: int, nom: str) -> None:
        super().__init__(timeout=900)
        self.message = message
        self.joueur = joueur
        self.nom = nom
        self.tour = partie.version
        self.etapes: list[Manche] = []
        self.attendre_groq = partie.niveau_ia == "Groq" and partie.solo_prive and partie.coups < 8
        self.en_cours = False
        for i, position in enumerate(CASES):
            bouton = Bouton(label=position, row=i // 3, disabled=partie.plateau[i] is not None)

            async def placer(interaction: discord.Interaction, case: int = i) -> None:
                await self.poser(interaction, case)

            bouton.action = placer
            self.add_item(bouton)

    @discord.ui.button(label="Changer de carte", row=3)
    async def retour(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await changer_selection(interaction, self.message, self.joueur, self.tour)
        self.stop()

    async def preparer(self, case: int, avant_ia: Callable[[Manche], None] | None = None) -> TourPrepare:
        """Joue le tour et prépare la première image à envoyer."""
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
        etat = self.etapes[-1] if self.etapes else partie
        main = await presentation_main(self.message, etat, camp, None if self.etapes else plateau)
        return partie, plateau, main, jeu, perf_counter() - debut - jeu

    async def poser(self, interaction: discord.Interaction, case: int) -> None:
        """Vérifie à qui appartient la main et évite les doubles clics."""
        if interaction.user.id != self.joueur:
            await interaction.response.send_message(
                "Cette main appartient à un autre joueur.", ephemeral=True
            )
            return
        if self.en_cours:
            await interaction.response.defer()
            return

        self.en_cours = True
        try:
            await self.traiter_clic(interaction, case)
        finally:
            self.en_cours = False

    async def apercu_groq(
        self,
        interaction: discord.Interaction,
        calcul: asyncio.Task[TourPrepare],
        pose: asyncio.Future[Manche],
    ) -> float:
        """Montre le coup du joueur pendant que Groq prépare sa réponse."""
        # Si le clic vient d’un ancien tour, le calcul finit sans produire d’aperçu.
        attente: list[asyncio.Future] = [calcul, pose]
        await asyncio.wait(attente, return_when=asyncio.FIRST_COMPLETED)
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

    async def confirmer_clic(self, interaction: discord.Interaction, case: int) -> None:
        """Confirme le clic quand le calcul du tour prend plus de 0,2 seconde."""
        try:
            await interaction.response.edit_message(
                content=f"**{self.nom}** en **{CASES[case]}** · Calcul du tour…",
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except (discord.HTTPException, TimeoutError):
            logging.warning("Confirmation du clic impossible", exc_info=True)

    async def montrer_pose(self, interaction: discord.Interaction, apercu: dict, direct: bool) -> bool:
        """Montre la pose avant la réponse du bot ou la manche suivante."""
        intermediaire = self.etapes.pop()
        apercu["view"] = None
        annonce = "5–5 · Mort subite…" if intermediaire.coups == 9 else "Trivium prépare sa réponse…"
        apercu["content"] = f"**{annonce}**"
        try:
            if direct:
                await interaction.response.edit_message(**apercu)
            else:
                await interaction.edit_original_response(**apercu)
        except (discord.HTTPException, TimeoutError):
            logging.warning("Affichage intermédiaire indisponible", exc_info=True)
            return False
        return True

    async def traiter_clic(self, interaction: discord.Interaction, case: int) -> None:
        """Enregistre le tour puis affiche les étapes dans le bon ordre."""
        debut = perf_counter()
        tour = verrou(self.message.id)
        direct = not tour.locked() and not self.attendre_groq
        if not direct:
            await interaction.response.defer()

        async with tour:
            attente = perf_counter() - debut
            fin_apercu = 0.0
            if self.attendre_groq:
                boucle = asyncio.get_running_loop()
                pose: asyncio.Future[Manche] = boucle.create_future()

                def signaler(etat: Manche) -> None:
                    boucle.call_soon_threadsafe(pose.set_result, etat)

                calcul = asyncio.create_task(self.preparer(case, signaler))
                fin_apercu = await self.apercu_groq(interaction, calcul, pose)
            else:
                calcul = asyncio.create_task(self.preparer(case))
            confirmation = 0.0
            if direct:
                finis, _ = await asyncio.wait([calcul], timeout=DELAI_RETOUR)
                if not finis:
                    direct = False
                    debut_confirmation = perf_counter()
                    await self.confirmer_clic(interaction, case)
                    confirmation = perf_counter() - debut_confirmation

            try:
                partie, plateau, main, jeu, rendu = await calcul
            except ValueError:
                if direct:
                    await interaction.response.defer()
                sauvegarde = await asyncio.to_thread(base.lire_partie, self.message.id)
                if sauvegarde is None:
                    await interaction.edit_original_response(
                        content="Partie introuvable.", embed=None, attachments=[], view=None
                    )
                else:
                    await afficher_main(interaction, self.message, sauvegarde, self.joueur)
                return

            pause = max(0, fin_apercu - perf_counter())
            if pause:
                await asyncio.sleep(pause)
            if self.etapes:
                apercu_envoye = await self.montrer_pose(interaction, main, direct)
                if apercu_envoye:
                    direct = False
                    pause = DUREE_POSE
                # Le bot prépare l’image finale pendant l’affichage de la pose.
                camp = partie.joueurs.index(self.joueur)
                final = presentation_main(self.message, partie, camp, plateau)
                if apercu_envoye:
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
                    partie.niveau_ia or "Duel",
                    attente * 1000,
                    jeu * 1000,
                    rendu * 1000,
                    confirmation * 1000,
                    (fin - debut_envoi) * 1000,
                    (fin - debut - pause) * 1000,
                )


class MainPrivee(VueJeu):
    """
    Menu qui affiche un bouton par carte de la main du joueur
    """

    def __init__(self, message: Message, partie: Manche, camp: int) -> None:
        super().__init__(timeout=900)
        for numero, nom in enumerate(partie.mains[camp], start=1):
            bouton = Bouton(label=f"{numero} · {nom}", row=0)

            async def choisir(interaction: discord.Interaction, plat: str = nom) -> None:
                await changer_selection(interaction, message, partie.joueurs[camp], partie.version, plat)
                self.stop()

            bouton.action = choisir
            self.add_item(bouton)


class Plateau(VueJeu):
    """
    Menu public qui permet à chaque joueur d’ouvrir sa main en privé
    """

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Ma main", style=discord.ButtonStyle.primary, custom_id="trivium:main")
    async def main(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        if interaction.message is None:
            return
        async with verrou(interaction.message.id):
            partie = await asyncio.to_thread(base.lire_partie, interaction.message.id)
            if not partie or interaction.user.id not in partie.joueurs:
                await interaction.edit_original_response(content="Cette main est réservée aux joueurs.")
                return
            await ouvrir_main(interaction, interaction.message, partie)


class FinSolo(VueJeu):
    """
    Menu de fin de partie contre le bot

    Attributs : message -> Message
    """

    def __init__(self, message: Message) -> None:
        super().__init__(timeout=900)
        self.message = message

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary)
    async def revanche(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await interaction.response.defer()
        async with verrou(self.message.id):
            partie = await asyncio.to_thread(base.lire_partie, self.message.id)
            if not partie or interaction.user.id != partie.joueurs[0] or partie.coups != 9:
                return
            suite = await asyncio.to_thread(base.suite_revanche, self.message.id)
            if suite:
                message = salon_de_jeu(interaction).get_partial_message(suite[0])
            else:
                message = await creer_solo(interaction, partie.niveau_ia, self.message.id, partie.options)
            async with verrou(message.id):
                revanche = await asyncio.to_thread(base.lire_partie, message.id)
                if revanche is not None:
                    await afficher_main(interaction, message, revanche, interaction.user.id)

    @discord.ui.button(label="Menu")
    async def menu(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        from bot.interface import MenuAccueil, creer_embed_accueil

        await interaction.response.edit_message(
            content=None, embed=creer_embed_accueil(), attachments=[], view=MenuAccueil()
        )


class Fin(VueJeu):
    """
    Menu de fin de duel permettant de proposer ou d’accepter une revanche
    """

    def __init__(self, demande: bool = False) -> None:
        super().__init__(timeout=None)
        self.revanche.label = "Accepter la revanche" if demande else "Revanche"

    @discord.ui.button(label="Revanche", style=discord.ButtonStyle.primary, custom_id="trivium:revanche")
    async def revanche(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        await interaction.response.defer()
        avant = interaction.message
        if avant is None:
            return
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
                await nouveau_plateau(
                    salon_de_jeu(interaction),
                    premier,
                    second,
                    partie.niveau_ia,
                    avant.id,
                    noms,
                    partie.options,
                )
                await actualiser(avant)
            else:

                def demander(manche: Manche) -> None:
                    manche.demandeur_revanche = joueur

                await asyncio.to_thread(base.modifier_partie, avant.id, demander)
                await actualiser(avant)

    @discord.ui.button(label="Menu", custom_id="trivium:fin-menu")
    async def menu(self, interaction: discord.Interaction, bouton: discord.ui.Button) -> None:
        from bot.interface import MenuAccueil, creer_embed_accueil

        await interaction.response.send_message(
            embed=creer_embed_accueil(), view=MenuAccueil(), ephemeral=True
        )


class Reprises(VueJeu):
    """
    Menu qui affiche les sauvegardes du joueur par groupes de 25
    """

    def __init__(self, lignes: list[base.LignePartie], page: int = 0) -> None:
        super().__init__(timeout=300)
        options = []
        for salon, message, premier, second, coups in lignes[page * 25 : (page + 1) * 25]:
            statut = "terminée" if coups == 9 else f"tour {coups + 1}/9"
            options.append(
                discord.SelectOption(
                    label=f"{'Duel' if second else 'IA'} · {statut} · {message}", value=f"{salon}/{message}"
                )
            )
        choix = Liste(placeholder="Choisis une partie", options=options)

        async def choisir(interaction: discord.Interaction) -> None:
            salon, message = map(int, choix.values[0].split("/"))
            await retourner(interaction, salon, message)

        choix.action = choisir
        self.add_item(choix)
        ajouter_menu(self)
        for suivant, label in ((page - 1, "Précédent"), (page + 1, "Suivant")):
            if 0 <= suivant < (len(lignes) + 24) // 25:
                bouton = Bouton(label=label)

                async def tourner(interaction: discord.Interaction, p: int = suivant) -> None:
                    await interaction.response.edit_message(view=Reprises(lignes, p))

                bouton.action = tourner
                self.add_item(bouton)


async def retourner(
    interaction: discord.Interaction, salon: int, message: int, *, acquitte: bool = False
) -> None:
    """Retrouve une partie sauvegardée et rouvre la main du joueur."""
    if not acquitte:
        await attendre(interaction)
    canal = interaction.client.get_partial_messageable(salon, guild_id=interaction.guild_id)
    plateau = canal.get_partial_message(message)
    async with verrou(message):
        partie = await asyncio.to_thread(base.lire_partie, message)
        if partie is None or interaction.user.id not in partie.joueurs:
            await interaction.edit_original_response(
                content="Partie introuvable.",
                embed=None,
                attachments=[],
                view=ajouter_menu(discord.ui.View()),
            )
            return
        if partie.solo_prive:
            await ouvrir_main(interaction, plateau, partie)
            return
        try:
            partie = await actualiser(plateau)
        except discord.NotFound:
            await interaction.edit_original_response(
                content="Le plateau de cette partie a été supprimé.",
                embed=None,
                attachments=[],
                view=ajouter_menu(discord.ui.View()),
            )
            return
        except discord.HTTPException:
            logging.warning("Impossible de rafraîchir le plateau public", exc_info=True)
        await ouvrir_main(interaction, plateau, partie)
