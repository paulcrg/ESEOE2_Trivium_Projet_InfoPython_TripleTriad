"""Recherche d'un coup sur une copie légère du plateau."""

import random
from time import perf_counter

from jeu.regles import VOISINS, resoudre


class Recherche:
    def __init__(self, partie):
        self.plateau = partie.plateau.copy()
        self.camps = partie.camps.copy()
        self.valeurs = partie.valeurs
        self.mains = [main.copy() for main in partie.mains]
        self.tour = partie.tour
        self.libres = [i for i, nom in enumerate(self.plateau) if nom is None]
        self.limite = None
        self.options = partie.options
        self.special = "identique" in self.options or "plus" in self.options
        if "cache" in self.options:
            self.estimer_main()

    def estimer_main(self) -> None:
        """En partie fermée, on simule une main plausible à partir des cartes visibles."""
        from jeu.carte import CATALOGUE_CARTES

        visibles = set(self.plateau) | set(self.mains[self.tour])
        candidates = [c for c in CATALOGUE_CARTES if c.nom not in visibles]
        nombre = len(self.mains[1 - self.tour])
        cartes = random.sample(candidates, nombre)
        self.mains[1 - self.tour] = [c.nom for c in cartes]
        self.valeurs = {nom: self.valeurs[nom] for nom in visibles if nom is not None}
        for c in cartes:
            self.valeurs[c.nom] = [c.haut, c.droite, c.bas, c.gauche]

    def captures(self, nom, case, camp):
        if self.special:
            return list(resoudre(self.plateau, self.camps, self.valeurs, nom, case, camp, self.options))
        attaque = self.valeurs[nom]
        prises = []
        for voisin, cote, oppose in VOISINS[case]:
            if self.camps[voisin] == 1 - camp:
                defense = self.valeurs[self.plateau[voisin]]
                if attaque[cote] > defense[oppose]:
                    prises.append(voisin)
        return prises

    def poser(self, nom, case, camp, prises):
        self.plateau[case] = nom
        self.camps[case] = camp
        for voisin in prises:
            self.camps[voisin] = camp

    def annuler(self, case, camp, prises):
        self.plateau[case] = None
        self.camps[case] = None
        for voisin in prises:
            self.camps[voisin] = 1 - camp

    def coups_tries(self, camp, libres):
        # Tester les grosses captures en premier facilite les coupures alpha-bêta.
        coups = []
        for case in libres:
            for nom in self.mains[camp]:
                prises = self.captures(nom, case, camp)
                coups.append((nom, case, prises))
        coups.sort(key=lambda coup: len(coup[2]), reverse=True)
        return coups

    def dernier_coup(self, camp, libres, score, beta):
        # Au dernier coup, compter les prises suffit.
        meilleur = -1
        choix = None
        for case in libres:
            for nom in self.mains[camp]:
                gain = len(self.captures(nom, case, camp))
                if gain > meilleur:
                    meilleur = gain
                    choix = (nom, case)
                if score + meilleur >= beta:
                    return score + meilleur, choix
        return score + meilleur, choix

    def deux_dernieres_cases(self, camp, libres, score, alpha, beta):
        # L'adversaire n'a plus qu'une carte et une case après notre pose.
        # On peut donc calculer sa réponse sans trier ni créer un autre tour.
        reponse = self.mains[1 - camp][0]
        meilleur = None
        for i, case in enumerate(libres):
            autre = libres[1 - i]
            for nom in self.mains[camp]:
                prises = self.captures(nom, case, camp)
                points = score + len(prises)
                if points <= alpha:
                    continue
                self.poser(nom, case, camp, prises)
                points -= len(self.captures(reponse, autre, 1 - camp))
                self.annuler(case, camp, prises)
                if points > alpha:
                    alpha = points
                    meilleur = (nom, case)
                    if alpha >= beta:
                        return alpha, meilleur
        return alpha, meilleur

    def minimax(self, camp, libres, profondeur, score, alpha, beta, coups=None):
        """Le score est toujours vu par le joueur qui va poser une carte."""
        if self.limite is not None and perf_counter() >= self.limite:
            raise TimeoutError

        if profondeur == 1:
            return self.dernier_coup(camp, libres, score, beta)

        if coups is None and len(libres) == 2 and len(self.mains[1 - camp]) == 1:
            return self.deux_dernieres_cases(camp, libres, score, alpha, beta)

        if coups is None:
            coups = self.coups_tries(camp, libres)
        meilleur_coup = None
        for nom, case, prises in coups:
            # La pose déplace une carte de la main au plateau. Seules les
            # captures changent le score, y compris au dernier tour.
            points = score + len(prises)
            # S'il ne reste qu'une réponse, l'adversaire ne peut que
            # réduire notre gain. Inutile de simuler un coup déjà moins bon.
            if profondeur == 2 and points <= alpha:
                continue

            self.poser(nom, case, camp, prises)
            main = self.mains[camp]
            index = main.index(nom)
            main.pop(index)
            restantes = [i for i in libres if i != case]
            try:
                # Changement de joueur, donc de signe et de bornes (Négamax).
                adverse, _ = self.minimax(1 - camp, restantes, profondeur - 1,
                                          -points, -beta, -alpha)
                points = -adverse
            finally:
                main.insert(index, nom)
                self.annuler(case, camp, prises)

            if points > alpha:
                alpha = points
                meilleur_coup = (nom, case)
            if alpha >= beta:
                break
        return alpha, meilleur_coup


def choisir_coup(partie, expert=False, budget=0.5):
    """Minimax regarde deux poses. Expert essaie ensuite quatre, six puis huit poses."""
    recherche = Recherche(partie)
    camp = recherche.tour
    libres = recherche.libres
    if not libres or not recherche.mains[camp]:
        raise ValueError("Aucun coup disponible.")

    if expert:
        coups = recherche.coups_tries(camp, libres)
    else:
        # Même départage aléatoire que l'ancien niveau Stratégique.
        coups = [(nom, case, recherche.captures(nom, case, camp))
                 for nom, case in partie.choix()]
        random.shuffle(coups)
    profondeur = min(2, len(libres))
    _, choix = recherche.minimax(camp, libres, profondeur, 0, -100, 100, coups)
    if not expert:
        return choix

    # On garde le dernier résultat complet si le calcul suivant prend trop de temps.
    recherche.limite = perf_counter() + budget
    while profondeur < len(libres):
        profondeur = min(profondeur + 2, len(libres))
        coups.sort(key=lambda coup: coup[:2] != choix)
        try:
            _, choix = recherche.minimax(camp, libres, profondeur, 0, -100, 100, coups)
        except TimeoutError:
            break
    return choix
