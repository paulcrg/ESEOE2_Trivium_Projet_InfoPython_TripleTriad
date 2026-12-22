"""Comparaison des décisions des IA avec les résultats du jeu."""

import random
import unittest
from copy import deepcopy

from bot.manche import Manche
from ia.minimax import Recherche, choisir_coup


def position(seed: int, coups: int) -> Manche:
    """Crée une partie reproductible en jouant le nombre de coups demandé."""
    random.seed(seed)
    partie = Manche.nouvelle(11, 0)
    for _ in range(coups):
        partie.jouer(partie.joueurs[partie.tour], *random.choice(partie.choix()))
    return partie


def scores_possibles(partie: Manche, profondeur: int) -> dict[tuple[str, int], int]:
    """Teste toutes les suites de coups pour vérifier le résultat de Minimax."""
    camp = partie.tour
    scores = {}
    for coup in partie.choix():
        suite = deepcopy(partie)
        suite.jouer(partie.joueurs[camp], *coup)
        if profondeur == 1:
            scores[coup] = suite.score(camp)
        else:
            reponses = scores_possibles(suite, profondeur - 1)
            scores[coup] = 10 - max(reponses.values())
    return scores


class TestIA(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(random.setstate, random.getstate())

    def test_quatre_niveaux_jusqu_a_la_fin(self) -> None:
        for niveau in ("Facile", "Intermédiaire", "Minimax", "Expert"):
            with self.subTest(niveau=niveau):
                partie = position(5, 0)
                partie.niveau_ia = niveau
                for attendu in (2, 4, 6, 8, 9):
                    partie.jouer_tour(11, *partie.choix()[0])
                    partie = Manche.restaurer(partie.sauvegarde())
                    self.assertEqual(partie.coups, attendu)
                    self.assertEqual(partie.score(0) + partie.score(1), 10)
                    self.assertEqual(partie.niveau_ia, niveau)
                self.assertEqual(len(partie.mains[1]), 1)

    def test_intermediaire_choisit_le_plus_de_captures(self) -> None:
        partie = position(1, 5)
        scores = scores_possibles(partie, 1)
        for niveau in ("Intermédiaire", "Tactique"):
            partie.niveau_ia = niveau
            self.assertEqual(scores[partie.coup_ia()], max(scores.values()))

    def test_minimax_anticipe_la_meilleure_reponse(self) -> None:
        for coups in (1, 3, 5, 7):
            partie = position(coups, coups)
            scores = scores_possibles(partie, 2)
            for niveau in ("Minimax", "Stratégique"):
                partie.niveau_ia = niveau
                avant = partie.sauvegarde()
                self.assertEqual(scores[partie.coup_ia()], max(scores.values()))
                self.assertEqual(partie.sauvegarde(), avant)

    def test_deux_cases_libres_reponse_forcee(self) -> None:
        for seed in range(24):
            partie = position(seed, 7)
            avant = partie.sauvegarde()
            scores = scores_possibles(partie, 2)
            recherche = Recherche(partie)
            gain, choix = recherche.deux_dernieres_cases(1, recherche.libres, 0, -100, 100)
            self.assertEqual(partie.score(1) + gain, max(scores.values()))
            assert choix is not None
            self.assertEqual(scores[choix], max(scores.values()))
            self.assertEqual(recherche.plateau, avant["plateau"])
            self.assertEqual(recherche.camps, avant["camps"])

    def test_expert_contre_toutes_les_fins_possibles(self) -> None:
        for seed in range(8):
            partie = position(seed, 5)
            partie.niveau_ia = "Expert"
            scores = scores_possibles(partie, 4)
            self.assertEqual(scores[partie.coup_ia()], max(scores.values()), seed)

    def test_expert_trouve_une_victoire_que_minimax_manque(self) -> None:
        # Le Couscous en C2 semble meilleur sur deux poses. En gardant
        # cette carte pour plus tard, le bot peut garantir une victoire 6-4.
        valeurs = {
            "Purée": [2, 3, 4, 5],
            "Vol-au-vent": [9, 9, 8, 8],
            "Hot-dog": [6, 3, 4, 5],
            "Couscous": [7, 8, 7, 6],
            "Frites": [2, 4, 5, 3],
            "Paella": [7, 7, 5, 4],
            "Mont d’Or": [8, 6, 8, 6],
            "Poulet Gaston-Gérard": [7, 8, 10, 9],
            "Croque-monsieur gratiné": [5, 6, 3, 5],
            "Pot-au-feu": [3, 7, 7, 5],
        }
        partie = Manche(
            [11, 0],
            [["Purée", "Vol-au-vent"], ["Hot-dog", "Couscous", "Frites"]],
            valeurs,
            [
                None,
                "Paella",
                None,
                "Mont d’Or",
                "Poulet Gaston-Gérard",
                None,
                "Croque-monsieur gratiné",
                None,
                "Pot-au-feu",
            ],
            [None, 1, None, 1, 1, None, 0, None, 0],
        )
        scores = scores_possibles(partie, 4)
        partie.niveau_ia = "Minimax"
        self.assertEqual(scores[partie.coup_ia()], 5)
        partie.niveau_ia = "Expert"
        self.assertEqual(scores[partie.coup_ia()], 6)

    def test_expert_garde_le_dernier_calcul_termine(self) -> None:
        partie = position(19, 1)
        avant = partie.sauvegarde()
        coup = choisir_coup(partie, expert=True, budget=0)
        scores = scores_possibles(partie, 2)
        self.assertEqual(scores[coup], max(scores.values()))
        self.assertEqual(partie.sauvegarde(), avant)

    def test_simulation_identique_au_plateau_et_reversible(self) -> None:
        for coups in range(9):
            partie = position(15, coups)
            recherche = Recherche(partie)
            camp = partie.tour
            for nom, case in partie.choix():
                suite = deepcopy(partie)
                suite.jouer(partie.joueurs[camp], nom, case)
                prises = recherche.captures(nom, case, camp)
                recherche.poser(nom, case, camp, prises)
                self.assertEqual(recherche.camps, suite.camps)
                self.assertEqual(recherche.plateau, suite.plateau)
                recherche.annuler(case, camp, prises)
                self.assertEqual(recherche.camps, partie.camps)
                self.assertEqual(recherche.plateau, partie.plateau)
