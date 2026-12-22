"""Recherche du meilleur coup pour les niveaux Minimax et Expert."""

from __future__ import annotations

import random
from time import perf_counter
from typing import TYPE_CHECKING

from jeu.regles import VOISINS, resoudre

if TYPE_CHECKING:
    from bot.manche import Manche

# Un coup contient le nom du plat et le numéro de la case.
Coup = tuple[str, int]
CoupAvecPrises = tuple[str, int, list[int]]
Resultat = tuple[int, Coup | None]


class Recherche:
    """
    Objet qui permet de tester plusieurs coups sans modifier la vraie partie

    Attributs : plateau -> list[str | None]
                camps -> list[int | None]
                valeurs -> dict[str, list[int]]
                mains -> list[list[str]]
                tour -> int
                libres -> list[int]
                limite -> float | None
                options -> list[str]
                special -> bool
    """

    def __init__(self, partie: Manche) -> None:
        self.plateau = partie.plateau.copy()
        self.camps = partie.camps.copy()
        self.valeurs = partie.valeurs
        self.mains = [main.copy() for main in partie.mains]
        self.tour = partie.tour
        self.libres = [i for i, nom in enumerate(self.plateau) if nom is None]
        self.limite: float | None = None
        self.options = partie.options
        self.special = "identique" in self.options or "plus" in self.options
        if "cache" in self.options:
            self.estimer_main()

    def estimer_main(self) -> None:
        """En Classique, tire une main possible sans consulter les cartes cachées."""
        from jeu.carte import CATALOGUE_CARTES

        visibles = set(self.plateau) | set(self.mains[self.tour])
        candidates = [c for c in CATALOGUE_CARTES if c.nom not in visibles]
        nombre = len(self.mains[1 - self.tour])
        cartes = random.sample(candidates, nombre)
        self.mains[1 - self.tour] = [c.nom for c in cartes]
        self.valeurs = {nom: self.valeurs[nom] for nom in visibles if nom is not None}
        for c in cartes:
            self.valeurs[c.nom] = [c.haut, c.droite, c.bas, c.gauche]

    def captures(self, nom: str, case: int, camp: int) -> list[int]:
        """Cherche les cases que le bot prendrait en jouant ce coup."""
        if self.special:
            return list(resoudre(self.plateau, self.camps, self.valeurs, nom, case, camp, self.options))
        attaque = self.valeurs[nom]
        prises = []
        for voisin, cote, oppose in VOISINS[case]:
            cible = self.plateau[voisin]
            if cible is not None and self.camps[voisin] == 1 - camp:
                defense = self.valeurs[cible]
                if attaque[cote] > defense[oppose]:
                    prises.append(voisin)
        return prises

    def poser(self, nom: str, case: int, camp: int, prises: list[int]) -> None:
        """Simule la pose et change le camp des cartes prises."""
        self.plateau[case] = nom
        self.camps[case] = camp
        for voisin in prises:
            self.camps[voisin] = camp

    def annuler(self, case: int, camp: int, prises: list[int]) -> None:
        """Remet la grille dans son état avant la simulation."""
        self.plateau[case] = None
        self.camps[case] = None
        for voisin in prises:
            self.camps[voisin] = 1 - camp

    def coups_tries(self, camp: int, libres: list[int]) -> list[CoupAvecPrises]:
        """Classe les coups du plus grand au plus petit nombre de prises."""
        # Tester les plus grosses prises en premier permet d’écarter plus vite les autres coups.
        coups = []
        for case in libres:
            for nom in self.mains[camp]:
                prises = self.captures(nom, case, camp)
                coups.append((nom, case, prises))
        coups.sort(key=lambda coup: len(coup[2]), reverse=True)
        return coups

    def dernier_coup(self, camp: int, libres: list[int], score: int, beta: int) -> Resultat:
        """Compte les prises quand il reste une seule pose à étudier."""
        meilleur = -1
        choix = None
        for case in libres:
            for nom in self.mains[camp]:
                gain = len(self.captures(nom, case, camp))
                if gain > meilleur:
                    meilleur = gain
                    choix = (nom, case)
                if score + meilleur >= beta:
                    return score + meilleur, choix
        return score + meilleur, choix

    def deux_dernieres_cases(
        self, camp: int, libres: list[int], score: int, alpha: int, beta: int
    ) -> Resultat:
        """Teste les deux dernières cases quand la réponse adverse est imposée."""
        # Après la pose, il ne reste qu’une carte à l’adversaire et une seule case libre.
        reponse = self.mains[1 - camp][0]
        meilleur = None
        for i, case in enumerate(libres):
            autre = libres[1 - i]
            for nom in self.mains[camp]:
                prises = self.captures(nom, case, camp)
                points = score + len(prises)
                if points <= alpha:
                    continue
                self.poser(nom, case, camp, prises)
                points -= len(self.captures(reponse, autre, 1 - camp))
                self.annuler(case, camp, prises)
                if points > alpha:
                    alpha = points
                    meilleur = (nom, case)
                    if alpha >= beta:
                        return alpha, meilleur
        return alpha, meilleur

    def minimax(
        self,
        camp: int,
        libres: list[int],
        profondeur: int,
        score: int,
        alpha: int,
        beta: int,
        coups: list[CoupAvecPrises] | None = None,
    ) -> Resultat:
        """
        Compare les coups en supposant que l’adversaire joue au mieux.

        La profondeur correspond au nombre de poses à simuler.
        La borne alpha représente le meilleur score déjà garanti.
        La recherche s’arrête à beta car l’adversaire peut déjà faire aussi bien ailleurs.
        """
        if self.limite is not None and perf_counter() >= self.limite:
            raise TimeoutError

        if profondeur == 1:
            return self.dernier_coup(camp, libres, score, beta)

        if coups is None and len(libres) == 2 and len(self.mains[1 - camp]) == 1:
            return self.deux_dernieres_cases(camp, libres, score, alpha, beta)

        if coups is None:
            coups = self.coups_tries(camp, libres)
        meilleur_coup = None
        for nom, case, prises in coups:
            # Poser une carte la déplace de la main à la grille.
            # Seules les captures changent le score.
            points = score + len(prises)
            # La dernière réponse adverse peut seulement réduire le gain.
            # Si le gain est déjà inférieur ou égal à alpha, la simulation s’arrête ici.
            if profondeur == 2 and points <= alpha:
                continue

            self.poser(nom, case, camp, prises)
            main = self.mains[camp]
            index = main.index(nom)
            main.pop(index)
            restantes = [i for i in libres if i != case]
            try:
                # Le gain d’un joueur est la perte de l’autre, d’où le changement de signe.
                adverse, _ = self.minimax(1 - camp, restantes, profondeur - 1, -points, -beta, -alpha)
                points = -adverse
            finally:
                # La grille et la main sont rétablies même si le temps de calcul est écoulé.
                main.insert(index, nom)
                self.annuler(case, camp, prises)

            if points > alpha:
                alpha = points
                meilleur_coup = (nom, case)
            if alpha >= beta:
                break
        return alpha, meilleur_coup


