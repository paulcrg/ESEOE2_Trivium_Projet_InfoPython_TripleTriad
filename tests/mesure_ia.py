"""Mesure du temps de décision des quatre IA locales."""

import random
from statistics import median
from time import perf_counter

from bot.manche import Manche


def positions() -> dict[int, list[Manche]]:
    """Prépare les mêmes positions de départ pour les quatre niveaux locaux."""
    exemples: dict[int, list[Manche]] = {1: [], 3: [], 5: [], 7: []}
    for seed in range(32):
        random.seed(seed)
        partie = Manche.nouvelle(11, 0)
        for tour in range(1, 8):
            partie.jouer(partie.joueurs[partie.tour], *random.choice(partie.choix()))
            if tour in exemples:
                exemples[tour].append(Manche.restaurer(partie.sauvegarde()))
    return exemples


if __name__ == "__main__":
    exemples = positions()
    print("Durée médiane du calcul en ms, hors Discord, images et MongoDB")
    print("Niveau            Tour 2    Tour 4    Tour 6    Tour 8")
    for niveau in ("Facile", "Intermédiaire", "Minimax", "Expert"):
        print(f"{niveau:15}", end="")
        for parties in exemples.values():
            temps = []
            for partie in parties:
                partie.niveau_ia = niveau
                debut = perf_counter()
                coup = partie.coup_ia()
                temps.append(1000 * (perf_counter() - debut))
                assert coup in partie.choix()
            print(f"{median(temps):10.4f}", end="")
        print()
