"""Simulation des clics des joueurs sans connexion à Discord."""

import asyncio
import unittest
from io import BytesIO
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import mongomock
from PIL import Image

from bot import preparations as base
from bot.catalogue import PAR_NOM, fiche
from bot.commandes import Commandes
from bot.duels import Invitation
from bot.entrainement import essayer, position_defi
from bot.interface import MenuAccueil, afficher_preparation
from bot.manche import Manche
from bot.parties import (
    Attente,
    CasesPrivees,
    Fin,
    MainPrivee,
    Plateau,
    TourPrepare,
    presentation,
)
from tests.simulations import derniere_main, interaction, partie_enregistree


class Parcours(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.enterContext(patch("bot.parties.DUREE_POSE", 0))
        from bot.parties import _mains_ouvertes

        sessions = patch.dict(_mains_ouvertes, clear=True)
        sessions.start()
        self.addCleanup(sessions.stop)
        self.enterContext(
            patch.object(base, "collection", return_value=mongomock.MongoClient().trivium.parties)
        )
        base.initialiser_parties()
        self.message: Any = SimpleNamespace(
            id=100,
            guild=SimpleNamespace(id=1),
            channel=SimpleNamespace(id=2, guild=SimpleNamespace(id=1), send=AsyncMock()),
            edit=AsyncMock(),
        )

    async def test_duel_main_privee_et_double_clic(self) -> None:
        demande = Invitation(MagicMock(id=11, display_name="Éloïse"), MagicMock(id=22, display_name="Paul"))
        self.assertFalse(await demande.interaction_check(interaction(99, self.message)))
        await demande.repondre(interaction(22, self.message), True)
        partie = partie_enregistree(100)
        self.assertEqual(partie.joueurs, [11, 22])
        self.assertEqual(partie.pseudos, ["Éloïse", "Paul"])
        public = self.message.edit.await_args.kwargs
        self.assertTrue(all(nom not in public["embed"].description for nom in partie.mains[0]))
        for joueur, peut_jouer in ((11, True), (22, False), (99, False)):
            it = interaction(joueur, self.message)
            await Plateau().main.callback(it)
            if joueur == 99:
                it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
                reponse = it.edit_original_response.await_args
                self.assertNotIn(partie.mains[0][0], reponse.kwargs["content"])
                self.assertNotIn("attachments", reponse.kwargs)
            else:
                it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
                reponse = it.edit_original_response.await_args
                self.assertIsInstance(reponse.kwargs["view"], MainPrivee if peut_jouer else Attente)
                # « Croque-monsieur » et « Croque-monsieur gratiné » sont deux cartes différentes.
                adversaire = 1 - partie.joueurs.index(joueur)
                for nom in partie.mains[adversaire]:
                    self.assertNotIn(f"{nom} : ", reponse.kwargs["attachments"][0].description)
        cases = CasesPrivees(self.message, partie, 11, partie.mains[0][0])
        await asyncio.gather(*(cases.poser(interaction(11, self.message), 4) for _ in range(2)))
        self.assertEqual(partie_enregistree(100).coups, 1)
        with self.assertRaises(ValueError):
            partie.jouer(22, partie.mains[1][0], 4)
        relance = interaction(11, self.message)
        relance.client.get_partial_messageable.return_value.get_partial_message.return_value = self.message
        await afficher_preparation(relance)
        relance.followup.send.assert_not_awaited()
        self.assertIsInstance(relance.edit_original_response.await_args.kwargs["view"], Attente)

    async def test_boutons_main_selection_retour_et_ancien_tour(self) -> None:
        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        main = MainPrivee(self.message, partie, 0)
        self.assertEqual(len(main.children), 5)
        for i, bouton in enumerate(main.children):
            assert isinstance(bouton, discord.ui.Button)
            self.assertEqual(bouton.label, f"{i + 1} · {partie.mains[0][i]}")
            self.assertEqual(bouton.row, 0)

        choix = interaction(11, self.message)
        await main.children[2].callback(choix)
        reponse = choix.response.edit_message.await_args.kwargs
        self.assertEqual(reponse["view"].nom, partie.mains[0][2])
        self.assertNotIn("attachments", reponse)
        self.assertNotIn("embed", reponse)

        retour = interaction(11, self.message)
        await reponse["view"].retour.callback(retour)
        self.assertIsInstance(retour.response.edit_message.await_args.kwargs["view"], MainPrivee)
        self.assertEqual(partie_enregistree(100).coups, 0)
        base.modifier_partie(100, lambda p: p.jouer_tour(11, p.mains[0][0], 4))
        perime = interaction(11, self.message)
        await main.children[2].callback(perime)
        self.assertIsInstance(perime.edit_original_response.await_args.kwargs["view"], Attente)
        self.assertEqual(partie_enregistree(100).coups, 1)

    async def test_tour_suivant_dans_les_deux_mains_deja_ouvertes(self) -> None:
        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        ecrans = {}
        for joueur in partie.joueurs:
            ecrans[joueur] = interaction(joueur, self.message)
            await Plateau().main.callback(ecrans[joueur])
        for tour in range(9):
            joueur = partie.joueurs[tour % 2]
            adversaire = partie.joueurs[1 - tour % 2]
            vue = ecrans[joueur].edit_original_response.await_args.kwargs["view"]
            self.assertIsInstance(vue, MainPrivee)
            choix = interaction(joueur, self.message)
            await vue.children[0].callback(choix)
            options = choix.response.edit_message.await_args.kwargs
            self.assertNotIn("attachments", options)
            cases = options["view"]
            clic = interaction(joueur, self.message)
            await cases.poser(clic, tour)
            ecrans[joueur] = clic
            clic.followup.send.assert_not_awaited()
            clic.response.send_message.assert_not_awaited()
            autre = ecrans[adversaire].edit_original_response.await_args.kwargs
            if tour < 8:
                self.assertIsInstance(autre["view"], MainPrivee)
            else:
                self.assertIn("–", autre["content"])
            self.assertEqual(partie_enregistree(100).coups, tour + 1)
        self.message.channel.send.assert_not_awaited()
        self.assertEqual(self.message.edit.await_count, 9)

    async def test_toute_la_partie_ia_depuis_la_meme_main(self) -> None:
        partie = Manche.nouvelle(11, 0, "Stratégique")
        base.creer_partie(100, 1, 2, partie)
        ecran = interaction(11, self.message)
        await Plateau().main.callback(ecran)
        for _ in range(5):
            main = derniere_main(ecran)["view"]
            choix = interaction(11, self.message)
            await main.children[0].callback(choix)
            cases = choix.response.edit_message.await_args.kwargs["view"]
            case = partie_enregistree(100).plateau.index(None)
            ecran = interaction(11, self.message)
            await cases.poser(ecran, case)
            ecran.followup.send.assert_not_awaited()
            ecran.response.send_message.assert_not_awaited()
        self.assertEqual(partie_enregistree(100).coups, 9)
        self.assertIn("–", derniere_main(ecran)["content"])
        self.message.channel.send.assert_not_awaited()
        self.assertEqual(self.message.edit.await_count, 5)

    async def test_main_adverse_fermee_pendant_la_pose(self) -> None:
        import discord

        from bot.parties import _mains_ouvertes

        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        attente = interaction(22, self.message)
        await Plateau().main.callback(attente)
        attente.edit_original_response.side_effect = discord.NotFound(
            SimpleNamespace(status=404, reason="Not Found"), "Message privé fermé"
        )
        cases = CasesPrivees(self.message, partie, 11, partie.mains[0][0])
        pose = interaction(11, self.message)
        await cases.poser(pose, 4)
        self.assertNotIn((100, 22), _mains_ouvertes)
        self.assertIsInstance(derniere_main(pose)["view"], Attente)
        self.assertEqual(partie_enregistree(100).coups, 1)
        self.message.edit.assert_awaited_once()
        reprise = interaction(22, self.message)
        reprise.client.get_partial_messageable.return_value.get_partial_message.return_value = self.message
        await afficher_preparation(reprise)
        self.assertIsInstance(reprise.edit_original_response.await_args.kwargs["view"], MainPrivee)

    def preparer_clic_solo(self) -> CasesPrivees:
        partie = Manche.nouvelle(11, 0, "Facile")
        partie.solo_prive = True
        partie.pseudos = ["Paul", "Trivium Bot"]
        base.creer_partie(100, 1, 2, partie)
        return CasesPrivees(self.message, partie, 11, partie.mains[0][0])

    async def test_clic_rapide_deux_etapes_sur_le_meme_message(self) -> None:
        cases = self.preparer_clic_solo()
        clic = interaction(11, self.message)
        with patch("bot.parties.DELAI_RETOUR", 10):
            await cases.poser(clic, 4)
        clic.response.edit_message.assert_awaited_once()
        clic.response.defer.assert_not_awaited()
        clic.edit_original_response.assert_awaited_once()
        self.assertIsNone(clic.response.edit_message.await_args.kwargs["view"])
        self.assertIsInstance(derniere_main(clic)["view"], MainPrivee)
        self.assertEqual(len(derniere_main(clic)["attachments"]), 1)
        self.message.edit.assert_not_awaited()
        self.message.channel.send.assert_not_awaited()

    async def test_clic_lent_confirmation_puis_image_sans_double_pose(self) -> None:
        cases = self.preparer_clic_solo()
        clic = interaction(11, self.message)
        doublon = interaction(11, self.message)
        suite = asyncio.Event()
        preparer = cases.preparer

        async def attendre(case: int) -> TourPrepare:
            await suite.wait()
            return await preparer(case)

        async def confirmer(**options: Any) -> None:
            self.assertNotIn("attachments", options)
            self.assertIn("B2", options["content"])
            await cases.poser(doublon, 0)
            suite.set()

        clic.response.edit_message.side_effect = confirmer
        with patch.object(cases, "preparer", attendre), patch("bot.parties.DELAI_RETOUR", 0):
            await asyncio.wait_for(cases.poser(clic, 4), timeout=5)
        doublon.response.defer.assert_awaited_once()
        doublon.edit_original_response.assert_not_awaited()
        clic.response.edit_message.assert_awaited_once()
        self.assertEqual(clic.edit_original_response.await_count, 2)
        self.assertEqual(len(derniere_main(clic)["attachments"]), 1)
        self.assertEqual(partie_enregistree(100).coups, 2)
        self.assertEqual(partie_enregistree(100).plateau[4], cases.nom)
        self.message.channel.send.assert_not_awaited()

    async def test_envoi_expire_recupere_la_main_sans_rejouer(self) -> None:
        from bot.parties import retenir_main

        cases = self.preparer_clic_solo()
        selection = interaction(11, self.message)
        retenir_main(self.message, 11, selection)
        clic = interaction(11, self.message)

        async def expiration(**options: Any) -> None:
            options["attachments"][0].fp.read()
            raise TimeoutError

        clic.response.edit_message.side_effect = expiration
        with patch("bot.parties.DELAI_RETOUR", 10), self.assertLogs(level="WARNING") as journal:
            await cases.poser(clic, 4)
        self.assertIn("Affichage intermédiaire indisponible", journal.output[0])
        selection.edit_original_response.assert_awaited_once()
        fichier = derniere_main(selection)["attachments"][0]
        Image.open(fichier.fp).verify()
        self.assertEqual(partie_enregistree(100).coups, 2)
        self.message.channel.send.assert_not_awaited()

    async def test_expiration_ne_reutilise_pas_un_autre_message(self) -> None:
        import discord

        from bot.parties import retenir_main

        cases = self.preparer_clic_solo()
        selection = interaction(11, self.message)
        selection.message = SimpleNamespace(id=777)
        retenir_main(self.message, 11, selection)
        clic = interaction(11, self.message)
        clic.response.edit_message.side_effect = discord.NotFound(
            SimpleNamespace(status=404, reason="Not Found"), "Interaction expirée"
        )
        with patch("bot.parties.DELAI_RETOUR", 10), self.assertLogs(level="WARNING") as journal:
            await cases.poser(clic, 4)
        self.assertIn("Affichage intermédiaire indisponible", journal.output[0])
        selection.edit_original_response.assert_not_awaited()
        self.assertEqual(partie_enregistree(100).coups, 2)

    async def test_journal_sans_pseudo_ni_carte(self) -> None:
        cases = self.preparer_clic_solo()
        with patch("bot.parties.SEUIL_LENT", 0), self.assertLogs(level="WARNING") as journal:
            await cases.poser(interaction(11, self.message), 4)
        texte = " ".join(journal.output)
        self.assertIn("jeu et MongoDB", texte)
        self.assertNotIn("Paul", texte)
        self.assertNotIn(cases.nom, texte)

    @patch.dict("os.environ", GROQ_API_KEY="  ")
    async def test_groq_laisse_le_menu_ouvert_sans_lancer_de_partie(self) -> None:
        from bot.interface import ChoixIA

        vue = ChoixIA()
        menu: discord.ui.Select = vue.choisir
        niveaux = [option.value for option in menu.options]
        self.assertEqual(niveaux, ["Facile", "Intermédiaire", "Minimax", "Expert", "Groq"])
        clic = interaction(11, self.message)
        menu._values = ["Groq"]
        await vue.choisir.callback(clic)
        self.assertIs(clic.response.edit_message.await_args.kwargs["view"], vue)
        self.assertFalse(vue.lancement)
        self.assertFalse(vue.is_finished())
        self.assertEqual(base.parties_joueur(1, 11), [])
        self.message.channel.send.assert_not_awaited()

    async def test_lancement_ia_ouvre_la_main_dans_le_menu_prive(self) -> None:
        from bot.interface import ChoixIA
        from bot.parties import FinSolo

        self.message.flags = SimpleNamespace(ephemeral=True)

        def reference(identifiant: int) -> SimpleNamespace:
            return SimpleNamespace(id=identifiant, guild=self.message.guild, channel=self.message.channel)

        self.message.channel.get_partial_message = reference
        for identifiant, niveau in enumerate(
            ("Facile", "Tactique", "Stratégique", "Intermédiaire", "Minimax", "Expert"), 100
        ):
            with self.subTest(niveau=niveau):
                clic = interaction(11, self.message)
                clic.id = identifiant
                clic.user.display_name = "Paul"
                choix = ChoixIA()
                menu: discord.ui.Select = choix.choisir
                menu._values = [niveau]
                await choix.choisir.callback(clic)
                rendu = clic.edit_original_response.await_args.kwargs
                self.assertEqual(rendu["embed"].title, f"Paul vs Trivium Bot ({niveau})")
                self.assertTrue(partie_enregistree(identifiant).solo_prive)
                self.assertIsInstance(rendu["view"], MainPrivee)
                for _ in range(5):
                    await rendu["view"].children[0].callback(clic)
                    placement = clic.response.edit_message.await_args.kwargs["view"]
                    libre = partie_enregistree(identifiant).plateau.index(None)
                    clic = interaction(11, self.message)
                    clic.user.display_name = "Paul"
                    await placement.poser(clic, libre)
                    rendu = derniere_main(clic)
                self.assertIsInstance(rendu["view"], FinSolo)
                self.assertEqual(partie_enregistree(identifiant).coups, 9)
                self.assertEqual(partie_enregistree(identifiant).pseudos, ["Paul", "Trivium Bot"])
                clic.id = identifiant + 100
                await rendu["view"].revanche.callback(clic)
                self.assertEqual(partie_enregistree(clic.id).niveau_ia, niveau)
                self.assertEqual(partie_enregistree(clic.id).coups, 0)
                clic.followup.send.assert_not_awaited()
        self.message.edit.assert_not_awaited()
        self.message.channel.send.assert_not_awaited()

    async def test_fin_revanche_et_consentement(self) -> None:
        partie = Manche.nouvelle(11, 22)
        while partie.coups < 9:
            partie.jouer_tour(partie.joueurs[partie.tour], *partie.choix()[0])
        self.assertEqual(partie.score(0) + partie.score(1), 10)
        base.creer_partie(100, 1, 2, partie)
        suite = SimpleNamespace(
            id=101,
            guild=self.message.guild,
            channel=self.message.channel,
            jump_url="https://discord.com/channels/1/2/101",
            edit=AsyncMock(),
        )
        self.message.channel.send.return_value = suite
        for joueur in (99, 11, 11):
            await Fin().revanche.callback(interaction(joueur, self.message))
        self.message.channel.send.assert_not_awaited()
        for _ in range(2):
            await Fin().revanche.callback(interaction(22, self.message))
        self.message.channel.send.assert_awaited_once()
        self.assertEqual(partie_enregistree(101).joueurs, [22, 11])
        self.assertEqual(partie_enregistree(100).coups, 9)

    def test_captures_quatre_cotes_et_egalite(self) -> None:
        partie = Manche(
            [11, 22],
            [["A"], ["B"]],
            {"A": [7] * 4, "B": [2] * 4},
            [None, "B", None, "B", None, "B", None, "B", None],
            [None, 1, None, 1, None, 1, None, 1, None],
        )
        partie.valeurs["B"][2] = 7
        partie.jouer_tour(11, "A", 4)
        self.assertEqual(partie.camps, [None, 1, None, 0, 0, 0, None, 0, None])
        with self.assertRaises(ValueError):
            partie.jouer_tour(22, "B", 4)

    def test_ia_et_reprise_apres_chaque_coup(self) -> None:
        for i, niveau in enumerate(("Facile", "Tactique", "Stratégique"), 1):
            partie = Manche.nouvelle(11, 0, niveau)
            base.creer_partie(i, 1, 2, partie)
            for attendu in (2, 4, 6, 8, 9):

                def tour(p: Manche) -> None:
                    p.jouer_tour(11, *p.choix()[0])

                base.modifier_partie(i, tour)
                partie = partie_enregistree(i)
                self.assertEqual(partie.coups, attendu)
                self.assertEqual(partie.score(0) + partie.score(1), 10)
            rendu = presentation(partie)
            self.assertIsInstance(rendu["view"], Fin)
            Image.open(rendu["attachments"][0].fp).verify()

    async def test_catalogue_tutoriel_et_vues_persistantes(self) -> None:
        for carte in PAR_NOM.values():
            embed, png = fiche(carte)
            self.assertEqual(embed.title, carte.nom)
            Image.open(BytesIO(png.fp.read())).verify()
        self.assertTrue(essayer(position_defi(0), "Croissant", "B1")[0])
        self.assertFalse(essayer(position_defi(0), "Croissant", "A1")[0])
        self.assertTrue(all(v.is_persistent() for v in (Plateau(), Fin(), MenuAccueil())))
        self.assertIn("cartes", [c.name for c in Commandes().get_app_commands()])

    def test_glyphes_du_catalogue(self) -> None:
        from bot.visuels import police

        fonte = police(24)
        manquant = bytes(fonte.getmask(chr(0x10FFFF)))
        lettres = set("".join(PAR_NOM) + "ŒÉëïùÇ")
        for lettre in lettres:
            if not lettre.isspace():
                self.assertNotEqual(bytes(fonte.getmask(lettre)), manquant, lettre)

    async def test_recuperation_pseudos_ancienne_partie(self) -> None:
        from bot.parties import actualiser

        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        self.message.guild.get_member = lambda identifiant: None
        self.message.guild.fetch_member = AsyncMock(
            side_effect=[SimpleNamespace(display_name="Paul"), SimpleNamespace(display_name="Philippe")]
        )
        await actualiser(self.message)
        await actualiser(self.message)
        self.assertEqual(partie_enregistree(100).pseudos, ["Paul", "Philippe"])
        self.assertEqual(self.message.guild.fetch_member.await_count, 2)
