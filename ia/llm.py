from __future__ import annotations

from collections.abc import Collection
import json
import os

from groq import Groq

from ia.random import BotRandom
from jeu.carte import Carte
from jeu.plateau import TAILLE, Plateau
from jeu.regles import resume


class BotLLM:
    """
    IA pilotée par un LLM (via l'API Groq) pour Triple Triad.

    Prend en compte l'état du plateau 3x3, la main de l'IA et les règles
    optionnelles actives (Identique, Plus, Combo, etc.).
    En cas d'erreur API ou de coup invalide, se replie sur BotRandom.
    """

    def __init__(self, modele: str = "llama-3.3-70b-versatile") -> None:
        """Initialise le client Groq à partir de la variable GROQ_API_KEY."""
        self.modele: str = modele
        self._fallback: BotRandom = BotRandom()

        cle_api: str | None = os.getenv("GROQ_API_KEY")
        if not cle_api:
            raise ValueError(
                "La variable d'environnement GROQ_API_KEY est manquante dans le fichier .env."
            )
        self._client: Groq = Groq(api_key=cle_api)

    def _formater_plateau(self, plateau: Plateau) -> str:
        """Décrit chaque case du plateau (A1 à C3) avec sa carte et ses 4 valeurs."""
        lignes_txt: list[str] = []
        for l in range(TAILLE):
            for c in range(TAILLE):
                pos = Plateau.nom_position(l, c)
                carte = plateau.obtenir_carte(l, c)
                if carte is None:
                    lignes_txt.append(f"- {pos} : vide")
                else:
                    lignes_txt.append(
                        f"- {pos} : {carte.nom} (camp={carte.proprietaire}, "
                        f"H={carte.haut}, D={carte.droite}, B={carte.bas}, G={carte.gauche})"
                    )
        return "\n".join(lignes_txt)

    def _expliquer_regles(self, options: Collection[str]) -> str:
        """Explique au LLM les règles actives pour cette partie."""
        regles: list[str] = [
            "Règle de base : quand tu poses une carte, chaque côté (H=haut, D=droite, B=bas, G=gauche) "
            "est comparé au côté opposé de la carte adverse adjacente. "
            "Si ta valeur est STRICTEMENT supérieure, tu captures la carte adverse."
        ]
        if "identique" in options:
            regles.append(
                "Règle Identique active : si au moins 2 côtés de ta carte sont égaux aux côtés "
                "adjacents (alliés ou ennemis), toutes les cartes ennemies concernées sont capturées "
                "et déclenchent un Combo en chaîne."
            )
        if "plus" in options:
            regles.append(
                "Règle Plus active : si au moins 2 paires de côtés en contact ont la même somme "
                "(ta valeur + valeur adjacente), toutes les cartes ennemies concernées sont capturées "
                "et déclenchent un Combo en chaîne."
            )
        return "\n".join(regles)

    def _construire_prompt(
        self,
        plateau: Plateau,
        main: list[Carte],
        options: Collection[str],
    ) -> str:
        """Construit le prompt complet envoyé au LLM."""
        cases_libres: list[str] = [
            Plateau.nom_position(l, c) for l, c in plateau.cases_libres()
        ]
        main_txt: str = "\n".join(
            f"- index {i} : {carte.nom} (camp={carte.proprietaire}, "
            f"H={carte.haut}, D={carte.droite}, B={carte.bas}, G={carte.gauche})"
            for i, carte in enumerate(main)
        )

        return (
            f"Tu joues à Triple Triad sur un plateau 3x3 (A1 à C3). "
            f"Mode : {resume(options)}.\n"
            f"{self._expliquer_regles(options)}\n\n"
            f"État actuel du plateau :\n{self._formater_plateau(plateau)}\n\n"
            f"Cases libres autorisées : {cases_libres}\n\n"
            f"Ta main :\n{main_txt}\n\n"
            "Choisis le meilleur coup pour maximiser tes captures et protéger tes côtés faibles.\n"
            'Réponds UNIQUEMENT avec un JSON valide de la forme : '
            '{"index_carte": 0, "position": "B2"}'
        )

    def _est_coup_valide(
        self,
        plateau: Plateau,
        main: list[Carte],
        index_carte: int,
        position: str,
    ) -> bool:
        """Vérifie que l'index de carte et la position renvoyés par le LLM sont légaux."""
        if not (0 <= index_carte < len(main)):
            return False
        try:
            ligne, colonne = Plateau.convertir_position(position)
        except ValueError:
            return False
        return plateau.case_libre(ligne, colonne)

    def choisir_coup(
        self,
        plateau: Plateau,
        main: list[Carte],
        options: Collection[str] = (),
    ) -> tuple[int, str]:
        """
        Demande un coup au LLM et retourne `(index_carte, 'B2')`,
        directement compatible avec `Partie.jouer_coup(index_carte, position)`.
        """
        if not main:
            raise ValueError("La main de l'IA est vide : impossible de jouer.")
        if plateau.est_plein():
            raise ValueError("Le plateau est plein : aucun coup disponible.")

        prompt: str = self._construire_prompt(plateau, main, options)

        try:
            reponse = self._client.chat.completions.create(
                model=self.modele,
                messages=[
                    {
                        "role": "system",
                        "content": "Tu es un joueur stratégique de Triple Triad. Tu réponds uniquement en JSON.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            contenu: str = (reponse.choices[0].message.content or "").strip()
            donnees: dict[str, object] = json.loads(contenu)

            index_carte: int = int(donnees["index_carte"])  # type: ignore[arg-type]
            position: str = str(donnees["position"]).strip().upper()

            if self._est_coup_valide(plateau, main, index_carte, position):
                return index_carte, position
        except Exception:
            pass

        return self._fallback.choisir_coup(plateau, main)

    def choisir_coup_coordonnees(
        self,
        plateau: Plateau,
        main: list[Carte],
        options: Collection[str] = (),
    ) -> tuple[int, int, int]:
        """Variante retournant `(index_carte, ligne, colonne)`."""
        index_carte, position = self.choisir_coup(plateau, main, options)
        ligne, colonne = Plateau.convertir_position(position)
        return index_carte, ligne, colonne