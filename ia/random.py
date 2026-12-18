import random

from jeu.plateau import Plateau


class BotRandom:
    """Niveau intermédiaire. Les coups à égalité sont départagés au hasard."""

    def __init__(self, seed=None):
        self._rng = random.Random(seed)

    def choisir_coup_coordonnees(self, plateau, main):
        if not main:
            raise ValueError("La main de l'IA est vide : impossible de jouer.")
        libres = plateau.cases_libres()
        if not libres:
            raise ValueError("Le plateau est plein : aucun coup disponible.")

        meilleurs = []
        maximum = 0
        for index, carte in enumerate(main):
            for ligne, colonne in libres:
                gain = len(plateau.captures_possibles(carte, ligne, colonne))
                if gain > maximum:
                    maximum = gain
                    meilleurs.clear()
                if gain == maximum:
                    meilleurs.append((index, ligne, colonne))

        # Sans capture possible, tous les coups ont le même gain de zéro.
        return self._rng.choice(meilleurs)

    def choisir_coup(self, plateau, main):
        index, ligne, colonne = self.choisir_coup_coordonnees(plateau, main)
        return index, Plateau.nom_position(ligne, colonne)
