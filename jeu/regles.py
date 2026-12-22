"""Calcul des captures, des règles spéciales et des combos."""

from collections import Counter
from collections.abc import Collection

from jeu.plateau import DIRECTIONS

CASES = tuple(f"{ligne}{colonne}" for ligne in "ABC" for colonne in (1, 2, 3))
COTES = ("haut", "droite", "bas", "gauche")
LIBELLES = {
    "cache": "Classique",
    "open": "Open",
    "identique": "Identique",
    "plus": "Plus",
    "mort": "Mort subite",
}


def resume(options: Collection[str]) -> str:
    """Donne le nom des règles choisies pour la partie."""
    return " · ".join(label for cle, label in LIBELLES.items() if cle in options) or "Classique"


def voisins(case: int) -> list[tuple[int, int, int]]:
    """Renvoie les cases voisines et les deux côtés à comparer pour chacune."""
    ligne, colonne = divmod(case, 3)
    # Les côtés sont rangés dans le sens horaire. Deux indices de plus donnent le côté opposé.
    resultat = []
    for cote, (dl, dc, _, _) in enumerate(DIRECTIONS):
        i, j = ligne + dl, colonne + dc
        if 0 <= i < 3 and 0 <= j < 3:
            resultat.append((3 * i + j, cote, (cote + 2) % 4))
    return resultat


VOISINS = [voisins(case) for case in range(9)]


def resoudre(
    plateau: list[str | None],
    camps: list[int | None],
    valeurs: dict[str, list[int]],
    nom: str,
    case: int,
    camp: int,
    options: Collection[str],
    detail: list[str] | None = None,
) -> dict[int, str]:
    """Renvoie les cases capturées et la raison de chaque prise, sans modifier la grille."""
    # Une carte alliée peut aussi servir à former une paire.
    contacts = []
    for voisin, cote, oppose in VOISINS[case]:
        cible = plateau[voisin]
        if cible is not None:
            contacts.append((voisin, valeurs[nom][cote], valeurs[cible][oppose]))

    identique = "identique" in options and sum(a == b for _, a, b in contacts) >= 2
    sommes = Counter(a + b for _, a, b in contacts) if "plus" in options else {}
    prises = {}
    file_combo = []
    for voisin, attaque, defense in contacts:
        signe = ">" if attaque > defense else "=" if attaque == defense else "<"
        comparaison = f"{attaque} {signe} {defense}"
        motifs = []
        if camps[voisin] == camp:
            bilan = "alliée"
        else:
            if identique and attaque == defense:
                motifs.append(f"Identique {comparaison}")
            if sommes.get(attaque + defense, 0) >= 2:
                motifs.append(f"Plus {attaque} + {defense} = {attaque + defense}")
            if motifs:
                file_combo.append(voisin)
            elif attaque > defense:
                motifs.append(comparaison)
            if motifs:
                prises[voisin] = " / ".join(motifs)
            bilan = prises.get(voisin, "défendue")
            if bilan == comparaison:
                bilan = "prise"
        if detail is not None:
            detail.append(f"{CASES[voisin]} {plateau[voisin]} ({comparaison}) · {bilan}")

    # Seules les prises Identique et Plus peuvent démarrer un combo.
    while file_combo:
        source = file_combo.pop()
        depart = plateau[source]
        assert depart is not None  # Une prise concerne forcément une case occupée.
        for voisin, cote, oppose in VOISINS[source]:
            cible = plateau[voisin]
            if cible is None or voisin in prises or camps[voisin] != 1 - camp:
                continue
            a = valeurs[depart][cote]
            b = valeurs[cible][oppose]
            if a > b:
                prises[voisin] = f"Combo depuis {CASES[source]} · {a} > {b}"
                file_combo.append(voisin)
                if detail is not None:
                    detail.append(f"{CASES[voisin]} {plateau[voisin]} · {prises[voisin]}")
    return prises
