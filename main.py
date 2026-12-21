import asyncio
import logging
import os
from pathlib import Path

import discord
from pymongo.errors import ConnectionFailure, PyMongoError
from discord.ext import commands
from dotenv import load_dotenv

from bot.commandes import Commandes
from bot.visuels import precharger_visuels
from bot.interface import MenuAccueil
from bot.parties import Plateau, Fin
from bot.preparations import initialiser_parties


def configuration():
    """En local, les variables déjà définies restent prioritaires sur le .env."""
    cloud = os.getenv("TRIVIUM_CLOUD") == "1"
    if not cloud:
        load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("DISCORD_TOKEN", "").strip()
    serveur = os.getenv("DISCORD_GUILD_ID", "").strip()
    if not token:
        raise ValueError("DISCORD_TOKEN est manquant.")
    if not serveur.isdecimal() or int(serveur) == 0:
        raise ValueError("DISCORD_GUILD_ID doit être l’identifiant numérique du serveur.")
    if cloud and not os.getenv("MONGODB_URI", "").strip():
        raise ValueError("MONGODB_URI est obligatoire dans le conteneur.")
    return token, int(serveur)


async def preparer_base():
    """Laisse à MongoDB le temps de démarrer en cas de redémarrage simultané."""
    for tentative in range(3):
        try:
            await asyncio.to_thread(initialiser_parties)
            return
        except ConnectionFailure:
            if tentative < 2:
                logging.warning("MongoDB indisponible, nouvelle tentative dans 3 s.")
                await asyncio.sleep(3)
        except PyMongoError:
            break
    raise RuntimeError("Échec MongoDB. Vérifie le service, MONGODB_URI et MONGODB_DB.")


class TriviumBot(commands.Bot):
    def __init__(self, serveur_id: int):
        super().__init__(command_prefix="!", intents=discord.Intents.default())
        self.serveur = discord.Object(id=serveur_id)

    async def setup_hook(self):
        await preparer_base()
        await self.add_cog(Commandes())
        self.add_view(MenuAccueil())
        self.add_view(Plateau())
        self.add_view(Fin())
        self.tree.copy_global_to(guild=self.serveur)
        # Le chargement des illustrations se fait pendant la synchronisation.
        commandes, _ = await asyncio.gather(
            self.tree.sync(guild=self.serveur), self.precharger()
        )
        print(f"{len(commandes)} commandes synchronisées sur le serveur.")

    async def precharger(self):
        try:
            await asyncio.to_thread(precharger_visuels)
        except Exception:
            logging.exception("Préchargement interrompu, les autres plats seront chargés à la demande.")

    async def on_ready(self):
        print(f"{self.user} est en ligne !")


if __name__ == "__main__":
    print(f"Trivium | Cassis + MongoDB | {Path(__file__).resolve()}")
    token, serveur_id = configuration()
    TriviumBot(serveur_id).run(token)
