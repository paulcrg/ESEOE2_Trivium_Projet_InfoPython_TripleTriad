"""Contrôles du démarrage, sans .env réel ni accès réseau."""

import os
import unittest
from unittest.mock import patch

from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

from main import configuration, preparer_base


class Configuration(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "DISCORD_TOKEN": "jeton-fictif",
                    "DISCORD_GUILD_ID": "123",
                },
                clear=True,
            )
        )
        self.charger = self.enterContext(patch("main.load_dotenv"))

    def test_local_sans_uri_ni_groq(self) -> None:
        self.assertEqual(configuration(), ("jeton-fictif", 123))
        self.charger.assert_called_once()

    def test_cloud_ignore_le_fichier_local(self) -> None:
        os.environ.update(TRIVIUM_CLOUD="1", MONGODB_URI="mongodb://mongo:27017")
        self.assertEqual(configuration(), ("jeton-fictif", 123))
        self.charger.assert_not_called()

    def test_cloud_sans_base(self) -> None:
        os.environ["TRIVIUM_CLOUD"] = "1"
        with self.assertRaisesRegex(ValueError, "MONGODB_URI"):
            configuration()

    def test_identifiants_invalides(self) -> None:
        for cle, valeur in [("DISCORD_TOKEN", " "), ("DISCORD_GUILD_ID", "abc"), ("DISCORD_GUILD_ID", "0")]:
            with self.subTest(cle=cle), patch.dict(os.environ, {cle: valeur}):
                with self.assertRaisesRegex(ValueError, cle):
                    configuration()


class DemarrageMongo(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.initialiser = self.enterContext(patch("main.initialiser_parties"))
        self.attente = self.enterContext(patch("main.asyncio.sleep"))

    async def test_base_en_cours_de_demarrage(self) -> None:
        self.initialiser.side_effect = [ServerSelectionTimeoutError("attente"), None]
        with self.assertLogs(level="WARNING"):
            await preparer_base()
        self.assertEqual(self.initialiser.call_count, 2)
        self.attente.assert_awaited_once()

    async def test_limite_des_tentatives(self) -> None:
        self.initialiser.side_effect = ServerSelectionTimeoutError("attente")
        with self.assertLogs(level="WARNING"), self.assertRaisesRegex(RuntimeError, "MongoDB"):
            await preparer_base()
        self.assertEqual(self.initialiser.call_count, 3)
        self.assertEqual(self.attente.await_count, 2)

    async def test_refus_sans_afficher_les_identifiants(self) -> None:
        self.initialiser.side_effect = OperationFailure("secret-fictif")
        with self.assertRaises(RuntimeError) as erreur:
            await preparer_base()
        self.assertNotIn("secret-fictif", str(erreur.exception))
        self.initialiser.assert_called_once()
        self.attente.assert_not_awaited()
