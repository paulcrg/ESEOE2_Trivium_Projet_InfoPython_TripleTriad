"""Tests des prises, des combos, de la mort subite et du journal."""

import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import mongomock
from pymongo.errors import OperationFailure

from bot import preparations as db
from bot.commandes import Commandes
from bot.interface import ChoixMode
from bot.manche import Manche
from bot.parties import CasesPrivees, presentation, presentation_main
from ia.minimax import Recherche
from jeu.carte import CATALOGUE_CARTES
from jeu.regles import resoudre
from tests.simulations import (
    derniere_main,
    document_enregistre,
    interaction,
    lancer_commande,
    partie_enregistree,
)

CARTES = {c.nom: [c.haut, c.droite, c.bas, c.gauche] for c in CATALOGUE_CARTES}


def exemple() -> Manche:
    mains = [
        ["Escargots de Bourgogne", "Hot-dog", "Baguette", "Poulet Gaston-Gérard", "Choucroute"],
        ["Compote", "Pot-au-feu", "Bœuf bourguignon", "Poutine", "Tiramisu"],
    ]
    valeurs = {nom: CARTES[nom] for main in mains for nom in main}
    p = Manche(
        [11, 0],
        mains,
        valeurs,
        [None] * 9,
        [None] * 9,
        "Facile",
        pseudos=["Paul", "Trivium Bot"],
        solo_prive=True,
        options=["open"],
    )
    for case, nom in [
        (8, "Hot-dog"),
        (0, "Compote"),
        (6, "Escargots de Bourgogne"),
        (4, "Pot-au-feu"),
        (5, "Poulet Gaston-Gérard"),
        (7, "Bœuf bourguignon"),
    ]:
        p.jouer(p.joueurs[p.tour], nom, case)
    return p


