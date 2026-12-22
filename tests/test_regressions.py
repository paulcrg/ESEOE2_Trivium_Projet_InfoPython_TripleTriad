"""Tests de régression des commandes, des IA et des sauvegardes."""

import asyncio
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import mongomock
from pymongo.errors import OperationFailure

import journal
from bot import preparations as base
from bot.commandes import Commandes
from bot.duels import ChoixAdversaire, Invitation
from bot.interface import afficher_preparation
from bot.manche import Manche
from bot.parties import Reprises
from ia.random import BotRandom
from jeu.carte import Carte
from jeu.plateau import Plateau
from main import TriviumBot
from tests.simulations import (
    document_enregistre,
    interaction,
    lancer_commande,
    partie_enregistree,
)


class CommandesDiscord(unittest.IsolatedAsyncioTestCase):
    async def test_aide_liste_toutes_les_commandes(self) -> None:
        commandes = Commandes()
        noms = {commande.name for commande in commandes.get_app_commands()}
        self.assertTrue({"jouer", "help", "aide", "reprendre"} <= noms)
        for aide in ("help", "aide"):
            clic = interaction(11, SimpleNamespace(channel=None))
            await lancer_commande(aide, clic)
            envoi = clic.response.send_message.await_args
            self.assertTrue(envoi.kwargs["ephemeral"])
            for nom in noms:
                self.assertIn("/" + nom, envoi.args[0].split())

    async def test_une_partie_active_ne_masque_pas_une_partie_finie(self) -> None:
        clic = interaction(11, SimpleNamespace(channel=None))
        lignes = [(2, 100, 11, 0, 3), (2, 101, 11, 22, 9)]
        with (
            patch("bot.interface.parties_joueur", return_value=lignes),
            patch("bot.interface.retourner") as ouvrir,
        ):
            await afficher_preparation(clic)
        ouvrir.assert_not_awaited()
        vue = clic.edit_original_response.await_args.kwargs["view"]
        self.assertIsInstance(vue, Reprises)
        self.assertEqual([o.value for o in vue.children[0].options], ["2/100", "2/101"])

    async def test_reprise_apres_la_vingt_cinquieme_partie(self) -> None:
        lignes = [(2, i, 11, 0, 4) for i in range(26)]
        vue = Reprises(lignes)
        menu = vue.children[0]
        assert isinstance(menu, discord.ui.Select)
        self.assertEqual(len(menu.options), 25)
        clic = interaction(11, SimpleNamespace(channel=None))
        suivant = next(b for b in vue.children if getattr(b, "label", "") == "Suivant")
        await suivant.callback(clic)
        derniere = clic.response.edit_message.await_args.kwargs["view"]
        self.assertEqual([o.value for o in derniere.children[0].options], ["2/25"])


class Sauvegardes(unittest.TestCase):
    def setUp(self) -> None:
        self.db: mongomock.Collection = mongomock.MongoClient().trivium.parties
        self.enterContext(patch.object(base, "collection", return_value=self.db))
        base.initialiser_parties()

    def test_journal_absent_dans_une_ancienne_partie(self) -> None:
        self.db.insert_one({"_id": 100, "etat": {}})
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            journal.afficher(self.db, 100)
        self.assertIn("Aucun coup", sortie.getvalue())

    def test_journal_sans_les_options_des_nouvelles_parties(self) -> None:
        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        base.jouer_tour(100, 0, 11, partie.mains[0][0], 4)
        self.db.update_one({"_id": 100}, {"$unset": {"etat.options": ""}})
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            journal.afficher(self.db)
        self.assertIn("Classique", sortie.getvalue())
        self.assertIn("B2", sortie.getvalue())

    def test_ancien_clic_apres_mort_subite(self) -> None:
        # Avec des cartes identiques et sans règle spéciale, aucune prise n'est possible.
        partie = Manche.nouvelle(11, 22, options=["mort"])
        for nom in partie.valeurs:
            partie.valeurs[nom] = [1, 1, 1, 1]
        base.creer_partie(100, 1, 2, partie)
        for case in range(9):
            joueur = partie.joueurs[partie.tour]
            partie = base.jouer_tour(100, case, joueur, partie.mains[partie.tour][0], case)
        self.assertEqual((partie.numero, partie.coups, partie.version), (2, 0, 9))
        nom = partie.mains[0][0]
        with self.assertRaisesRegex(ValueError, "ancien tour"):
            base.jouer_tour(100, 0, 11, nom, 4)
        self.assertEqual(partie_enregistree(100), partie)
        base.jouer_tour(100, 9, 11, nom, 4)
        coups = document_enregistre(100)["journal"]
        self.assertEqual(len(coups), 10)
        self.assertEqual((coups[-1]["manche"], coups[-1]["tour"]), (2, 1))


