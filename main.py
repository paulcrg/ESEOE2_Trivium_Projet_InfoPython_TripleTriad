import asyncio
import logging
import os
from pathlib import Path

import discord
from pymongo.errors import PyMongoError
from discord.ext import commands
from dotenv import load_dotenv

from bot.commandes import Commandes
from bot.visuels import precharger_visuels
from bot.interface import MenuAccueil
from bot.parties import Plateau, Fin
from bot.preparations import initialiser_parties


class TriviumBot(commands.Bot):
    def __init__(self, serveur_id: int):
        super().__init__(command_prefix="!", intents=discord.Intents.default())
        self.serveur = discord.Object(id=serveur_id)

    async def setup_hook(self):
        try:
            await asyncio.to_thread(initialiser_parties)
        except PyMongoError:
            raise RuntimeError("MongoDB indisponible. Vérifie le service, MONGODB_URI et MONGODB_DB.") from None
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
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("DISCORD_TOKEN")
    serveur_id = os.getenv("DISCORD_GUILD_ID", "")
    if not token or not serveur_id.isdecimal():
        raise ValueError("Vérifie DISCORD_TOKEN et DISCORD_GUILD_ID dans ton .env.")
    TriviumBot(int(serveur_id)).run(token)
