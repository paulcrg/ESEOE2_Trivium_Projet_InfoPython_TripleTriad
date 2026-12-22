"""Tests des tours, de la distribution et des captures classiques."""

import unittest

from jeu.carte import Carte
from jeu.partie import Partie


class TestPartie(unittest.TestCase):
    def test_mains_sans_doublon(self) -> None:
        p = Partie("A", "B")
        noms = [c.nom for m in p.mains.values() for c in m]
        self.assertEqual(len(noms), 10)
        self.assertEqual(len(set(noms)), 10)

    def test_tour_et_coup_invalide(self) -> None:
        p = Partie("A", "B", premier="A")
        p.jouer_coup(0, "B2")
        self.assertEqual(p.joueur_courant, "B")
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "B2")  # La case est déjà occupée.
        self.assertEqual(p.joueur_courant, "B")
        self.assertEqual(len(p.mains["B"]), 5)
        with self.assertRaises(ValueError):
            p.jouer_coup(9, "A1")  # La main contient cinq cartes.
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "Z9")  # La case est hors de la grille.

    def test_partie_complete(self) -> None:
        p = Partie("A", "B", premier="A")
        while not p.est_terminee():
            p.jouer_coup(*p.coup_aleatoire())
        self.assertEqual(p.score("A") + p.score("B"), 10)
        self.assertEqual(len(p.mains["A"]), 0)
        self.assertEqual(len(p.mains["B"]), 1)  # La dixième carte reste en main.
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "A1")

    def test_ia_tactique_prend_le_coup_a_deux_captures(self) -> None:
        from bot.manche import Manche

        partie = Manche(
            [11, 0],
            [[], ["Fort", "Faible"]],
            {"Fort": [9] * 4, "Faible": [1] * 4, "Cible": [4] * 4},
            [None, "Cible", None, "Cible", None, None, None, None, "Faible"],
            [None, 0, None, 0, None, None, None, None, 1],
            "Tactique",
        )
        nom, case = partie.coup_ia()
        self.assertEqual(nom, "Fort")
        self.assertIn(case, (0, 4))
        partie.jouer(0, nom, case)
        self.assertEqual(partie.camps.count(0), 0)

    def test_capture(self) -> None:
        p = Partie("A", "B", premier="A")
        p.mains["A"][0] = Carte("Fort", 9, 9, 9, 9, proprietaire="A")
        p.plateau.poser_carte(Carte("Faible", 1, 1, 1, 1, proprietaire="B"), 1, 1)
        captures = p.jouer_coup(0, "A2")
        self.assertEqual([c.nom for c in captures], ["Faible"])
        self.assertEqual(p.plateau.compter("A"), 2)


if __name__ == "__main__":
    unittest.main()
