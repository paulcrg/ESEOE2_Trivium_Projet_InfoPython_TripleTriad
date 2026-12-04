
#Je vous ai pas enlevé les notations la famille no problem c'est cadeau
#tsais le gars qui rajoute un commit un vendredi soir à 21h pour larp alors qu'il est sous thé matcha

from jeu.carte import Carte

TAILLE = 3
LETTRES = "ABC"  # A, B, C = lignes (de haut en bas) ; 1, 2, 3 = colonnes (de gauche à droite)

# Pour chaque direction : (décalage ligne, décalage colonne, côté de MA carte, côté de la carte VOISINE)
# Exemple : le voisin du dessus (-1, 0) est comparé avec mon "haut" contre son "bas".
DIRECTIONS = (
    (-1, 0, "haut", "bas"),
    (0, 1, "droite", "gauche"),
    (1, 0, "bas", "haut"),
    (0, -1, "gauche", "droite"),
)


class Plateau:
    """
    Plateau 3x3 de Triple Triad.

    Chaque case contient soit None (case libre), soit une Carte.
    Le camp d'une carte est donné par carte.proprietaire.
    """

    def __init__(self):
        self.cases: list[list[Carte | None]] = [[None] * TAILLE for _ in range(TAILLE)]

    # ---------- Outils de position ----------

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
        return f"{LETTRES[ligne]}{colonne + 1}"

    @staticmethod
    def _verifier_coordonnees(ligne: int, colonne: int):
        if not (0 <= ligne < TAILLE and 0 <= colonne < TAILLE):
            raise ValueError(f"Coordonnées hors du plateau : ({ligne}, {colonne}).")

    # ---------- État du plateau ----------

    def obtenir_carte(self, ligne: int, colonne: int) -> Carte | None:
        self._verifier_coordonnees(ligne, colonne)
        return self.cases[ligne][colonne]

    def case_libre(self, ligne: int, colonne: int) -> bool:
        return self.obtenir_carte(ligne, colonne) is None

    def cases_libres(self) -> list[tuple[int, int]]:
        """Liste des (ligne, colonne) encore vides (utile pour l'IA plus tard)."""
        return [(l, c) for l in range(TAILLE) for c in range(TAILLE) if self.cases[l][c] is None]

    def est_plein(self) -> bool:
        return not self.cases_libres()

    def compter(self, proprietaire: str) -> int:
        """Nombre de cartes de ce joueur actuellement sur le plateau."""
        return sum(1 for ligne in self.cases for carte in ligne if carte and carte.proprietaire == proprietaire)

    # ---------- Jouer un coup ----------

    def poser_carte(self, carte: Carte, ligne: int, colonne: int) -> list[Carte]:
        """
        Pose la carte sur la case (ligne, colonne) et applique les captures.
        Retourne la liste des cartes adverses capturées pendant ce coup.
        Lève ValueError si le coup est impossible.
        """
        self._verifier_coordonnees(ligne, colonne)
        if carte.proprietaire is None:
            raise ValueError(f"La carte {carte.nom} n'a pas de propriétaire.")
        if not self.case_libre(ligne, colonne):
            raise ValueError(f"La case {self.nom_position(ligne, colonne)} est déjà occupée.")

        self.cases[ligne][colonne] = carte
        return self._capturer(carte, ligne, colonne)

    def _capturer(self, carte: Carte, ligne: int, colonne: int) -> list[Carte]:
        """
        Règle de base : pour chaque voisin ADVERSE, si mon côté est STRICTEMENT
        plus grand que le côté en face, la carte voisine change de camp.
        (Une égalité ou un côté plus faible ne change rien.)
        """
        capturees = []
        for dl, dc, mon_cote, son_cote in DIRECTIONS:
            l, c = ligne + dl, colonne + dc
            if not (0 <= l < TAILLE and 0 <= c < TAILLE):
                continue  # on est au bord du plateau, pas de voisin
            voisine = self.cases[l][c]
            if voisine is None or voisine.proprietaire == carte.proprietaire:
                continue
            if getattr(carte, mon_cote) > getattr(voisine, son_cote):
                voisine.proprietaire = carte.proprietaire
                capturees.append(voisine)
        return capturees

    # ---------- Affichage ----------

    def __str__(self) -> str:
        """Affichage texte du plateau (pour la console ou un message Discord)."""
        lignes = ["      1          2          3"]
        for l in range(TAILLE):
            ligne_txt = f"{LETTRES[l]}  "
            for c in range(TAILLE):
                carte = self.cases[l][c]
                if carte is None:
                    ligne_txt += "[  vide   ] "
                else:
                    initiale = carte.proprietaire[0]  # J = Joueur, I = IA
                    ligne_txt += f"[{initiale}:{carte.nom[:7]:<7}] "
            lignes.append(ligne_txt)
        return "\n".join(lignes)

    def __repr__(self) -> str:
        return f"Plateau(cartes={TAILLE * TAILLE - len(self.cases_libres())}/{TAILLE * TAILLE})"
