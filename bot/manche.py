"""Déroulement et sauvegarde des parties sur Discord."""

import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field

from ia.llm import BotLLM, GroqIndisponible
from ia.minimax import choisir_coup
from ia.random import BotRandom
from jeu.carte import Carte
from jeu.noms import ANCIENS_NOMS
from jeu.partie import Partie
from jeu.plateau import Plateau
from jeu.regles import CASES, COTES, resoudre

INTERMEDIAIRE = BotRandom()
NOM_BOT = "Trivium Bot"


@dataclass
class Manche:
    """
    Objet contenant les informations à sauvegarder pour reprendre une partie sur Discord

    Attributs : joueurs -> list[int]
                mains -> list[list[str]]
                valeurs -> dict[str, list[int]]
                plateau -> list[str | None]
                camps -> list[int | None]
                niveau_ia -> str
                dernier -> str
                demandeur_revanche -> int | None
                pseudos -> list[str] | None
                solo_prive -> bool
                options -> list[str]
                numero -> int
                derniere_case -> int | None
                retournees -> list[int]
                source_ia -> str
    """

    # Les camps sont numérotés 0 et 1. Dans la liste des joueurs, l’identifiant 0 désigne le bot.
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
    options: list[str] = field(default_factory=list)
    numero: int = 1
    derniere_case: int | None = None
    retournees: list[int] = field(default_factory=list)
    source_ia: str = ""

    @property
    def version(self) -> int:
        """Compte les poses depuis le début de la partie, même après un 5–5."""
        return (self.numero - 1) * 9 + self.coups

    @classmethod
    def nouvelle(
        cls, premier: int, second: int, niveau_ia: str = "", options: Sequence[str] = ()
    ) -> "Manche":
        """Distribue cinq cartes par joueur et crée une grille vide."""
        partie = Partie(str(premier), str(second))
        jeux = [partie.mains[joueur] for joueur in partie.joueurs]
        valeurs = {c.nom: [getattr(c, cote) for cote in COTES] for main in jeux for c in main}
        return cls(
            [premier, second],
            [[c.nom for c in main] for main in jeux],
            valeurs,
            [None] * 9,
            [None] * 9,
            niveau_ia,
            options=list(options),
        )

    @classmethod
    def restaurer(cls, etat: dict) -> "Manche":
        """Recrée la manche à partir des informations enregistrées dans MongoDB."""
        # Les anciens plats gardent leurs valeurs, même si leur nom a changé.
        partie = cls(**etat)
        partie.options = [opt for opt in partie.options if opt != "detail"]
        changements = {n: ANCIENS_NOMS[n] for n in partie.valeurs if n in ANCIENS_NOMS}
        if changements:
            partie.valeurs = {changements.get(n, n): valeurs for n, valeurs in partie.valeurs.items()}
            partie.mains = [[changements.get(n, n) for n in main] for main in partie.mains]
            partie.plateau = [changements.get(n, n) if n is not None else None for n in partie.plateau]
            for ancien, nouveau in changements.items():
                partie.dernier = partie.dernier.replace(ancien, nouveau)
        if 0 in partie.joueurs:
            partie.dernier = "\n".join(
                ligne.replace("Trivium pose ", f"{NOM_BOT} pose ", 1)
                if ligne.startswith("Trivium pose ")
                else ligne
                for ligne in partie.dernier.split("\n")
            )
        return partie

    def sauvegarde(self) -> dict:
        """Regroupe les informations de la manche dans un dictionnaire."""
        return asdict(self)

    @property
    def coups(self) -> int:
        """Compte les cartes posées depuis le début de la manche."""
        return 9 - self.plateau.count(None)

    @property
    def tour(self) -> int:
        """Renvoie 0 si le premier joueur doit jouer et 1 sinon."""
        return self.coups % 2

    def score(self, camp: int) -> int:
        """Additionne les cartes en main et celles contrôlées sur le plateau."""
        return self.camps.count(camp) + len(self.mains[camp])

    def nom_joueur(self, camp: int) -> str:
        """Renvoie la mention Discord du joueur ou le nom du bot."""
        identifiant = self.joueurs[camp]
        return f"<@{identifiant}>" if identifiant else NOM_BOT

    def carte_du_camp(self, nom: str, camp: int) -> Carte:
        """Recrée une carte à partir de son nom, de ses valeurs et de son camp."""
        haut, droite, bas, gauche = self.valeurs[nom]
        return Carte(nom, haut, droite, bas, gauche, proprietaire=str(camp))

    def camp_de(self, case: int) -> int:
        """Donne le camp de la carte posée sur cette case."""
        camp = self.camps[case]
        if camp is None:
            raise ValueError("Cette case est vide.")
        return camp

    def plateau_de_jeu(self) -> Plateau:
        """Transforme la liste des neuf cases en plateau pour les IA."""
        # Après une capture, la carte appartient à son nouveau camp.
        plateau = Plateau()
        for case, nom in enumerate(self.plateau):
            if nom is not None:
                ligne, colonne = divmod(case, 3)
                plateau.cases[ligne][colonne] = self.carte_du_camp(nom, self.camp_de(case))
        return plateau

    def jouer(self, joueur: int, nom: str, case: int, journal: list[dict] | None = None) -> str:
        """Vérifie le coup, pose la carte et met à jour les captures."""
        camp = self.tour
        if self.coups == 9 or joueur != self.joueurs[camp]:
            raise ValueError("Ce tour est terminé ou c’est au tour de ton adversaire.")
        if nom not in self.mains[camp] or not 0 <= case < 9 or self.plateau[case] is not None:
            raise ValueError("Cette carte ou cette case est indisponible.")
        contacts: list[str] = []
        prises = resoudre(self.plateau, self.camps, self.valeurs, nom, case, camp, self.options, contacts)
        self.mains[camp].remove(nom)
        self.plateau[case] = nom
        self.camps[case] = camp
        self.derniere_case = case
        self.retournees = list(prises)
        captures = []
        for index, motif in prises.items():
            self.camps[index] = camp
            captures.append(f"{self.plateau[index]} en {CASES[index]} ({motif})")

        if journal is not None:
            journal.append(
                dict(
                    manche=self.numero,
                    tour=self.coups,
                    camp=camp,
                    carte=nom,
                    position=CASES[case],
                    contacts=contacts,
                    valeurs=self.valeurs[nom],
                    prises=[CASES[i] for i in prises],
                    scores=[self.score(0), self.score(1)],
                    plateau=self.plateau.copy(),
                    camps=self.camps.copy(),
                )
            )
        texte = f"{self.nom_joueur(camp)} pose **{nom}** en **{CASES[case]}**"
        return texte + (" et capture " + ", ".join(captures) if captures else " · aucune capture") + "."

    def choix(self) -> list[tuple[str, int]]:
        """Associe chaque carte de la main à chaque case libre."""
        return [
            (nom, i) for nom in self.mains[self.tour] for i, carte in enumerate(self.plateau) if carte is None
        ]

    def coup_intermediaire(self) -> tuple[str, int]:
        """Choisit au hasard parmi les coups qui prennent le plus de cartes."""
        camp = self.tour
        if "identique" in self.options or "plus" in self.options:
            # Les prises des combos comptent aussi dans le choix du coup.
            def gain(coup: tuple[str, int]) -> int:
                nom, case = coup
                prises = resoudre(self.plateau, self.camps, self.valeurs, nom, case, camp, self.options)
                return len(prises)

            coups = self.choix()
            random.shuffle(coups)
            return max(coups, key=gain)

        main = [self.carte_du_camp(nom, camp) for nom in self.mains[camp]]
        index, ligne, colonne = INTERMEDIAIRE.choisir_coup_coordonnees(self.plateau_de_jeu(), main)
        return main[index].nom, 3 * ligne + colonne

    def coup_groq(self) -> tuple[str, int]:
        """Demande un coup à Groq et mémorise le nom du bot qui a joué."""
        camp = self.tour
        main = [self.carte_du_camp(nom, camp) for nom in self.mains[camp]]
        adverse = []
        if "open" in self.options:
            adverse = [self.carte_du_camp(nom, 1 - camp) for nom in self.mains[1 - camp]]
        try:
            index, position = BotLLM().demander_coup(self.plateau_de_jeu(), main, self.options, adverse)
        except GroqIndisponible as erreur:
            logging.warning("Groq indisponible (%s), coup Intermédiaire.", erreur)
            self.source_ia = "Intermédiaire"
            return self.coup_intermediaire()
        self.source_ia = "Groq"
        return main[index].nom, CASES.index(position)

    def coup_ia(self) -> tuple[str, int]:
        """Renvoie le plat et la case choisis par le bot."""
        if self.coups == 9 or not self.mains[self.tour]:
            raise ValueError("Aucun coup disponible.")
        if self.niveau_ia == "Facile":
            return random.choice(self.choix())
        if self.niveau_ia == "Groq":
            return self.coup_groq()
        # Tactique et Stratégique sont les noms utilisés dans les anciennes parties.
        if self.niveau_ia in ("Intermédiaire", "Tactique"):
            return self.coup_intermediaire()
        if self.niveau_ia in ("Minimax", "Stratégique"):
            return choisir_coup(self)
        if self.niveau_ia == "Expert":
            return choisir_coup(self, expert=True)
        raise ValueError("Ce niveau d’IA n’est pas disponible.")

    def departager(self) -> None:
        """Après un 5–5, chacun récupère les cinq cartes qu’il contrôle."""
        if self.coups != 9 or self.score(0) != 5:
            raise ValueError("Il faut une égalité en fin de manche.")
        for case, nom in enumerate(self.plateau):
            if nom is not None:
                self.mains[self.camp_de(case)].append(nom)
        self.plateau = [None] * 9
        self.camps = [None] * 9
        self.derniere_case = None
        self.retournees = []
        self.numero += 1
        self.dernier += f"\n**5–5 · Mort subite** · Manche {self.numero} avec les cartes contrôlées."

    def jouer_tour(
        self,
        joueur: int,
        nom: str,
        case: int,
        journal: list[dict] | None = None,
        etapes: list["Manche"] | None = None,
        avant_ia: Callable[["Manche"], None] | None = None,
    ) -> None:
        """Joue le coup du joueur puis celui du bot si la partie est en solo."""
        self.source_ia = ""
        self.dernier = self.jouer(joueur, nom, case, journal)
        if self.niveau_ia and self.coups < 9 and self.joueurs[self.tour] == 0:
            if avant_ia is not None:
                avant_ia(Manche.restaurer(self.sauvegarde()))
            elif etapes is not None:
                etapes.append(Manche.restaurer(self.sauvegarde()))
            self.dernier += "\n" + self.jouer(0, *self.coup_ia(), journal)
            if journal is not None and self.source_ia:
                journal[-1]["source_ia"] = self.source_ia
        if self.coups == 9 and self.score(0) == 5 and "mort" in self.options:
            if etapes is not None and self.niveau_ia:
                etapes.append(Manche.restaurer(self.sauvegarde()))
            self.departager()
