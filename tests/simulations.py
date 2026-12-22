"""Outils communs aux tests qui simulent Discord et MongoDB."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord

from bot import preparations as base
from bot.commandes import Commandes
from bot.manche import Manche


def partie_enregistree(message: int) -> Manche:
    """Vérifie que la partie attendue existe avant de lire son contenu."""
    partie = base.lire_partie(message)
    if partie is None:
        raise AssertionError(f"Partie {message} absente de la base de test.")
    return partie


def document_enregistre(message: int) -> dict:
    """Récupère aussi le journal, qui ne fait pas partie de la manche."""
    doc = base.collection().find_one({"_id": message})
    if doc is None:
        raise AssertionError(f"Document {message} absent de la base de test.")
    return doc


# Les objets simulés contiennent seulement les champs utilisés par les tests.
def interaction(joueur: int, message: SimpleNamespace) -> Any:
    """Simule un clic sur Discord."""
    return SimpleNamespace(
        user=SimpleNamespace(id=joueur),
        message=message,
        guild_id=1,
        channel_id=2,
        channel=message.channel,
        response=AsyncMock(),
        followup=AsyncMock(),
        edit_original_response=AsyncMock(),
        delete_original_response=AsyncMock(),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        client=MagicMock(),
    )


def derniere_main(clic: SimpleNamespace) -> dict:
    """Récupère la main affichée après une réponse directe ou différée."""
    reponse = clic.edit_original_response.await_args or clic.response.edit_message.await_args
    return reponse.kwargs


async def lancer_commande(nom: str, clic: discord.Interaction, *arguments: str) -> None:
    """Retrouve la commande par son nom et simule son lancement par un joueur."""
    commandes = Commandes()
    for commande in commandes.get_app_commands():
        if isinstance(commande, discord.app_commands.Command) and commande.name == nom:
            # Dans un Cog, Discord passe aussi l’objet qui regroupe les commandes.
            fonction: Callable[..., Awaitable[None]] = commande.callback
            await fonction(commandes, clic, *arguments)
            return
    raise AssertionError(f"Commande /{nom} introuvable.")
