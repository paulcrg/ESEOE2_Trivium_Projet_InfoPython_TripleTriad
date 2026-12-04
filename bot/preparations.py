import json
import sqlite3
from contextlib import closing
from pathlib import Path

from bot.manche import Manche


BASE = Path(__file__).resolve().parents[1] / "trivium.sqlite3"


def initialiser():
    with closing(sqlite3.connect(BASE)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS preparations (
                serveur INTEGER NOT NULL,
                joueur INTEGER NOT NULL,
                adversaire INTEGER,
                ia TEXT,
                PRIMARY KEY (serveur, joueur),
                CHECK ((adversaire IS NULL) != (ia IS NULL))
            )
        """)


def _enregistrer(lignes):
    with closing(sqlite3.connect(BASE)) as db, db:
        db.executemany("""
            INSERT INTO preparations (serveur, joueur, adversaire, ia)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (serveur, joueur) DO UPDATE SET
                adversaire = excluded.adversaire, ia = excluded.ia
        """, lignes)


def enregistrer_duel(serveur, joueur, adversaire):
    # Les deux joueurs retrouvent le duel même si le bot redémarre.
    _enregistrer([
        (serveur, joueur, adversaire, None),
        (serveur, adversaire, joueur, None),
    ])


def enregistrer_ia(serveur, joueur, niveau):
    _enregistrer([(serveur, joueur, None, niveau)])


def retrouver(serveur, joueur):
    with closing(sqlite3.connect(BASE)) as db:
        return db.execute(
            "SELECT adversaire, ia FROM preparations WHERE serveur = ? AND joueur = ?",
            (serveur, joueur),
        ).fetchone()

def initialiser_parties():
    with closing(sqlite3.connect(BASE)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS parties (
                message INTEGER PRIMARY KEY, serveur INTEGER NOT NULL, salon INTEGER NOT NULL,
                premier INTEGER NOT NULL, second INTEGER NOT NULL, etat TEXT NOT NULL,
                coups INTEGER NOT NULL, origine INTEGER UNIQUE
            )
        """)


def creer_partie(message, serveur, salon, partie, origine=None):
    with closing(sqlite3.connect(BASE)) as db, db:
        db.execute("INSERT INTO parties VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (message, serveur, salon, *partie.joueurs, json.dumps(partie.sauvegarde()), partie.coups, origine))


def lire_partie(message):
    with closing(sqlite3.connect(BASE)) as db:
        ligne = db.execute("SELECT etat FROM parties WHERE message=?", (message,)).fetchone()
    return Manche.restaurer(json.loads(ligne[0])) if ligne else None


def modifier_partie(message, operation):
    # Relire sous verrou garantit qu'un double clic ne peut pas jouer deux tours.
    with closing(sqlite3.connect(BASE)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        ligne = db.execute("SELECT etat FROM parties WHERE message=?", (message,)).fetchone()
        if ligne is None:
            raise ValueError("Partie introuvable.")
        partie = Manche.restaurer(json.loads(ligne[0]))
        operation(partie)
        db.execute("UPDATE parties SET etat=?, coups=? WHERE message=?",
                   (json.dumps(partie.sauvegarde()), partie.coups, message))
    return partie


def parties_joueur(serveur, joueur):
    with closing(sqlite3.connect(BASE)) as db:
        return db.execute("""
            SELECT salon, message, premier, second, coups FROM parties
            WHERE serveur=? AND (premier=? OR second=?) ORDER BY (coups=9), message DESC
        """, (serveur, joueur, joueur)).fetchall()


def suite_revanche(message):
    with closing(sqlite3.connect(BASE)) as db:
        return db.execute("SELECT message FROM parties WHERE origine=?", (message,)).fetchone()
