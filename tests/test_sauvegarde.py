"""Tests des sauvegardes quand plusieurs joueurs cliquent en même temps."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import mongomock

from bot import preparations as base
from bot.manche import Manche
from tests.simulations import partie_enregistree


class TestSauvegarde(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(
            patch.object(base, "collection", return_value=mongomock.MongoClient().trivium.parties)
        )
        base.initialiser_parties()
        self.partie = Manche.nouvelle(11, 0, "Expert")
        base.creer_partie(100, 1, 2, self.partie)

    def test_autre_partie_pendant_la_reflexion(self) -> None:
        duel = Manche.nouvelle(22, 33)
        base.creer_partie(200, 1, 2, duel)

        def pendant_le_calcul(partie: Manche) -> tuple[str, int]:
            self.assertEqual(partie_enregistree(100).coups, 0)
            base.jouer_tour(200, 0, 22, duel.mains[0][0], 0)
            return partie.choix()[0]

        with patch.object(Manche, "coup_ia", pendant_le_calcul):
            base.jouer_tour(100, 0, 11, self.partie.mains[0][0], 4)
        self.assertEqual(partie_enregistree(200).coups, 1)
        self.assertEqual(partie_enregistree(100).coups, 2)

    def test_deux_clics_simultanes_un_seul_tour_valide(self) -> None:
        attente = Barrier(2, timeout=5)

        def repondre(partie: Manche) -> tuple[str, int]:
            attente.wait()  # Les deux calculs sont partis de la même sauvegarde.
            return partie.choix()[0]

        with patch.object(Manche, "coup_ia", repondre), ThreadPoolExecutor(2) as pool:
            clics = [pool.submit(base.jouer_tour, 100, 0, 11, nom, 4) for nom in self.partie.mains[0][:2]]
        valides = [clic.result() for clic in clics if clic.exception() is None]
        self.assertEqual(len(valides), 1)
        self.assertEqual(sum(isinstance(clic.exception(), ValueError) for clic in clics), 1)
        self.assertEqual(partie_enregistree(100), valides[0])
        self.assertEqual(valides[0].coups, 2)

    def test_echec_du_calcul_ne_sauvegarde_pas_un_demi_tour(self) -> None:
        with patch.object(Manche, "coup_ia", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                base.jouer_tour(100, 0, 11, self.partie.mains[0][0], 4)
        self.assertEqual(partie_enregistree(100), self.partie)
