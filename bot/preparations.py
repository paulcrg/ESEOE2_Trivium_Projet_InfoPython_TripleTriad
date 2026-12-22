"""Lecture et sauvegarde des parties dans MongoDB."""

import os
from collections.abc import Callable
from datetime import datetime, timezone
from functools import lru_cache

from pymongo import MongoClient
from pymongo.collection import Collection

from bot.manche import Manche

# Salon, message, deux joueurs puis nombre de coups.
LignePartie = tuple[int, int, int, int, int]


@lru_cache(maxsize=1)
def collection() -> Collection:
    """Ouvre la collection des parties et réutilise la connexion aux prochains appels."""
    client: MongoClient = MongoClient(
        os.getenv("MONGODB_URI") or "mongodb://127.0.0.1:27017",
        serverSelectionTimeoutMS=3500,
        timeoutMS=5000,
        tz_aware=True,
    )
    return client[os.getenv("MONGODB_DB") or "trivium"]["parties"]


def initialiser_parties() -> None:
    """Crée les index pour retrouver les parties et éviter deux revanches identiques."""
    parties = collection()
    parties.create_index([("serveur", 1), ("joueurs", 1), ("terminee", 1), ("_id", -1)])
    parties.create_index("origine", unique=True, sparse=True)
    parties.create_index([("dernier_coup", -1), ("_id", -1)])


def document(message: int, serveur: int, salon: int, partie: Manche, origine: int | None = None) -> dict:
    """Prépare le dictionnaire à enregistrer au début de la partie."""
    doc = dict(
        _id=message,
        serveur=serveur,
        salon=salon,
        joueurs=partie.joueurs,
        etat=partie.sauvegarde(),
        coups=partie.coups,
        terminee=partie.coups == 9,
        revision=0,
        journal=[],
    )
    if origine is not None:
        doc["origine"] = origine
    return doc


def creer_partie(message: int, serveur: int, salon: int, partie: Manche, origine: int | None = None) -> None:
    """Enregistre la nouvelle partie dans MongoDB."""
    collection().insert_one(document(message, serveur, salon, partie, origine))


def lire_partie(message: int) -> Manche | None:
    """Recharge la manche à partir du numéro du message Discord."""
    doc = collection().find_one({"_id": message}, {"etat": 1})
    return Manche.restaurer(doc["etat"]) if doc else None


def _modifier(message: int, operation: Callable[[Manche], None], coups: list[dict]) -> Manche:
    """Applique la modification si personne n’a joué entre la lecture et la sauvegarde."""
    parties = collection()
    avant = parties.find_one({"_id": message}, {"etat": 1, "revision": 1})
    if not avant:
        raise ValueError("Partie introuvable.")
    partie = Manche.restaurer(avant["etat"])
    operation(partie)
    champs: dict = dict(etat=partie.sauvegarde(), coups=partie.coups, terminee=partie.coups == 9)
    maj: dict = {"$set": champs, "$inc": {"revision": 1}}
    if coups:
        date = datetime.now(timezone.utc)
        for coup in coups:
            coup["date_utc"] = date
        champs["dernier_coup"] = date
        maj["$push"] = {"journal": {"$each": coups}}
    # Une révision différente signifie qu’une autre modification a déjà été enregistrée.
    resultat = parties.update_one({"_id": message, "revision": avant["revision"]}, maj)
    if not resultat.matched_count:
        raise ValueError("La partie a changé entre-temps.")
    return partie


def jouer_tour(
    message: int,
    tour: int,
    joueur: int,
    nom: str,
    case: int,
    etapes: list[Manche] | None = None,
    avant_ia: Callable[[Manche], None] | None = None,
) -> Manche:
    """Enregistre ensemble le coup du joueur et la réponse éventuelle du bot."""
    coups: list[dict] = []
    images: list[Manche] = []

    def jouer(partie: Manche) -> None:
        if partie.version != tour:
            raise ValueError("Ce choix appartient à un ancien tour.")
        partie.jouer_tour(joueur, nom, case, coups, images if etapes is not None else None, avant_ia)

    partie = _modifier(message, jouer, coups)
    if etapes is not None:
        etapes.extend(images)
    return partie


def modifier_partie(message: int, operation: Callable[[Manche], None]) -> Manche:
    """Modifie la partie sans ajouter de coup au journal."""
    return _modifier(message, operation, [])


def parties_joueur(serveur: int, joueur: int) -> list[LignePartie]:
    """Liste les parties du joueur sur ce serveur en commençant par celles en cours."""
    lignes = (
        collection()
        .find({"serveur": serveur, "joueurs": joueur}, {"salon": 1, "joueurs": 1, "coups": 1})
        .sort([("terminee", 1), ("_id", -1)])
    )
    return [(d["salon"], d["_id"], d["joueurs"][0], d["joueurs"][1], d["coups"]) for d in lignes]


def suite_revanche(message: int) -> tuple[int] | None:
    """Cherche le message de la revanche si elle existe."""
    suite = collection().find_one({"origine": message}, {"_id": 1})
    return (suite["_id"],) if suite else None
