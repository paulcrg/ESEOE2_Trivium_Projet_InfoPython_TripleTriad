"""Recherche des plats et anciens noms utilisés dans les sauvegardes."""

import re
import unicodedata

ANCIENS_NOMS = {
    "Hot-Dog": "Hot-dog",
    "Croque-Monsieur": "Croque-monsieur gratiné",
    "Quiche Lorraine": "Quiche lorraine",
    "Pizza 4 fromages": "Pizza aux quatre fromages",
    "Tacos 3 viandes": "Tacos aux trois viandes",
    "pâtes Carbonara": "Pâtes à la carbonara",
    "Hachis Parmentier": "Hachis parmentier",
    "Pot au feu": "Pot-au-feu",
    "Mondor": "Mont d’Or",
    "Bœuf Bourguignon": "Bœuf bourguignon",
    "Vol au vent": "Vol-au-vent",
    "Fondue Savoyarde": "Fondue savoyarde",
}


def cle_nom(nom: str) -> str:
    """Enlève les accents et la ponctuation pour comparer deux noms de plats."""
    texte = unicodedata.normalize("NFKD", nom.casefold().replace("œ", "oe"))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", texte))