def choisir_coup(partie: Manche, expert: bool = False, budget: float = 0.5) -> Coup:
    """Teste deux poses puis va plus loin en Expert si le temps le permet."""
    recherche = Recherche(partie)
    camp = recherche.tour
    libres = recherche.libres
    if not libres or not recherche.mains[camp]:
        raise ValueError("Aucun coup disponible.")

    if expert:
        coups = recherche.coups_tries(camp, libres)
    else:
        # Le mélange départage les coups de même score.
        coups = [(nom, case, recherche.captures(nom, case, camp)) for nom, case in partie.choix()]
        random.shuffle(coups)
    profondeur = min(2, len(libres))
    _, choix = recherche.minimax(camp, libres, profondeur, 0, -100, 100, coups)
    if choix is None:
        raise ValueError("Aucun coup disponible.")
    if not expert:
        return choix

    # En cas de dépassement du délai, le dernier calcul terminé donne le coup à jouer.
    recherche.limite = perf_counter() + budget
    while profondeur < len(libres):
        profondeur = min(profondeur + 2, len(libres))
        coups.sort(key=lambda coup: coup[:2] != choix)
        try:
            _, suivant = recherche.minimax(camp, libres, profondeur, 0, -100, 100, coups)
            if suivant is not None:
                choix = suivant
        except TimeoutError:
            break
    return choix
