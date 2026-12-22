"""Création des cartes et distribution des mains."""

import json
import random
from collections.abc import Collection
from pathlib import Path


class Carte:
    """
    Objet représentant une carte du jeu

    Attributs : nom -> str
                haut -> int
                droite -> int
                bas -> int
                gauche -> int
                niveau -> int
                proprietaire -> str | None
    """

    def __init__(
        self,
        nom: str,
        haut: int,
        droite: int,
        bas: int,
        gauche: int,
        niveau: int = 1,
        proprietaire: str | None = None,
    ) -> None:
        for cote, val in (("haut", haut), ("droite", droite), ("bas", bas), ("gauche", gauche)):
            if not (1 <= val <= 10):
                raise ValueError(f"La valeur '{cote}' de {nom} doit être entre 1 et 10 (reçu: {val}).")

        self.nom = nom
        self.haut = haut
        self.droite = droite
        self.bas = bas
        self.gauche = gauche
        self.niveau = niveau
        self.proprietaire: str | None = proprietaire

    @staticmethod
    def formater_valeur(val: int) -> str:
        """Affiche un A si la valeur vaut 10."""
        return "A" if val == 10 else str(val)

    def copier(self, proprietaire: str | None = None) -> "Carte":
        """Copie la carte pour ne pas modifier celle du catalogue."""
        return Carte(
            nom=self.nom,
            haut=self.haut,
            droite=self.droite,
            bas=self.bas,
            gauche=self.gauche,
            niveau=self.niveau,
            proprietaire=proprietaire if proprietaire is not None else self.proprietaire,
        )

    def __str__(self) -> str:
        h = self.formater_valeur(self.haut)
        d = self.formater_valeur(self.droite)
        b = self.formater_valeur(self.bas)
        g = self.formater_valeur(self.gauche)
        return f"{self.nom} (Niv.{self.niveau})\n   {h}\n {g}   {d}\n   {b}"

    def __repr__(self) -> str:
        return (
            f"Carte(nom={self.nom!r}, H={self.haut}, D={self.droite}, "
            f"B={self.bas}, G={self.gauche}, proprietaire={self.proprietaire!r})"
        )


FICHIER_CARTES = Path(__file__).with_name("cartes.json")


def charger_catalogue(chemin: Path = FICHIER_CARTES) -> list[Carte]:
    """Lit le fichier JSON et crée un objet Carte pour chaque entrée."""
    with open(chemin, encoding="utf-8") as fichier:
        donnees = json.load(fichier)
    return [Carte(**infos) for infos in donnees]


CATALOGUE_CARTES: list[Carte] = charger_catalogue()


class Deck:
    """
    Classe qui distribue les cartes aux deux joueurs
    """

    @staticmethod
    def generer_main_equilibree(proprietaire: str, exclus: Collection[str] = ()) -> list[Carte]:
        """Tire une carte par niveau en évitant les plats déjà distribués."""
        main: list[Carte] = []
        for niveau in range(1, 6):
            cartes_niveau = [c for c in CATALOGUE_CARTES if c.niveau == niveau and c.nom not in exclus]
            carte_choisie = random.choice(cartes_niveau)
            main.append(carte_choisie.copier(proprietaire=proprietaire))
        random.shuffle(main)
        return main