class Regles(unittest.TestCase):
    def test_quatre_contacts_jamais_les_diagonales(self) -> None:
        plateau: list[str | None] = ["Compote"] * 9
        plateau[4] = None
        camps: list[int | None] = [1] * 9
        camps[4] = None
        prises = resoudre(plateau, camps, CARTES, "Bœuf bourguignon", 4, 0, [])
        self.assertEqual(set(prises), {1, 3, 5, 7})

    def test_identique_avec_allie_et_combo(self) -> None:
        plateau = [
            "Couscous",
            "Fondue savoyarde",
            "Croque-monsieur gratiné",
            None,
            None,
            None,
            "Raclette",
            None,
            None,
        ]
        camps = [1, 1, 1, None, None, None, 0, None, None]
        args = (plateau, camps, CARTES, "Escargots de Bourgogne", 3, 0)
        self.assertEqual(resoudre(*args, ["open"]), {})
        prises = resoudre(*args, ["identique"])
        self.assertEqual(set(prises), {0, 1, 2})
        self.assertIn("Identique", prises[0])
        self.assertIn("Combo", prises[2])

    def test_plus_et_combo(self) -> None:
        plateau = [
            "Nems",
            "Aligot",
            None,
            None,
            "Vol-au-vent",
            "Croque-monsieur gratiné",
            "Poulet Gaston-Gérard",
            None,
            "Burger",
        ]
        camps = [1, 1, None, None, 1, 1, 0, None, 0]
        args = (plateau, camps, CARTES, "Raclette", 7, 0)
        self.assertFalse(resoudre(*args, []))
        prises = resoudre(*args, ["plus"])
        self.assertEqual(set(prises), {4, 1, 5})
        self.assertIn("15", prises[4])

    def test_prise_normale_ne_lance_pas_de_combo_en_meme_temps_que_identique(self) -> None:
        plateau = [None, "haut", None, "gauche", None, "droite", None, None, "coin"]
        camps = [None, 1, None, 1, None, 1, None, None, 1]
        valeurs = {nom: [1, 1, 1, 1] for nom in ("haut", "gauche", "coin")}
        valeurs["centre"] = [1, 5, 1, 1]
        valeurs["droite"] = [1, 1, 8, 2]
        prises = resoudre(plateau, camps, valeurs, "centre", 4, 0, ["identique"])
        self.assertEqual(set(prises), {1, 3, 5})
        self.assertEqual(prises[5], "5 > 2")

    def test_minimax_simule_les_variantes(self) -> None:
        p = exemple()
        p.options.extend(["identique", "plus"])
        recherche = Recherche(p)
        for nom, case in p.choix():
            suite = Manche.restaurer(p.sauvegarde())
            suite.jouer(11, nom, case)
            self.assertEqual(recherche.captures(nom, case, 0), suite.retournees)

    def test_classique_ne_consulte_pas_les_valeurs_cachees(self) -> None:
        p = exemple()
        p.options = ["cache"]
        for nom in p.mains[1]:
            del p.valeurs[nom]
        self.assertEqual(len(Recherche(p).mains[1]), 2)

    def test_mort_subite_conserve_les_dix_cartes(self) -> None:
        for mort in (False, True):
            p = Manche(
                [11, 22],
                [["Fondue savoyarde"], ["Gaufre"]],
                CARTES,
                [
                    "Blanquette de veau",
                    "Gougères",
                    "Nems",
                    "Poutine",
                    "Crousty",
                    None,
                    "Pâtes à la carbonara",
                    "Madeleine",
                    "Pain au chocolat",
                ],
                [1, 0, 0, 1, 1, None, 1, 1, 1],
                options=["mort"] if mort else [],
            )
            p.jouer_tour(11, "Fondue savoyarde", 5)
            self.assertEqual(p.version, 9)
            self.assertEqual(p.score(0), 5)
            self.assertEqual(p.coups, 0 if mort else 9)
            if mort:
                self.assertEqual(p.numero, 2)
                self.assertEqual([len(m) for m in p.mains], [5, 5])
                self.assertIn("Gaufre", p.mains[1])
                self.assertIn("Crousty", p.mains[0])
                self.assertEqual(len(set(p.mains[0] + p.mains[1])), 10)

    def test_ancienne_sauvegarde(self) -> None:
        etat = exemple().sauvegarde()
        for champ in ("numero", "options", "derniere_case", "retournees"):
            del etat[champ]
        partie = Manche.restaurer(etat)
        self.assertEqual(partie.version, 6)
        self.assertEqual(partie.options, [])


