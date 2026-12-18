"""État sauvegardé des parties Discord."""
import random
from dataclasses import asdict, dataclass

from ia.minimax import choisir_coup
from ia.random import BotRandom
from jeu.carte import Carte
from jeu.partie import Partie
from jeu.plateau import DIRECTIONS, Plateau
from jeu.noms import ANCIENS_NOMS

INTERMEDIAIRE = BotRandom()
CASES = tuple(f"{ligne}{colonne}" for ligne in "ABC" for colonne in (1, 2, 3))
NOM_BOT = "Trivium Bot"
COTES = ("haut", "droite", "bas", "gauche")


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

    solo_prive: bool = False

    @classmethod
    def nouvelle(cls, premier, second, niveau_ia=""):
        partie = Partie(str(premier), str(second))
        jeux = [partie.mains[joueur] for joueur in partie.joueurs]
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
        if 0 in partie.joueurs:
            partie.dernier = "\n".join(
                ligne.replace("Trivium pose ", f"{NOM_BOT} pose ", 1)
                if ligne.startswith("Trivium pose ") else ligne
                for ligne in partie.dernier.split("\n")
            )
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
        return f"<@{identifiant}>" if identifiant else NOM_BOT

    def carte_du_camp(self, nom, camp):
        return Carte(nom, *self.valeurs[nom], proprietaire=str(camp))

    def plateau_de_jeu(self):
        # Une carte déjà posée reprend son camp actuel, même après une capture.
        plateau = Plateau()
        for case, nom in enumerate(self.plateau):
            if nom is not None:
                ligne, colonne = divmod(case, 3)
                plateau.cases[ligne][colonne] = self.carte_du_camp(nom, self.camps[case])
        return plateau

    def jouer(self, joueur, nom, case):
        camp = self.tour
        if self.coups == 9 or joueur != self.joueurs[camp]:
            raise ValueError("Ce tour est terminé ou c’est au tour de ton adversaire.")
        if nom not in self.mains[camp] or not 0 <= case < 9 or self.plateau[case] is not None:
            raise ValueError("Cette carte ou cette case est indisponible.")
        plateau = self.plateau_de_jeu()
        carte = self.carte_du_camp(nom, camp)
        ligne, colonne = divmod(case, 3)
        retournees = plateau.poser_carte(carte, ligne, colonne)
        self.mains[camp].remove(nom)
        self.plateau[case] = nom
        self.camps[case] = camp

        captures = []
        for dl, dc, cote, oppose in DIRECTIONS:
            l, c = ligne + dl, colonne + dc
            if 0 <= l < 3 and 0 <= c < 3:
                voisine = plateau.obtenir_carte(l, c)
                if voisine in retournees:
                    index = 3 * l + c
                    self.camps[index] = camp
                    attaque = getattr(carte, cote)
                    defense = getattr(voisine, oppose)
                    captures.append(f"{voisine.nom} en {CASES[index]} ({attaque} > {defense})")
        texte = f"{self.nom_joueur(camp)} pose **{nom}** en **{CASES[case]}**"
        return texte + (" et capture " + ", ".join(captures) if captures else " · aucune capture") + "."

    def choix(self):
        return [(nom, i) for nom in self.mains[self.tour]
                for i, carte in enumerate(self.plateau) if carte is None]

    def coup_ia(self):
        if self.niveau_ia == "Facile":
            main = self.mains[self.tour]
            libres = [i for i, nom in enumerate(self.plateau) if nom is None]
            if not main or not libres:
                raise ValueError("Aucun coup disponible.")
            # Même tirage uniforme que dans la liste de toutes les combinaisons.
            index, case = divmod(random.randrange(len(main) * len(libres)), len(libres))
            return main[index], libres[case]
        if self.niveau_ia in ("Intermédiaire", "Tactique"):
            camp = self.tour
            main = [self.carte_du_camp(nom, camp) for nom in self.mains[camp]]
            index, ligne, colonne = INTERMEDIAIRE.choisir_coup_coordonnees(self.plateau_de_jeu(), main)
            return main[index].nom, 3 * ligne + colonne
        if self.niveau_ia in ("Minimax", "Stratégique"):
            return choisir_coup(self)
        if self.niveau_ia == "Expert":
            return choisir_coup(self, expert=True)
        raise ValueError("Ce niveau d’IA n’est pas disponible.")

    def jouer_tour(self, joueur, nom, case):
        self.dernier = self.jouer(joueur, nom, case)
        if self.niveau_ia and self.coups < 9 and self.joueurs[self.tour] == 0:
            self.dernier += "\n" + self.jouer(0, *self.coup_ia())
