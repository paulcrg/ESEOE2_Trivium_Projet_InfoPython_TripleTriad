"""Une partie et son journal dans un même document MongoDB."""
import os
from datetime import datetime, timezone
from functools import lru_cache

from pymongo import MongoClient

from bot.manche import Manche


@lru_cache(maxsize=1)
def collection():
    client = MongoClient(os.getenv("MONGODB_URI") or "mongodb://127.0.0.1:27017",
                         serverSelectionTimeoutMS=3500, timeoutMS=5000, tz_aware=True)
    return client[os.getenv("MONGODB_DB") or "trivium"]["parties"]


def initialiser_parties():
    parties = collection()
    parties.create_index([("serveur", 1), ("joueurs", 1), ("terminee", 1), ("_id", -1)])
    parties.create_index("origine", unique=True, sparse=True)
    parties.create_index([("dernier_coup", -1), ("_id", -1)])


def document(message, serveur, salon, partie, origine=None):
    doc = dict(_id=message, serveur=serveur, salon=salon, joueurs=partie.joueurs,
               etat=partie.sauvegarde(), coups=partie.coups, terminee=partie.coups == 9,
               revision=0, journal=[])
    if origine is not None:
        doc["origine"] = origine
    return doc


def creer_partie(message, serveur, salon, partie, origine=None):
    collection().insert_one(document(message, serveur, salon, partie, origine))


def lire_partie(message):
    doc = collection().find_one({"_id": message}, {"etat": 1})
    return Manche.restaurer(doc["etat"]) if doc else None


def _modifier(message, operation, coups):
    parties = collection()
    avant = parties.find_one({"_id": message}, {"etat": 1, "revision": 1})
    if not avant:
        raise ValueError("Partie introuvable.")
    partie = Manche.restaurer(avant["etat"])
    operation(partie)
    champs = dict(etat=partie.sauvegarde(), coups=partie.coups, terminee=partie.coups == 9)
    maj = {"$set": champs, "$inc": {"revision": 1}}
    if coups:
        date = datetime.now(timezone.utc)
        for coup in coups:
            coup["date_utc"] = date
        champs["dernier_coup"] = date
        maj["$push"] = {"journal": {"$each": coups}}
    # Une seule écriture conditionnelle, même quand l'IA joue aussi.
    resultat = parties.update_one({"_id": message, "revision": avant["revision"]}, maj)
    if not resultat.matched_count:
        raise ValueError("La partie a changé entre-temps.")
    return partie


def jouer_tour(message: int, tour: int, joueur: int, nom: str, case: int,
               etapes: list[Manche] | None = None, avant_ia=None) -> Manche:
    coups, images = [], []

    def jouer(partie):
        if partie.version != tour:
            raise ValueError("Ce choix appartient à un ancien tour.")
        partie.jouer_tour(joueur, nom, case, coups, images if etapes is not None else None, avant_ia)

    partie = _modifier(message, jouer, coups)
    if etapes is not None:
        etapes.extend(images)
    return partie


def modifier_partie(message, operation):
    return _modifier(message, operation, [])


def parties_joueur(serveur, joueur):
    lignes = collection().find({"serveur": serveur, "joueurs": joueur},
                               {"salon": 1, "joueurs": 1, "coups": 1}).sort(
                                   [("terminee", 1), ("_id", -1)])
    return [(d["salon"], d["_id"], *d["joueurs"], d["coups"]) for d in lignes]


def suite_revanche(message):
    suite = collection().find_one({"origine": message}, {"_id": 1})
    return (suite["_id"],) if suite else None