class ChoixDuBot(unittest.TestCase):
    def test_random_departage_seulement_les_meilleurs_coups(self) -> None:
        plateau = Plateau()
        plateau.poser_carte(Carte("Cible", 4, 4, 4, 4, proprietaire="0"), 1, 1)
        main = [Carte("Faible", 1, 1, 1, 1, proprietaire="1"), Carte("Forte", 9, 9, 9, 9, proprietaire="1")]
        bot = BotRandom(seed=17)
        with patch.object(bot._rng, "choice", wraps=bot._rng.choice) as tirer:
            bot.choisir_coup_coordonnees(plateau, main)
        candidats = tirer.call_args.args[0]
        self.assertCountEqual(candidats, [(1, 0, 1), (1, 1, 0), (1, 1, 2), (1, 2, 1)])

    def test_intermediaire_compte_les_prises_identiques(self) -> None:
        partie = Manche(
            [11, 0],
            [[], ["Paire", "Faible"]],
            {"Paire": [5] * 4, "Faible": [1] * 4, "A": [5] * 4, "B": [5] * 4, "C": [8] * 4},
            [None, "A", None, "B", None, None, None, None, "C"],
            [None, 0, None, 0, None, None, None, None, 1],
            "Intermédiaire",
            options=["identique"],
        )
        avant = partie.sauvegarde()
        self.assertIn(partie.coup_ia(), [("Paire", 0), ("Paire", 4)])
        self.assertEqual(partie.sauvegarde(), avant)


class Validations(unittest.TestCase):
    def test_positions_dans_les_deux_sens(self) -> None:
        for i in range(3):
            for j in range(3):
                nom = Plateau.nom_position(i, j)
                self.assertEqual(Plateau.convertir_position(nom), (i, j))
        for ligne, colonne in [(-1, 0), (3, 0), (0, -1), (0, 3)]:
            with self.subTest(ligne=ligne, colonne=colonne), self.assertRaises(ValueError):
                Plateau.nom_position(ligne, colonne)

    def test_aucun_niveau_ne_rejoue_apres_la_fin(self) -> None:
        partie = Manche.nouvelle(11, 0)
        for _ in range(9):
            partie.jouer(partie.joueurs[partie.tour], *partie.choix()[0])
        for niveau in ["Facile", "Intermédiaire", "Minimax", "Expert", "Groq"]:
            partie.niveau_ia = niveau
            with self.subTest(niveau=niveau), self.assertRaises(ValueError):
                partie.coup_ia()

    def test_mort_subite_impossible_en_debut_de_partie(self) -> None:
        partie = Manche.nouvelle(11, 22, options=["mort"])
        avant = partie.sauvegarde()
        with self.assertRaises(ValueError):
            partie.departager()
        self.assertEqual(partie.sauvegarde(), avant)


