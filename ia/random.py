"""Choix du coup du bot Intermédiaire."""

import random

from jeu.carte import Carte
from jeu.plateau import Plateau


class BotRandom:
    """
    Objet qui choisit au hasard un des coups qui rapportent le plus de cartes

    Attributs : _rng -> random.Random
    """

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)

    def choisir_coup_coordonnees(self, plateau: Plateau, main: list[Carte]) -> tuple[int, int, int]:
        """Renvoie le numéro de la carte, la ligne et la colonne du coup choisi."""
        if not main:
            raise ValueError("La main de l'IA est vide : impossible de jouer.")
        libres = plateau.cases_libres()
        if not libres:
            raise ValueError("Le plateau est plein : aucun coup disponible.")

        meilleurs: list[tuple[int, int, int]] = []
        maximum = 0
        for index, carte in enumerate(main):
            for ligne, colonne in libres:
                gain = len(plateau.captures_possibles(carte, ligne, colonne))
                if gain > maximum:
                    maximum = gain
                    meilleurs.clear()
                if gain == maximum:
                    meilleurs.append((index, ligne, colonne))

        # Sans prise possible, tous les coups participent au tirage.
        return self._rng.choice(meilleurs)
