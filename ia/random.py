from __future__ import annotations

import random

from jeu.carte import Carte
from jeu.plateau import DIRECTIONS, TAILLE, Plateau


class BotRandom:
    """
    IA Random pour Triple Triad.

    Principe :
    - Si au moins un coup permet de capturer une ou plusieurs cartes adverses,
      le bot choisit aléatoirement parmi les coups qui capturent le plus de cartes.
    - Sinon, il joue un coup totalement aléatoire parmi les coups possibles.
    """

    def __init__(self, seed: int | None = None) -> None:
        """
        seed: Graine optionnelle pour rendre les tirages reproductibles (utile pour les tests).
        
        """
        self._rng: random.Random = random.Random(seed)

    def _compter_captures(
        self,
        plateau: Plateau,
        carte: Carte,
        ligne: int,
        colonne: int,
    ) -> int:

        captures: int = 0
        for dl, dc, mon_cote, son_cote in DIRECTIONS:
            l: int = ligne + dl
            c: int = colonne + dc
            if not (0 <= l < TAILLE and 0 <= c < TAILLE):
                continue

            voisine: Carte | None = plateau.obtenir_carte(l, c)
            if voisine is None or voisine.proprietaire == carte.proprietaire:
                continue

            if getattr(carte, mon_cote) > getattr(voisine, son_cote):
                captures += 1

        return captures

    def choisir_coup_coordonnees(
        self,
        plateau: Plateau,
        main: list[Carte],
    ) -> tuple[int, int, int]:
        """
        Choisit un coup sous la forme (index_carte, ligne, colonne).

        """
        cases_libres: list[tuple[int, int]] = plateau.cases_libres()
        if not main:
            raise ValueError("La main de l'IA est vide : impossible de jouer.")
        if not cases_libres:
            raise ValueError("Le plateau est plein : aucun coup disponible.")

        coups_legaux: list[tuple[int, int, int]] = []
        meilleurs_coups: list[tuple[int, int, int]] = []
        meilleur_gain: int = 0

        for index_carte, carte in enumerate(main):
            for ligne, colonne in cases_libres:
                coup = (index_carte, ligne, colonne)
                coups_legaux.append(coup)

                gain = self._compter_captures(plateau, carte, ligne, colonne)
                if gain > meilleur_gain:
                    meilleur_gain = gain
                    meilleurs_coups = [coup]
                elif gain == meilleur_gain and gain > 0:
                    meilleurs_coups.append(coup)

        if meilleur_gain > 0:
            return self._rng.choice(meilleurs_coups)

        return self._rng.choice(coups_legaux)

    def choisir_coup(
        self,
        plateau: Plateau,
        main: list[Carte],
    ) -> tuple[int, str]:
        """
        Choisit un coup directement compatible avec Partie.jouer_coup(index_carte, position)
        sous la forme (index_carte, 'B2').
        """
        index_carte, ligne, colonne = self.choisir_coup_coordonnees(plateau, main)
        position: str = Plateau.nom_position(ligne, colonne)
        return index_carte, position