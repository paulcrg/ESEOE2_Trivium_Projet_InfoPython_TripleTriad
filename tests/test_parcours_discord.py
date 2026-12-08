import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from bot import preparations as base
from bot.catalogue import PAR_NOM, fiche
from bot.commandes import Commandes
from bot.duels import Invitation
from bot.entrainement import resultat
from bot.interface import MenuAccueil, afficher_preparation
from bot.manche import Manche
from bot.parties import CasesPrivees, Fin, MainPrivee, Plateau, presentation


def interaction(joueur, message):
    return SimpleNamespace(user=SimpleNamespace(id=joueur), message=message, guild_id=1,
                           channel_id=2, channel=message.channel, response=AsyncMock(),
                           followup=AsyncMock(), edit_original_response=AsyncMock(), client=MagicMock())


class Parcours(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporaire = tempfile.TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        chemin = Path(temporaire.name) / "trivium.sqlite3"
        config = patch.object(base, "BASE", chemin)
        config.start()
        self.addCleanup(config.stop)
        base.initialiser()
        base.initialiser_parties()
        self.message = SimpleNamespace(id=100, guild=SimpleNamespace(id=1),
            channel=SimpleNamespace(id=2, send=AsyncMock()), edit=AsyncMock())

    async def test_duel_main_privee_et_double_clic(self):
        demande = Invitation(1, SimpleNamespace(id=11, display_name="Éloïse"), SimpleNamespace(id=22, display_name="Paul"))
        self.assertFalse(await demande.interaction_check(interaction(99, self.message)))
        await demande.repondre(interaction(22, self.message), True)
        partie = base.lire_partie(100)
        self.assertEqual(partie.joueurs, [11, 22])
        self.assertEqual(partie.pseudos, ["Éloïse", "Paul"])
        public = self.message.edit.await_args.kwargs
        self.assertTrue(all(nom not in public["embed"].description for nom in partie.mains[0]))
        for joueur, peut_jouer in ((11, True), (22, False), (99, False)):
            it = interaction(joueur, self.message)
            await Plateau().main.callback(it)
            reponse = it.response.send_message.await_args
            self.assertTrue(reponse.kwargs["ephemeral"])
            self.assertEqual(isinstance(reponse.kwargs.get("view"), MainPrivee), peut_jouer)
            if joueur == 99:
                self.assertNotIn(partie.mains[0][0], reponse.args[0])
        cases = CasesPrivees(self.message, partie, 11, partie.mains[0][0])
        await asyncio.gather(*(cases.poser(interaction(11, self.message), 4) for _ in range(2)))
        self.assertEqual(base.lire_partie(100).coups, 1)
        with self.assertRaises(ValueError):
            partie.jouer(22, partie.mains[1][0], 4)
        relance = interaction(11, self.message)
        relance.client.get_partial_messageable.return_value.get_partial_message.return_value = self.message
        await afficher_preparation(relance)
        vue = relance.followup.send.await_args.kwargs["view"]
        self.assertTrue(vue.children[0].url.endswith("/1/2/100"))

    async def test_boutons_main_selection_retour_et_ancien_tour(self):
        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        main = MainPrivee(self.message, partie, 0)
        self.assertEqual(len(main.children), 5)
        for i, bouton in enumerate(main.children):
            self.assertEqual(bouton.label, f"{i+1} · {partie.mains[0][i]}")
            self.assertEqual(bouton.row, 0)

        choix = interaction(11, self.message)
        await main.children[2].callback(choix)
        reponse = choix.response.edit_message.await_args.kwargs
        self.assertEqual(reponse["view"].nom, partie.mains[0][2])
        self.assertEqual(reponse["attachments"][0].filename, "main.jpg")

        retour = interaction(11, self.message)
        await reponse["view"].retour.callback(retour)
        self.assertIsInstance(retour.response.edit_message.await_args.kwargs["view"], MainPrivee)
        self.assertEqual(base.lire_partie(100).coups, 0)
        base.modifier_partie(100, lambda p: p.jouer_tour(11, p.mains[0][0], 4))
        perime = interaction(11, self.message)
        await main.children[2].callback(perime)
        self.assertIsNone(perime.response.edit_message.await_args.kwargs["view"])
        self.assertEqual(base.lire_partie(100).coups, 1)

    async def test_fin_revanche_et_consentement(self):
        partie = Manche.nouvelle(11, 22)
        while partie.coups < 9:
            partie.jouer_tour(partie.joueurs[partie.tour], *partie.choix()[0])
        self.assertEqual(partie.score(0)+partie.score(1), 10)
        base.creer_partie(100, 1, 2, partie)
        suite = SimpleNamespace(id=101, guild=self.message.guild, channel=self.message.channel,
                                jump_url="https://discord.com/channels/1/2/101", edit=AsyncMock())
        self.message.channel.send.return_value = suite
        for joueur in (99, 11, 11):
            await Fin().revanche.callback(interaction(joueur, self.message))
        self.message.channel.send.assert_not_awaited()
        for _ in range(2):
            await Fin().revanche.callback(interaction(22, self.message))
        self.message.channel.send.assert_awaited_once()
        self.assertEqual(base.lire_partie(101).joueurs, [22, 11])
        self.assertEqual(base.lire_partie(100).coups, 9)

    def test_captures_quatre_cotes_et_egalite(self):
        partie = Manche([11, 22], [["A"], ["B"]], {"A": [7]*4, "B": [2]*4},
                       [None,"B",None,"B",None,"B",None,"B",None],
                       [None,1,None,1,None,1,None,1,None])
        partie.valeurs["B"][2] = 7
        partie.jouer_tour(11, "A", 4)
        self.assertEqual(partie.camps, [None,1,None,0,0,0,None,0,None])
        with self.assertRaises(ValueError):
            partie.jouer_tour(22, "B", 4)

    def test_ia_et_reprise_apres_chaque_coup(self):
        for i, niveau in enumerate(("Facile", "Tactique", "Stratégique"), 1):
            partie = Manche.nouvelle(11, 0, niveau)
            base.creer_partie(i, 1, 2, partie)
            for attendu in (2, 4, 6, 8, 9):
                def tour(p):
                    p.jouer_tour(11, *p.choix()[0])
                base.modifier_partie(i, tour)
                partie = base.lire_partie(i)
                self.assertEqual(partie.coups, attendu)
                self.assertEqual(partie.score(0) + partie.score(1), 10)
            rendu = presentation(partie)
            self.assertIsInstance(rendu["view"], Fin)
            Image.open(rendu["attachments"][0].fp).verify()

    async def test_catalogue_tutoriel_et_vues_persistantes(self):
        for carte in PAR_NOM.values():
            embed, png = fiche(carte)
            self.assertEqual(embed.title, carte.nom)
            Image.open(png.fp).verify()
        self.assertTrue(resultat("Croissant", "B1")[0])
        self.assertFalse(resultat("Croissant", "A1")[0])
        self.assertTrue(all(v.is_persistent() for v in (Plateau(), Fin(), MenuAccueil())))
        self.assertIn("cartes", [c.name for c in Commandes().get_app_commands()])

    def test_glyphes_du_catalogue(self):
        from bot.visuels import police
        fonte = police(24)
        manquant = bytes(fonte.getmask(chr(0x10FFFF)))
        lettres = set("".join(PAR_NOM) + "ŒÉëïùÇ")
        for lettre in lettres:
            if not lettre.isspace():
                self.assertNotEqual(bytes(fonte.getmask(lettre)), manquant, lettre)

    async def test_recuperation_pseudos_ancienne_partie(self):
        from bot.parties import actualiser
        partie = Manche.nouvelle(11, 22)
        base.creer_partie(100, 1, 2, partie)
        self.message.guild.get_member = lambda identifiant: None
        self.message.guild.fetch_member = AsyncMock(side_effect=[
            SimpleNamespace(display_name="Paul"), SimpleNamespace(display_name="Philippe")])
        await actualiser(self.message)
        await actualiser(self.message)
        self.assertEqual(base.lire_partie(100).pseudos, ["Paul", "Philippe"])
        self.assertEqual(self.message.guild.fetch_member.await_count, 2)