class ParcoursRegles(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.enterContext(
            patch.object(db, "collection", return_value=mongomock.MongoClient().trivium.parties)
        )
        self.enterContext(patch.dict("bot.parties._mains_ouvertes", clear=True))
        db.initialiser_parties()
        self.msg: Any = SimpleNamespace(
            id=21,
            channel=SimpleNamespace(id=4, send=AsyncMock()),
            guild=SimpleNamespace(id=3),
            edit=AsyncMock(),
        )

    async def test_journal_et_prise_suivie_de_deux_reprises(self) -> None:
        p = exemple()
        db.creer_partie(21, 3, 4, p)
        etapes: list[Manche] = []
        with patch.object(Manche, "coup_ia", return_value=("Poutine", 1)):
            apres = db.jouer_tour(21, 6, 11, "Choucroute", 3, etapes)
        self.assertEqual(etapes[0].score(0), 6)
        self.assertEqual(apres.score(0), 4)
        with self.assertRaises(ValueError):
            db.jouer_tour(21, 6, 11, "Choucroute", 3)
        coups = document_enregistre(21)["journal"]
        self.assertEqual(
            [(c["prises"], c["scores"]) for c in coups],
            [(["A1", "B2", "C1"], [6, 4]), (["B2", "A1"], [4, 6])],
        )
        self.assertEqual(coups[0]["camp"], 0)
        self.assertNotIn("Paul", str(coups))

    async def test_rollback_si_journal_en_echec(self) -> None:
        db.creer_partie(21, 3, 4, exemple())
        etapes: list[Manche] = []
        with patch.object(db.collection(), "update_one", side_effect=OperationFailure("refus")) as ecrire:
            with self.assertRaises(OperationFailure):
                db.jouer_tour(21, 6, 11, "Choucroute", 3, etapes)
        self.assertIn("etat", ecrire.call_args.args[1]["$set"])
        self.assertEqual(len(ecrire.call_args.args[1]["$push"]["journal"]["$each"]), 2)
        self.assertEqual(etapes, [])
        self.assertEqual(partie_enregistree(21).coups, 6)
        self.assertEqual(document_enregistre(21)["journal"], [])

    async def test_affichage_deux_temps(self) -> None:
        p = exemple()
        db.creer_partie(21, 3, 4, p)
        clic = interaction(11, self.msg)
        with (
            patch.object(Manche, "coup_ia", return_value=("Poutine", 1)),
            patch("bot.parties.asyncio.sleep", new_callable=AsyncMock) as pause,
            patch("bot.parties.DELAI_RETOUR", 10),
        ):
            await CasesPrivees(self.msg, p, 11, "Choucroute").poser(clic, 3)
        inter = clic.response.edit_message.await_args.kwargs
        self.assertIsNone(inter["view"])
        self.assertIn("6 – 4", inter["attachments"][0].description)
        self.assertIn("4 – 6", derniere_main(clic)["attachments"][0].description)
        pause.assert_awaited_once_with(1.8)
        self.assertNotIn("Choucroute", inter["content"])
        self.assertNotIn("Poutine", derniere_main(clic)["content"])
        self.assertNotIn("capture", derniere_main(clic)["content"])
        self.assertNotIn("Dernier tour", str(presentation(partie_enregistree(21))["embed"].to_dict()))
        self.msg.channel.send.assert_not_awaited()

    async def test_main_visible_uniquement_aux_participants_open(self) -> None:
        p = exemple()
        for opt in ("cache", "open"):
            p.options = [opt]
            for camp in (0, 1):
                rendu = await presentation_main(self.msg, p, camp)
                self.assertEqual(p.mains[1 - camp][0] in rendu["attachments"][0].description, opt == "open")
                self.assertFalse(rendu["embed"].fields)  # Les cartes sont déjà visibles sur l’image.
                self.assertEqual(len(rendu["attachments"]), 1)
            self.assertNotIn("Tiramisu", str(presentation(p)["embed"].to_dict()))

    async def test_jouer_ouvre_directement_les_regles(self) -> None:
        clic = interaction(11, self.msg)
        await lancer_commande("jouer", clic)
        reponse = clic.response.send_message.await_args
        self.assertTrue(reponse.kwargs["ephemeral"])
        self.assertIn("Règles de la partie", reponse.args[0])
        boutons = {b.label for b in reponse.kwargs["view"].children}
        self.assertEqual(
            boutons,
            {
                "Classique",
                "Open",
                "Identique",
                "Plus",
                "Mort subite",
                "Défier un joueur",
                "Affronter l’IA",
                "Menu",
            },
        )

    async def test_menu_et_commandes(self) -> None:
        noms = {c.name for c in Commandes().get_app_commands()}
        self.assertTrue({"help", "aide"} <= noms)
        self.assertFalse(noms & {"logs", "journal"})
        vue = ChoixMode()
        self.assertEqual(vue.options, ("cache",))
        self.assertTrue(
            {"Instantané", "Déroulé 2 s"}.isdisjoint(getattr(b, "label", None) for b in vue.children)
        )
        for label in ("Open", "Identique", "Plus", "Mort subite"):
            it = interaction(11, self.msg)
            await next(b for b in vue.children if getattr(b, "label", None) == label).callback(it)
            vue = it.response.edit_message.await_args.kwargs["view"]
        for bouton in (vue.choisir_ia, vue.choisir_duel):
            it = interaction(11, self.msg)
            await bouton.callback(it)
            options = it.response.edit_message.await_args.kwargs["view"].options
            self.assertTrue({"open", "identique", "plus", "mort"} <= set(options))
            self.assertNotIn("cache", options)
