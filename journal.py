"""Lecture des coups enregistrés dans MongoDB depuis le terminal."""

import argparse
from collections.abc import Iterator
from pathlib import Path

from dotenv import load_dotenv
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

from bot.preparations import collection
from jeu.regles import resume


def recentes(db: Collection, limite: int) -> Iterator[dict]:
    """Liste les dernières parties dans lesquelles une carte a été posée."""
    return iter(
        db.aggregate(
            [
                {"$match": {"dernier_coup": {"$exists": True}}},
                {"$sort": {"dernier_coup": -1, "_id": -1}},
                {"$limit": limite},
                {
                    "$project": {
                        "dernier_coup": 1,
                        "etat.niveau_ia": 1,
                        "total": {"$size": {"$ifNull": ["$journal", []]}},
                    }
                },
            ]
        )
    )


def afficher(db: Collection, partie: int | None = None) -> None:
    """Affiche les coups de la partie choisie ou de la dernière partie jouée."""
    if partie is None:
        derniere = next(recentes(db, 1), None)
        if derniere is None:
            print("Aucun coup enregistré.")
            return
        partie = derniere["_id"]
    doc = db.find_one({"_id": partie}, {"journal": 1, "etat.options": 1, "etat.niveau_ia": 1})
    if not doc or not doc.get("journal"):
        print("Aucun coup enregistré.")
        return
    etat = doc.get("etat", {})
    mode = etat.get("niveau_ia") or "Duel"
    print(f"Partie {partie}  |  {mode}  |  {resume(etat.get('options', []))}  |  heures UTC")
    for coup in doc["journal"]:
        camp = ("J1", "J2" if mode == "Duel" else "Bot")[coup["camp"]]
        if coup.get("source_ia"):
            camp += f" ({coup['source_ia']})"
        prises = ", ".join(coup["prises"]) or "aucune"
        grille = [coup["camps"].count(i) for i in (0, 1)]
        print(
            f"\n{coup['date_utc']:%Y-%m-%d %H:%M:%S}  M{coup['manche']} T{coup['tour']}/9  {camp}  "
            f"{coup['carte']} en {coup['position']}  |  prises {prises}  |  "
            f"grille {grille[0]}–{grille[1]}  |  total avec mains {coup['scores'][0]}–{coup['scores'][1]}"
        )
        for contact in coup["contacts"]:
            print("   ", contact)


if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser(description="Lire les coups de Trivium.")
    parser.add_argument("partie", type=int, nargs="?", help="Identifiant de la partie, sinon la dernière.")
    parser.add_argument("--liste", action="store_true", help="Voir les vingt parties les plus récentes.")
    args = parser.parse_args()
    try:
        if args.liste:
            for d in recentes(collection(), 20):
                print(
                    f"{d['dernier_coup']:%Y-%m-%d %H:%M:%S} UTC   {d['_id']}   "
                    f"{d.get('etat', {}).get('niveau_ia') or 'Duel'}   {d['total']} coups"
                )
        else:
            afficher(collection(), args.partie)
    except PyMongoError:
        parser.exit(1, "Journal indisponible. Vérifie MongoDB et ton fichier .env.\n")
