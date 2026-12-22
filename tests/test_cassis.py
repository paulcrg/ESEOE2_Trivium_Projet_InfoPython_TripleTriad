"""Tests des scores, des défis et de la navigation dans les menus."""

import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import discord
import mongomock
from pymongo.errors import DuplicateKeyError

import journal
from bot import preparations as base
from bot.catalogue import PAR_NIVEAU, PAR_NOM, Catalogue
from bot.entrainement import DEFIS, essayer, position_defi
from bot.interface import MenuAccueil
from bot.manche import CASES, Manche
from bot.visuels import dessiner_plateau, fond_partie, fond_prive, vue_privee
from tests.simulations import interaction, lancer_commande


class Scores(unittest.TestCase):
    def test_score_de_cinq_a_cinq_et_transfert_par_prise(self) -> None:
        p = Manche.nouvelle(11, 22)
        self.assertEqual([p.score(0), p.score(1)], [5, 5])
        for tour in range(9):
            joueur = p.tour
            avant = p.score(joueur)
            p.jouer_tour(p.joueurs[joueur], *p.choix()[0])
            self.assertEqual(p.score(joueur), avant + len(p.retournees))
            self.assertEqual(p.score(0) + p.score(1), 10)
            if tour == 0:
                self.assertEqual([p.score(0), p.score(1)], [5, 5])
        self.assertEqual(p.score(1), p.camps.count(1) + 1)

    def test_fond_intact_sous_les_deux_scores(self) -> None:
        p = Manche.nouvelle(11, 22)
        noms = ["Paul", "Philippe"]
        public = dessiner_plateau(p, noms)
        for x in (8, 812):
            zone = (x, 492, x + 220, 532)
            self.assertEqual(public.crop(zone).tobytes(), fond_partie().crop(zone).tobytes())
        for ouvert, haut in ((False, 132), (True, 324)):
            p.options = ["open" if ouvert else "cache"]
            prive = vue_privee(dessiner_plateau(p, noms), p, noms, 0)
            marge = (prive.width - 574) // 2
            for x in (0, prive.width - marge):
                zone = (x, haut + 365, x + marge, haut + 410)
                self.assertEqual(prive.crop(zone).tobytes(), fond_prive(ouvert).crop(zone).tobytes())

    def test_defis_jouables(self) -> None:
        for i, defi in enumerate(DEFIS):
            solutions = [
                (nom, case)
                for nom in defi.main
                for case in CASES
                if case not in defi.cibles and essayer(position_defi(i), nom, case)[0]
            ]
            self.assertTrue(solutions)
        self.assertEqual(solutions, [("Tiramisu", "B2")])
        self.assertIn("Combo", essayer(position_defi(2), "Tiramisu", "B2")[1])


