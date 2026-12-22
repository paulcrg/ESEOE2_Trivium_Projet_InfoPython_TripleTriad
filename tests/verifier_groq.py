"""Test de Groq avec une requête réelle, sans Discord ni MongoDB."""

from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv

from ia.llm import BotLLM, GroqIndisponible
from jeu.carte import Carte
from jeu.plateau import Plateau


def verifier() -> None:
    """Envoie une seule position de test au modèle configuré."""
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    bot = BotLLM()
    plateau = Plateau()
    plateau.poser_carte(Carte("A", 3, 5, 6, 2, proprietaire="0"), 1, 1)
    main = [Carte("B", 8, 2, 4, 3, proprietaire="1"), Carte("C", 2, 7, 3, 1, proprietaire="1")]
    debut = perf_counter()
    try:
        index, position = bot.demander_coup(plateau, main, ("cache",))
    except GroqIndisponible as erreur:
        raise SystemExit(
            f"Groq indisponible ({erreur}). Vérifie GROQ_API_KEY, GROQ_MODEL et le quota."
        ) from None
    print(f"Groq OK · {bot.modele} · carte {index + 1} en {position} · {perf_counter() - debut:.2f} s")


if __name__ == "__main__":
    verifier()
