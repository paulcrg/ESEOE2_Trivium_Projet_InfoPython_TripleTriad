"""Lecture locale du journal SQLite. Aucune commande Discord n'y donne accès."""

import argparse
import json
import sqlite3
from contextlib import closing

from bot.preparations import BASE


def afficher(db: sqlite3.Connection, partie: int | None = None) -> None:
    if partie is None:
        ligne = db.execute("SELECT message FROM journal_coups ORDER BY rowid DESC LIMIT 1").fetchone()
        if not ligne:
            print("Aucun coup enregistré.")
            return
        partie = ligne[0]

    rows = db.execute("""
        SELECT date_utc, mode, regles, detail FROM journal_coups
        WHERE message=? ORDER BY manche, tour
    """, (partie,))
    trouve = False
    for date, mode, regles, detail in rows:
        if not trouve:
            print(f"Partie {partie}  |  {mode}  |  {regles}  |  heures UTC")
            trouve = True
        coup = json.loads(detail)
        camp = ("J1", "J2" if mode == "Duel" else "Bot")[coup["camp"]]
        prises = ", ".join(coup["prises"]) or "aucune"
        print(f"\n{date}  M{coup['manche']} T{coup['tour']}/9  {camp}  "
              f"{coup['carte']} en {coup['position']}  |  prises {prises}  |  "
              f"score {coup['scores'][0]}–{coup['scores'][1]}")
        for contact in coup["contacts"]:
            print("   ", contact)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lire les coups de Trivium sur cet ordinateur.")
    parser.add_argument("partie", type=int, nargs="?", help="Identifiant de la partie, sinon la dernière.")
    parser.add_argument("--liste", action="store_true", help="Voir les vingt parties les plus récentes.")
    args = parser.parse_args()
    if not BASE.exists():
        parser.exit(message="Lance d’abord le bot pour créer sa base.\n")
    with closing(sqlite3.connect(BASE.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='journal_coups'").fetchone():
            parser.exit(message="Démarre la nouvelle version du bot pour activer le journal.\n")
        if args.liste:
            for reference, mode, date, total in db.execute("""
                    SELECT message, mode, MAX(date_utc), COUNT(*) FROM journal_coups
                    GROUP BY message ORDER BY MAX(rowid) DESC LIMIT 20"""):
                print(f"{date} UTC   {reference}   {mode}   {total} coups")
        else:
            afficher(db, args.partie)
