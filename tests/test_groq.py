"""Simulations hors ligne du SDK Groq, du plateau privé et des sauvegardes."""

import asyncio
import json
import os
import threading
import unittest
from functools import partial
from types import SimpleNamespace
from typing import Any, Never
from unittest.mock import AsyncMock, patch

import discord
import httpx
import mongomock
from groq import Groq

from bot import preparations as base
from bot.interface import ChoixIA
from bot.manche import Manche
from bot.parties import CasesPrivees, FinSolo, MainPrivee, bilan
from ia import llm
from jeu.carte import Carte
from jeu.plateau import Plateau
from tests.simulations import (
    derniere_main,
    document_enregistre,
    interaction,
    partie_enregistree,
)


def reponse(contenu: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "test",
            "object": "chat.completion",
            "created": 1,
            "model": llm.MODELE,
            "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": contenu}}
            ],
        },
    )


class Simulation(unittest.TestCase):
    def simuler_groq(self) -> None:
        self.enterContext(patch.dict(os.environ, GROQ_API_KEY="test-hors-ligne", GROQ_MODEL=""))
        self.appels: list[dict] = []
        self.repondre = lambda: reponse('{"index_carte": 1, "position": " c3 "}')

        def traiter(requete: httpx.Request) -> httpx.Response:
            self.appels.append(json.loads(requete.content))
            return self.repondre()

        http = httpx.Client(transport=httpx.MockTransport(traiter))
        client = self.enterContext(Groq(api_key="test-hors-ligne", http_client=http, max_retries=0))
        self.enterContext(patch.object(llm, "_client", return_value=client))


class TestGroq(Simulation):
    def setUp(self) -> None:
        self.simuler_groq()

    def test_format_et_visibilite(self) -> None:
        partie = Manche.nouvelle(987654321, 0, "Groq", ["cache", "plus", "identique", "mort"])
        partie.pseudos = ["PseudoSecret", "Bot"]
        partie.jouer(987654321, partie.mains[0][0], 4)
        partie.valeurs[partie.mains[0][0]] = [10, 10, 10, 10]
        self.assertEqual(partie.coup_ia(), (partie.mains[1][1], 8))
        (requete,) = self.appels
        self.assertEqual(requete["model"], llm.MODELE)
        schema = requete["response_format"]["json_schema"]
        self.assertTrue(schema["strict"])
        champs = schema["schema"]["properties"]
        self.assertNotIn("B2", champs["position"]["enum"])
        self.assertEqual(champs["index_carte"]["enum"], list(range(5)))
        prompt = requete["messages"][0]["content"]
        for interdit in ("10,10,10,10", "Main adverse", "PseudoSecret", "987654321", "test-hors-ligne"):
            self.assertNotIn(interdit, prompt)
        for attendu in ("Plus", "Identique", "5-5", "B2 adv"):
            self.assertIn(attendu, prompt)
        partie.options = ["open"]
        partie.coup_ia()
        self.assertIn("Main adverse : 10,10,10,10", self.appels[-1]["messages"][0]["content"])

    def test_coups_invalides_refuses(self) -> None:
        plateau = Plateau()
        main = [Carte("Test", 4, 3, 2, 1, proprietaire="1")]
        plateau.poser_carte(main[0].copier(), 0, 0)
        for contenu in (
            "",
            "pas du JSON",
            "null",
            "[]",
            "{}",
            '{"index_carte":0,"position":"A1"}',
            '{"index_carte":0,"position":"D2"}',
            '{"index_carte":0,"position":null}',
            '{"index_carte":-1,"position":"B2"}',
            '{"index_carte":true,"position":"B2"}',
            '{"index_carte":0.9,"position":"B2"}',
            '{"index_carte":1,"position":"B2"}',
        ):
            with self.subTest(contenu=contenu), self.assertRaises(llm.GroqIndisponible):
                self.repondre = partial(reponse, contenu)
                llm.BotLLM().demander_coup(plateau, main)

    def test_erreur_api_et_reprise_sans_secret(self) -> None:
        partie = Manche.nouvelle(11, 0, "Groq", ["cache", "plus"])
        journal: list[dict] = []
        self.repondre = lambda: httpx.Response(401, json={"error": {"message": "test-hors-ligne"}})
        with self.assertLogs(level="WARNING") as logs:
            partie.jouer_tour(11, *partie.choix()[0], journal)
        self.assertEqual(len(self.appels), 1)
        self.assertNotIn("test-hors-ligne", str(logs.output))
        self.assertIn("HTTP 401", str(logs.output))
        self.assertIn("IA locale", bilan(partie))
        self.assertEqual(journal[-1]["source_ia"], "Intermédiaire")
        partie = Manche.restaurer(partie.sauvegarde())
        # Les cases disponibles dépendent du coup joué par le bot de secours.
        case, cible = [i for i, nom in enumerate(partie.plateau) if not nom][:2]
        position = Plateau.nom_position(*divmod(cible, 3))
        self.repondre = lambda: reponse(json.dumps({"index_carte": 0, "position": position}))
        partie.jouer_tour(11, partie.mains[0][0], case, journal)
        self.assertEqual(journal[-1]["source_ia"], "Groq")
        self.assertNotIn("IA locale", bilan(partie))

    def test_quota_suspend_les_appels_puis_reessaie(self) -> None:
        horloge = self.enterContext(patch.object(llm, "monotonic", return_value=100))
        self.enterContext(patch.object(llm, "_reprise", 0.0))
        self.repondre = lambda: httpx.Response(429, headers={"Retry-After": "15"}, json={"error": {}})
        partie = Manche.nouvelle(11, 0, "Groq")
        with self.assertLogs(level="WARNING"):
            partie.jouer_tour(11, *partie.choix()[0])
            horloge.return_value = 110
            partie.jouer_tour(11, *partie.choix()[0])
            self.assertEqual(len(self.appels), 1)
            horloge.return_value = 116
            partie.jouer_tour(11, *partie.choix()[0])
        self.assertEqual(len(self.appels), 2)
        self.assertEqual(partie.coups, 6)

    def test_timeout_et_cle_absente_sur_sauvegarde(self) -> None:
        def expiration() -> Never:
            raise httpx.ReadTimeout("test-hors-ligne")

        self.repondre = expiration
        partie = Manche.nouvelle(11, 0, "Groq")
        with self.assertLogs(level="WARNING") as logs:
            partie.jouer_tour(11, *partie.choix()[0])
            del os.environ["GROQ_API_KEY"]
            partie.jouer_tour(11, *partie.choix()[0])
        self.assertEqual(len(self.appels), 1)
        self.assertEqual(partie.coups, 4)
        self.assertNotIn("test-hors-ligne", str(logs.output))
        self.assertEqual(partie.source_ia, "Intermédiaire")