class Invitations(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.auteur = MagicMock(id=11, mention="<@11>", display_name="Paul", bot=False)
        self.adversaire = MagicMock(id=22, mention="<@22>", display_name="Nils", bot=False)
        self.salon = SimpleNamespace(send=AsyncMock())
        self.message = SimpleNamespace(channel=self.salon, edit=AsyncMock())
        self.invitation = Invitation(self.auteur, self.adversaire, ("open", "plus"))
        self.ouvrir = self.enterContext(patch("bot.duels.ouvrir_partie"))

    async def test_un_refus_ferme_le_defi(self) -> None:
        clic = interaction(22, self.message)
        await self.invitation.refuser.callback(clic)
        await self.invitation.accepter.callback(interaction(22, self.message))
        self.ouvrir.assert_not_awaited()
        self.assertIn("refusé", clic.edit_original_response.await_args.kwargs["content"])
        self.assertTrue(self.invitation.is_finished())

    async def test_invitation_expiree(self) -> None:
        envoi = MagicMock(edit=AsyncMock())
        self.invitation.message = envoi
        await self.invitation.on_timeout()
        await self.invitation.accepter.callback(interaction(22, self.message))
        self.ouvrir.assert_not_awaited()
        envoi.edit.assert_awaited_once()
        self.assertIsNone(envoi.edit.await_args.kwargs["view"])

    async def test_deux_acceptations_un_seul_plateau(self) -> None:
        premier = interaction(22, self.message)
        second = interaction(22, self.message)
        self.assertTrue(await self.invitation.interaction_check(premier))
        await asyncio.gather(
            self.invitation.accepter.callback(premier), self.invitation.accepter.callback(second)
        )
        self.ouvrir.assert_awaited_once_with(
            self.message, 11, 22, pseudos=["Paul", "Nils"], options=("open", "plus")
        )

    async def test_possibilite_de_reessayer_apres_echec_mongo(self) -> None:
        self.ouvrir.side_effect = [OperationFailure("base indisponible"), None]
        with self.assertLogs(level="ERROR"):
            await self.invitation.accepter.callback(interaction(22, self.message))
        self.assertFalse(self.invitation.fermee)
        await self.invitation.accepter.callback(interaction(22, self.message))
        self.assertTrue(self.invitation.fermee)
        self.assertEqual(self.ouvrir.await_count, 2)

    async def test_impossible_de_se_defier_ou_de_defier_un_bot(self) -> None:
        for cible in (self.auteur, MagicMock(id=33, bot=True)):
            choix = ChoixAdversaire()
            clic = interaction(11, self.message)
            menu: discord.ui.UserSelect = choix.selectionner
            menu._values = [cible]
            await menu.callback(clic)
            clic.response.edit_message.assert_awaited_once()
            self.salon.send.assert_not_awaited()

    async def test_invitation_publique_conserve_les_regles(self) -> None:
        choix = ChoixAdversaire(("open", "plus"))
        clic = interaction(11, self.message)
        clic.user = self.auteur
        menu: discord.ui.UserSelect = choix.selectionner
        menu._values = [self.adversaire]
        await menu.callback(clic)
        self.salon.send.assert_awaited_once()
        envoi = self.salon.send.await_args
        self.assertIn("Open · Plus", envoi.args[0])
        self.assertEqual(envoi.kwargs["view"].options, ("open", "plus"))
        self.assertEqual(envoi.kwargs["allowed_mentions"].users, [self.adversaire])


class DemarrageDiscord(unittest.IsolatedAsyncioTestCase):
    async def test_commandes_sur_le_serveur_choisi(self) -> None:
        bot = TriviumBot(123)
        self.addAsyncCleanup(bot.close)
        with (
            patch("main.initialiser_parties") as initialiser,
            patch("main.precharger_visuels") as charger,
            patch.object(bot.tree, "sync", return_value=[]) as synchroniser,
            redirect_stdout(io.StringIO()),
        ):
            await bot.setup_hook()
        initialiser.assert_called_once()
        charger.assert_called_once()
        synchroniser.assert_awaited_once_with(guild=bot.serveur)
        noms = {cmd.name for cmd in bot.tree.get_commands(guild=discord.Object(id=123))}
        self.assertEqual(
            noms, {"aide", "help", "menu", "jouer", "ping", "plateau", "regles", "reprendre", "cartes"}
        )
        self.assertEqual(len(bot.persistent_views), 3)
