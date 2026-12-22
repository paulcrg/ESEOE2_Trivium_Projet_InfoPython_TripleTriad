"""Partie classique à deux joueurs, sans avoir besoin de Discord."""

import random

from jeu.carte import Carte, Deck
from jeu.plateau import Plateau


class Partie:
    """
    Objet permettant de jouer une partie classique à deux, sans Discord

    Attributs : joueurs -> list[str]
                joueur_courant -> str
                plateau -> Plateau
                mains -> dict[str, list[Carte]]
    """

    def __init__(self, joueur1: str, joueur2: str, premier: str | None = None) -> None:
        self.joueurs = [joueur1, joueur2]
        self.joueur_courant = joueur1 if premier is None else premier
        if joueur1 == joueur2 or self.joueur_courant not in self.joueurs:
            raise ValueError("Il faut deux joueurs distincts et un premier joueur valide.")
        self.plateau = Plateau()
        main1 = Deck.generer_main_equilibree(joueur1)
        main2 = Deck.generer_main_equilibree(joueur2, {carte.nom for carte in main1})
        self.mains = {joueur1: main1, joueur2: main2}

    def est_terminee(self) -> bool:
        """Vérifie si les neuf cases sont occupées."""
        return self.plateau.est_plein()

    def score(self, joueur: str) -> int:
        """Compte les cartes du joueur sur le plateau et dans sa main."""
        return len(self.mains[joueur]) + self.plateau.compter(joueur)

    def jouer_coup(self, index_carte: int, position: str) -> list[Carte]:
        """Pose la carte, change de joueur et renvoie les cartes capturées."""
        main = self.mains[self.joueur_courant]
        if self.est_terminee() or not 0 <= index_carte < len(main):
            raise ValueError("Cette carte ne peut pas être jouée.")
        ligne, colonne = Plateau.convertir_position(position)
        captures = self.plateau.poser_carte(main[index_carte], ligne, colonne)
        main.pop(index_carte)
        premier, second = self.joueurs
        self.joueur_courant = second if self.joueur_courant == premier else premier
        return captures

    def coup_aleatoire(self) -> tuple[int, str]:
        """Tire une carte de la main et une case libre au hasard."""
        libres = self.plateau.cases_libres()
        if not libres:
            raise ValueError("La partie est terminée.")
        ligne, colonne = random.choice(libres)
        index = random.randrange(len(self.mains[self.joueur_courant]))
        return index, Plateau.nom_position(ligne, colonne)
