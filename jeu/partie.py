import unittest

from jeu.carte import Carte
from jeu.partie import Partie
from jeu.plateau import Plateau



#Ca me fait plaisir la team en sah 

class TestPartie(unittest.TestCase):
    def test_mains_sans_doublon(self):
        p = Partie("A", "B")
        noms = [c.nom for m in p.mains.values() for c in m]
        self.assertEqual(len(noms), 10)
        self.assertEqual(len(set(noms)), 10)

    def test_tour_et_coup_invalide(self):
        p = Partie("A", "B", premier="A")
        p.jouer_coup(0, "B2")
        self.assertEqual(p.joueur_courant, "B")
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "B2")  # case occupée
        self.assertEqual(p.joueur_courant, "B")  # le tour n'a pas changé
        self.assertEqual(len(p.mains["B"]), 5)  # la carte n'a pas quitté la main
        with self.assertRaises(ValueError):
            p.jouer_coup(9, "A1")  # carte inexistante
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "Z9")  # position invalide

    def test_partie_complete(self):
        p = Partie("A", "B", premier="A")
        while not p.est_terminee():
            p.jouer_coup(*p.coup_aleatoire())
        self.assertEqual(p.score("A") + p.score("B"), 10)
        self.assertEqual(len(p.mains["A"]), 0)  # le premier joueur a posé ses 5 cartes
        self.assertEqual(len(p.mains["B"]), 1)  # le second garde 1 carte
        with self.assertRaises(ValueError):
            p.jouer_coup(0, "A1")

    def test_capture(self):
        p = Partie("A", "B", premier="A")
        p.mains["A"][0] = Carte("Fort", 9, 9, 9, 9, proprietaire="A")
        p.plateau.poser_carte(Carte("Faible", 1, 1, 1, 1, proprietaire="B"), 1, 1)
        captures = p.jouer_coup(0, "A2")
        self.assertEqual([c.nom for c in captures], ["Faible"])
        self.assertEqual(p.plateau.compter("A"), 2)


if __name__ == "__main__":
    unittest.main()