class Navigation(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.db: mongomock.Collection = mongomock.MongoClient().trivium.parties
        self.enterContext(patch.object(base, "collection", return_value=self.db))
        base.initialiser_parties()
        self.msg: Any = SimpleNamespace(id=12, flags=SimpleNamespace(ephemeral=True), channel=None)

    async def clic(self, vue: discord.ui.View, label: str) -> dict:
        it = interaction(11, self.msg)
        it.user.display_name = "Paul"
        bouton = next(b for b in vue.children if getattr(b, "label", None) == label)
        assert isinstance(bouton, discord.ui.Button)
        self.assertFalse(bouton.disabled)
        await bouton.callback(it)
        it.response.send_message.assert_not_awaited()
        it.followup.send.assert_not_awaited()
        reponse = it.response.edit_message.await_args or it.edit_original_response.await_args
        return reponse.kwargs

    async def test_un_message_pour_le_parcours(self) -> None:
        it = interaction(11, self.msg)
        it.message = None
        await lancer_commande("menu", it)
        self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
        vue = it.response.send_message.await_args.kwargs["view"]
        for label in (
            "Règles du jeu",
            "Menu",
            "Entraînement",
            "Indice",
            "1 · Croissant",
            "B1",
            "Réessayer",
            "Autre défi",
            "Menu",
            "Cartes",
            "Menu",
            "Reprendre",
            "Open",
            "Affronter l’IA",
            "Retour aux règles",
            "Défier un joueur",
            "Retour aux règles",
            "Menu",
        ):
            reponse = await self.clic(vue, label)
            vue = reponse["view"]
            if label == "B1":
                self.assertIn("réussi", reponse["content"])
            if label == "Retour aux règles":
                self.assertEqual(vue.options, ("open",))
            if label == "Menu":
                self.assertEqual(reponse["attachments"], [])
                self.assertIsInstance(vue, MenuAccueil)

    async def test_ancien_menu_public(self) -> None:
        self.msg.flags.ephemeral = False
        it = interaction(11, self.msg)
        await MenuAccueil().regles.callback(it)
        self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
        it.response.edit_message.assert_not_awaited()

    async def test_fiche_directe_et_suivante(self) -> None:
        it = interaction(11, self.msg)
        it.message = None
        await lancer_commande("cartes", it, "Raclette")
        vue = it.response.send_message.await_args.kwargs["view"]
        suivant = await self.clic(vue, "Suivant →")
        self.assertNotEqual(suivant["embed"].title, "Raclette")
        retour = await self.clic(suivant["view"], "← Précédent")
        self.assertEqual(retour["embed"].title, "Raclette")
        self.assertEqual(len(retour["attachments"]), 1)

    async def test_cinq_niveaux_et_retour_sur_la_derniere_fiche(self) -> None:
        vue = Catalogue(PAR_NOM["Raclette"])
        for n in (1, 2, 3, 5, 4):
            rendu = await self.clic(vue, f"Niv. {n}")
            vue = rendu["view"]
            nom = "Raclette" if n == 4 else PAR_NIVEAU[n][0]
            self.assertEqual(rendu["embed"].title, nom)
            self.assertEqual(len(rendu["attachments"]), 1)
            self.assertEqual([b.label for b in vue.children if b.disabled], [f"Niv. {n}"])
            options = next(c.options for c in vue.children if c.row == 1)
            self.assertEqual([o.label for o in options if o.default], [nom])
            self.assertTrue(all(o.label in PAR_NIVEAU[n] for o in options))
        autre = await self.clic(Catalogue(PAR_NOM["Baguette"]), "Niv. 4")
        self.assertEqual(autre["embed"].title, PAR_NIVEAU[4][0])

    async def test_entree_directe_liste_et_boucle(self) -> None:
        it = interaction(11, self.msg)
        it.message = None
        await lancer_commande("cartes", it)
        rendu = it.response.send_message.await_args.kwargs
        self.assertEqual(rendu["embed"].title, "Baguette")
        self.assertTrue(rendu["ephemeral"])
        self.assertIn("file", rendu)
        retour = await self.clic(rendu["view"], "← Précédent")
        self.assertEqual(retour["embed"].title, PAR_NIVEAU[1][-1])
        premier = await self.clic(retour["view"], "Suivant →")
        self.assertEqual(premier["embed"].title, "Baguette")
        menu = next(c for c in premier["view"].children if c.row == 1)
        menu._values = ["Croissant"]
        clic = interaction(11, self.msg)
        await menu.callback(clic)
        clic.response.send_message.assert_not_awaited()
        fiche = clic.response.edit_message.await_args.kwargs["embed"]
        self.assertEqual(fiche.title, "Croissant")
        self.assertIn("2 sur 16", fiche.footer.text)

    async def test_toutes_les_fiches_respectent_les_limites_discord(self) -> None:
        for carte in PAR_NOM.values():
            rows = Catalogue(carte).to_components()
            self.assertEqual([len(r["components"]) for r in rows], [5, 1, 3])
            self.assertLessEqual(len(rows[1]["components"][0]["options"]), 25)

    def test_journal_et_revanche_unique(self) -> None:
        p = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, p)
        base.creer_partie(200, 1, 2, p, 100)
        with self.assertRaises(DuplicateKeyError):
            base.creer_partie(300, 1, 2, p, 100)
        self.assertEqual(base.suite_revanche(100), (200,))
        base.jouer_tour(100, 0, 11, p.mains[0][0], 4)
        self.assertEqual(list(journal.recentes(self.db, 20))[0]["total"], 1)
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            journal.afficher(self.db)
        self.assertIn("grille 1–0", sortie.getvalue())
        self.assertEqual(base.parties_joueur(1, 22)[1][-1], 1)
        self.assertFalse(base.parties_joueur(2, 22))
