"""Joueur Groq. Le réseau est appelé depuis le thread de calcul de la manche."""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Collection, Sequence
from functools import lru_cache
from threading import BoundedSemaphore
from time import monotonic

from groq import APIError, Groq, RateLimitError

from ia.random import BotRandom
from jeu.carte import Carte
from jeu.plateau import Plateau
from jeu.regles import resume

MODELE = "openai/gpt-oss-20b"
DELAI_GROQ = 4.0
# Laisser des threads disponibles pour les images, MongoDB et les autres joueurs.
_places = BoundedSemaphore(3)
_reprise = 0.0
logger = logging.getLogger(__name__)


class GroqIndisponible(Exception):
    """Motif court, sans contenu de requête, réponse ou secret."""


def cle_configuree() -> bool:
    return bool(os.getenv("GROQ_API_KEY", "").strip())


@lru_cache(maxsize=1)
def _client(cle: str) -> Groq:
    # Le client HTTP synchrone partage ses connexions entre les tours.
    return Groq(api_key=cle, timeout=DELAI_GROQ, max_retries=0)


def _valeurs(carte: Carte) -> str:
    return f"{carte.haut},{carte.droite},{carte.bas},{carte.gauche}"


def _format_coup(taille: int, libres: list[str]) -> dict:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "coup", "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "index_carte": {"type": "integer", "enum": list(range(taille))},
                    "position": {"type": "string", "enum": libres},
                },
                "required": ["index_carte", "position"],
                "additionalProperties": False,
            },
        },
    }


class BotLLM:
    """IA pilotée par un LLM via l'API Groq."""

    def __init__(self, modele: str | None = None):
        self.modele = modele or os.getenv("GROQ_MODEL", "").strip() or MODELE

    def _expliquer_regles(self, options: Collection[str]) -> str:
        regles = [
            "Compare chaque côté au côté opposé du voisin. Capture chaque ennemi strictement plus faible."
        ]
        if "identique" in options:
            regles.append("Identique : au moins deux contacts égaux capturent les ennemis concernés.")
        if "plus" in options:
            regles.append("Plus : au moins deux contacts de même somme capturent les ennemis concernés.")
        if "identique" in options or "plus" in options:
            regles.append("Les alliés comptent pour les paires. Ces prises spéciales enchaînent des prises normales.")
        if "mort" in options:
            regles.append("À 5-5, rejoue avec les cartes que tu contrôles.")
        return " ".join(regles)

    def _construire_prompt(self, plateau: Plateau, main: list[Carte], options: Collection[str],
                           main_adverse: Sequence[Carte] = ()) -> str:
        # Ni noms ni identifiants. Les propriétaires deviennent « toi » ou « adv ».
        lignes = [
            f"Triple Triad 3x3, lignes ABC de haut en bas, colonnes 123 de gauche à droite. {resume(options)}.",
            "Valeurs dans l'ordre haut,droite,bas,gauche. Maximise tes cartes contrôlées (main comprise) "
            "après 9 poses. Protège tes côtés faibles.",
            self._expliquer_regles(options),
            "Plateau :",
        ]
        for l, ligne in enumerate(plateau.cases):
            for c, carte in enumerate(ligne):
                if carte is not None:
                    camp = "toi" if carte.proprietaire == main[0].proprietaire else "adv"
                    lignes.append(f"{Plateau.nom_position(l, c)} {camp} {_valeurs(carte)}")
        lignes.append("Cases libres : " + " ".join(Plateau.nom_position(*p) for p in plateau.cases_libres()))
        lignes.append("Ta main par index :")
        lignes.extend(f"{i} : {_valeurs(carte)}" for i, carte in enumerate(main))
        if "open" in options:
            lignes.append("Main adverse : " + " / ".join(map(_valeurs, main_adverse)))
        lignes.append("Renvoie uniquement un objet JSON avec index_carte (entier) et position (case libre).")
        return "\n".join(lignes)

    def demander_coup(self, plateau: Plateau, main: list[Carte], options: Collection[str] = (),
                      main_adverse: Sequence[Carte] = ()) -> tuple[int, str]:
        """Un seul appel. Signale tout échec pour laisser le moteur choisir le secours."""
        global _reprise
        libres = [Plateau.nom_position(*p) for p in plateau.cases_libres()]
        if not main or not libres:
            raise ValueError("Aucun coup disponible.")
        cle = os.getenv("GROQ_API_KEY", "").strip()
        if not cle:
            raise GroqIndisponible("clé absente")
        if monotonic() < _reprise:
            raise GroqIndisponible("quota, attente avant nouvel essai")
        if not _places.acquire(blocking=False):
            raise GroqIndisponible("trop de parties simultanées")
        try:
            parametres = {"response_format": {"type": "json_object"}}
            if self.modele in (MODELE, "openai/gpt-oss-120b"):
                parametres = {"response_format": _format_coup(len(main), libres), "reasoning_effort": "low"}
            reponse = _client(cle).chat.completions.create(
                model=self.modele, max_completion_tokens=768, temperature=0.2,
                messages=[{"role": "user", "content": self._construire_prompt(
                    plateau, main, options, main_adverse)}],
                **parametres,
            )
        except RateLimitError as erreur:
            # Pendant le délai demandé par Groq, les autres tours restent locaux.
            try:
                delai = float(erreur.response.headers.get("retry-after", "30"))
            except ValueError:
                delai = 30
            _reprise = monotonic() + min(3600, max(1, delai))
            raise GroqIndisponible("HTTP 429, quota atteint") from None
        except (APIError, OSError, ImportError, ValueError) as erreur:
            statut = getattr(erreur, "status_code", None)
            motif = f"HTTP {statut}" if statut else type(erreur).__name__
            raise GroqIndisponible(motif) from None
        finally:
            _places.release()

        try:
            donnees = json.loads(reponse.choices[0].message.content)
            index = donnees["index_carte"]
            position = donnees["position"].strip().upper()
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise GroqIndisponible("réponse illisible") from None
        if type(index) is not int or not 0 <= index < len(main) or position not in libres:
            raise GroqIndisponible("coup illégal")
        return index, position

    def choisir_coup(self, plateau: Plateau, main: list[Carte],
                     options: Collection[str] = ()) -> tuple[int, str]:
        """Interface du jeu en console, avec le secours de base de BotRandom."""
        try:
            return self.demander_coup(plateau, main, options)
        except GroqIndisponible as erreur:
            logger.warning("Groq indisponible (%s), coup local.", erreur)
            return BotRandom().choisir_coup(plateau, main)

    def choisir_coup_coordonnees(self, plateau: Plateau, main: list[Carte], options: Collection[str] = ()):
        index_carte, position = self.choisir_coup(plateau, main, options)
        return index_carte, *Plateau.convertir_position(position)
