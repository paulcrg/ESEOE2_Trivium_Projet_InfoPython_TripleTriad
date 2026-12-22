"""Placement des cartes et prises classiques sur la grille."""

from jeu.carte import Carte

TAILLE = 3
LETTRES = "ABC"

# Chaque direction donne le décalage et les deux côtés à comparer.
DIRECTIONS = (
    (-1, 0, "haut", "bas"),
    (0, 1, "droite", "gauche"),
    (1, 0, "bas", "haut"),
    (0, -1, "gauche", "droite"),
)


class Plateau:
    """
    Objet représentant le plateau de 3 lignes et 3 colonnes

    Attributs : cases -> list[list[Carte | None]]
    """

    def __init__(self) -> None:
        self.cases: list[list[Carte | None]] = [[None] * TAILLE for _ in range(TAILLE)]

    @staticmethod
    def convertir_position(position: str) -> tuple[int, int]:
        """Convertit 'B2' en (ligne, colonne) = (1, 1)."""
        position = position.strip().upper()
        if len(position) != 2 or position[0] not in LETTRES or position[1] not in "123":
            raise ValueError(f"Position invalide : '{position}' (attendu : A1 à C3).")
        return LETTRES.index(position[0]), int(position[1]) - 1

    @staticmethod
    def nom_position(ligne: int, colonne: int) -> str:
        """Convertit (1, 1) en 'B2'."""
        Plateau._verifier_coordonnees(ligne, colonne)
        return f"{LETTRES[ligne]}{colonne + 1}"

    @staticmethod
    def _verifier_coordonnees(ligne: int, colonne: int) -> None:
        if not (0 <= ligne < TAILLE and 0 <= colonne < TAILLE):
            raise ValueError(f"Coordonnées hors du plateau : ({ligne}, {colonne}).")

    def obtenir_carte(self, ligne: int, colonne: int) -> Carte | None:
        """Renvoie la carte de la case ou None si elle est vide."""
        self._verifier_coordonnees(ligne, colonne)
        return self.cases[ligne][colonne]

    def case_libre(self, ligne: int, colonne: int) -> bool:
        """Vérifie si on peut poser une carte à cet endroit."""
        return self.obtenir_carte(ligne, colonne) is None

    def cases_libres(self) -> list[tuple[int, int]]:
        """Renvoie les coordonnées des cases vides."""
        return [(i, j) for i in range(TAILLE) for j in range(TAILLE) if self.cases[i][j] is None]

    def est_plein(self) -> bool:
        """Vérifie si les neuf cases sont occupées."""
        return not self.cases_libres()

    def compter(self, proprietaire: str) -> int:
        """Compte les cartes du joueur sur la grille."""
        return sum(
            1 for ligne in self.cases for carte in ligne if carte and carte.proprietaire == proprietaire
        )

    def poser_carte(self, carte: Carte, ligne: int, colonne: int) -> list[Carte]:
        """Pose la carte et renvoie les cartes qui ont changé de camp."""
        if carte.proprietaire is None:
            raise ValueError(f"La carte {carte.nom} n'a pas de propriétaire.")
        if not self.case_libre(ligne, colonne):
            raise ValueError(f"La case {self.nom_position(ligne, colonne)} est déjà occupée.")

        self.cases[ligne][colonne] = carte
        capturees = self.captures_possibles(carte, ligne, colonne)
        for voisine in capturees:
            voisine.proprietaire = carte.proprietaire
        return capturees

    def captures_possibles(self, carte: Carte, ligne: int, colonne: int) -> list[Carte]:
        """Liste les cartes adverses que cette pose permettrait de prendre."""
        capturees = []
        for dl, dc, mon_cote, son_cote in DIRECTIONS:
            i, j = ligne + dl, colonne + dc
            if not (0 <= i < TAILLE and 0 <= j < TAILLE):
                continue  # Le voisin est en dehors de la grille.
            voisine = self.cases[i][j]
            if voisine is None or voisine.proprietaire == carte.proprietaire:
                continue
            if getattr(carte, mon_cote) > getattr(voisine, son_cote):
                capturees.append(voisine)
        return capturees

    def __str__(self) -> str:
        """Affiche le plateau dans le terminal."""
        lignes = ["      1          2          3"]
        for i in range(TAILLE):
            ligne_txt = f"{LETTRES[i]}  "
            for j in range(TAILLE):
                carte = self.cases[i][j]
                if carte is None:
                    ligne_txt += "[  vide   ] "
                else:
                    initiale = (carte.proprietaire or "?")[0]
                    ligne_txt += f"[{initiale}:{carte.nom[:7]:<7}] "
            lignes.append(ligne_txt)
        return "\n".join(lignes)

    def __repr__(self) -> str:
        return f"Plateau(cartes={TAILLE * TAILLE - len(self.cases_libres())}/{TAILLE * TAILLE})"