class TestParcoursGroq(Simulation, unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.simuler_groq()
        self.enterContext(patch("bot.parties.DUREE_POSE", 0))
        self.enterContext(patch.dict("bot.parties._mains_ouvertes", clear=True))
        self.enterContext(
            patch.object(base, "collection", return_value=mongomock.MongoClient().trivium.parties)
        )
        base.initialiser_parties()
        self.message: Any = SimpleNamespace(
            id=100,
            guild=SimpleNamespace(id=1),
            flags=SimpleNamespace(ephemeral=True),
            channel=SimpleNamespace(id=2, send=AsyncMock()),
            edit=AsyncMock(),
        )
        self.message.channel.get_partial_message = lambda identifiant: SimpleNamespace(
            id=identifiant, guild=self.message.guild, channel=self.message.channel
        )

    async def lancer(self) -> MainPrivee:
        choix = ChoixIA(("open", "plus", "identique"))
        menu: discord.ui.Select = choix.choisir
        menu._values = ["Groq"]
        clic = interaction(11, self.message)
        clic.id = 100
        clic.user.display_name = "Paul"
        await choix.choisir.callback(clic)
        return derniere_main(clic)["view"]

    async def test_partie_complete_et_revanche(self) -> None:
        vue: discord.ui.View = await self.lancer()
        self.assertIsInstance(vue, MainPrivee)
        self.assertEqual(self.appels, [])
        for tour in range(5):
            partie = partie_enregistree(100)
            clic = interaction(11, self.message)
            await vue.children[0].callback(clic)
            cases = derniere_main(clic)["view"]
            libre = partie.plateau.index(None)
            await cases.poser(clic, libre)
            vue = derniere_main(clic)["view"]
            if tour < 4:
                self.assertEqual(partie_enregistree(100).plateau[8 - tour], partie.mains[1][1])
                cible = Plateau.nom_position(*divmod(7 - tour, 3))
                self.repondre = partial(reponse, json.dumps({"index_carte": 1, "position": cible}))
        self.assertIsInstance(vue, FinSolo)
        self.assertEqual(len(self.appels), 4)
        doc = document_enregistre(100)
        self.assertEqual(len(doc["journal"]), 9)
        self.assertEqual([c.get("source_ia") for c in doc["journal"][1::2]], ["Groq"] * 4)
        self.assertNotIn("test-hors-ligne", str(doc))
        clic.id = 101
        clic.user.display_name = "Paul"
        assert isinstance(vue, FinSolo)
        await vue.revanche.callback(clic)
        self.assertEqual(partie_enregistree(101).niveau_ia, "Groq")
        self.assertEqual(partie_enregistree(101).options, ["open", "plus", "identique"])
        self.message.channel.send.assert_not_awaited()

    async def test_apercu_pendant_appel_et_double_clic(self) -> None:
        await self.lancer()
        partie = partie_enregistree(100)
        cases = CasesPrivees(self.message, partie, 11, partie.mains[0][0])
        clic = interaction(11, self.message)
        signal = threading.Event()

        def attendre_apercu() -> httpx.Response:
            if not signal.wait(5):
                raise AssertionError("L'aperçu doit précéder la réponse réseau")
            return reponse('{"index_carte":0,"position":"C3"}')

        async def afficher(**rendu: Any) -> None:
            if rendu["view"] is None:
                self.assertEqual(partie_enregistree(100).coups, 0)
                self.assertIn("B2", rendu["attachments"][0].description)
                signal.set()

        self.repondre = attendre_apercu
        clic.edit_original_response.side_effect = afficher
        await asyncio.gather(cases.poser(clic, 4), cases.poser(interaction(11, self.message), 0))
        self.assertTrue(signal.is_set())
        self.assertEqual(partie_enregistree(100).coups, 2)
        await asyncio.wait_for(cases.poser(interaction(11, self.message), 0), 2)
        self.assertEqual(len(self.appels), 1)
        self.assertEqual(clic.edit_original_response.await_count, 2)
