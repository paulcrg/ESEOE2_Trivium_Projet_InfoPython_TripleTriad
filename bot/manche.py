"""Règles classiques utilisées par Discord jusqu'au raccordement du moteur d'équipe."""
import random
from copy import deepcopy
from dataclasses import asdict, dataclass

from jeu.carte import Deck
from jeu.noms import ANCIENS_NOMS

CASES = tuple(f"{ligne}{colonne}" for ligne in "ABC" for colonne in (1, 2, 3))
COTES = ("haut", "droite", "bas", "gauche")
DIRECTIONS = ((-1, 0), (0, 1), (1, 0), (0, -1))


@dataclass
class Manche:
    joueurs: list[int]
    mains: list[list[str]]
    valeurs: dict[str, list[int]]
    plateau: list[str | None]
    camps: list[int | None]
    niveau_ia: str = ""
    dernier: str = ""
    demandeur_revanche: int | None = None

    pseudos: list[str] | None = None

    @classmethod
    def nouvelle(cls, premier, second, niveau_ia=""):
        jeux = [Deck.generer_main_equilibree(str(j)) for j in (premier, second)]
        valeurs = {c.nom: [getattr(c, cote) for cote in COTES] for main in jeux for c in main}
        return cls([premier, second], [[c.nom for c in main] for main in jeux],
                   valeurs, [None] * 9, [None] * 9, niveau_ia)

    @classmethod
    def restaurer(cls, etat):
        # Les noms servaient déjà de clés ; garder les valeurs tirées à l'origine.
        partie = cls(**etat)
        changements = {n: ANCIENS_NOMS[n] for n in partie.valeurs if n in ANCIENS_NOMS}
        if changements:
            partie.valeurs = {changements.get(n, n): valeurs for n, valeurs in partie.valeurs.items()}
            partie.mains = [[changements.get(n, n) for n in main] for main in partie.mains]
            partie.plateau = [changements.get(n, n) for n in partie.plateau]
            for ancien, nouveau in changements.items():
                partie.dernier = partie.dernier.replace(ancien, nouveau)
        return partie

    def sauvegarde(self):
        return asdict(self)

    @property
    def coups(self):
        return 9 - self.plateau.count(None)

    @property
    def tour(self):
        return self.coups % 2

    def score(self, camp):
        return self.camps.count(camp) + len(self.mains[camp])

    def nom_joueur(self, camp):
        identifiant = self.joueurs[camp]
        return f"<@{identifiant}>" if identifiant else "Trivium"

    def jouer(self, joueur, nom, case):
        camp = self.tour
        if self.coups == 9 or joueur != self.joueurs[camp]:
            raise ValueError("Ce tour est terminé ou c’est au tour de ton adversaire.")
        if nom not in self.mains[camp] or not 0 <= case < 9 or self.plateau[case] is not None:
            raise ValueError("Cette carte ou cette case est indisponible.")
        self.mains[camp].remove(nom)
        self.plateau[case] = nom
        self.camps[case] = camp
        ligne, colonne = divmod(case, 3)
        captures = []
        for cote, (dl, dc) in enumerate(DIRECTIONS):
            l, c = ligne + dl, colonne + dc
            if not (0 <= l < 3 and 0 <= c < 3):
                continue
            voisine = 3 * l + c
            if self.camps[voisine] != 1 - camp:
                continue
            attaque = self.valeurs[nom][cote]
            defense = self.valeurs[self.plateau[voisine]][(cote + 2) % 4]
            if attaque > defense:
                self.camps[voisine] = camp
                captures.append(f"{self.plateau[voisine]} en {CASES[voisine]} ({attaque} > {defense})")
        texte = f"{self.nom_joueur(camp)} pose **{nom}** en **{CASES[case]}**"
        return texte + (" et capture " + ", ".join(captures) if captures else " · aucune capture") + "."

    def choix(self):
        return [(nom, i) for nom in self.mains[self.tour]
                for i, carte in enumerate(self.plateau) if carte is None]

    def coup_ia(self):
        options = self.choix()
        if self.niveau_ia == "Facile":
            return random.choice(options)
        # Minimax à deux demi-coups, remplaçable par l'IA de Nils.
        def evaluation(option):
            simulation = deepcopy(self)
            simulation.jouer(0, *option)
            scores = []
            for reponse in simulation.choix():
                suite = deepcopy(simulation)
                suite.jouer(suite.joueurs[suite.tour], *reponse)
                scores.append(suite.score(1))
            return min(scores, default=simulation.score(1))
        random.shuffle(options)
        return max(options, key=evaluation)

    def jouer_tour(self, joueur, nom, case):
        self.dernier = self.jouer(joueur, nom, case)
        if self.niveau_ia and self.coups < 9 and self.joueurs[self.tour] == 0:
            self.dernier += "\n" + self.jouer(0, *self.coup_ia())
