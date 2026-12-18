import json
import unittest
from xml.etree import ElementTree

from bot.catalogue import PAR_NOM, suggestions, trouver_carte
from bot.entrainement import plateau_tutoriel
from bot.manche import Manche
from bot.visuels import ASSETS, illustration
from jeu.noms import ANCIENS_NOMS, cle_nom


class Porcelaine(unittest.IsolatedAsyncioTestCase):
    def test_tous_les_svg_correspondent_aux_cartes(self):
        cles = {cle_nom(nom).replace(" ", "-"): nom for nom in PAR_NOM}
        self.assertEqual(len(cles), len(PAR_NOM))
        self.assertEqual(set(cles), {p.stem for p in (ASSETS / "plats").glob("*.svg")})
        for cle, nom in cles.items():
            racine = ElementTree.parse(ASSETS / "plats" / (cle + ".svg")).getroot()
            self.assertEqual(racine.find("{*}title").text, nom)
            self.assertIsNotNone(racine.find(".//*[@id='legende']"))
            rendu = illustration(nom)
            self.assertTrue(rendu.getbbox(), nom)

    async def test_recherche_des_plats(self):
        for ancien, nouveau in ANCIENS_NOMS.items():
            self.assertEqual(trouver_carte(ancien).nom, nouveau)
        for saisie, nom in (("boeuf bourguignon", "Bœuf bourguignon"), ("mont d'or", "Mont d’Or"),
                            ("pates carbonara", "Pâtes à la carbonara")):
            self.assertEqual(trouver_carte(saisie).nom, nom)
            self.assertIn(nom, [o.value for o in await suggestions(None, saisie)])

    def test_ancienne_partie_avec_deux_croques(self):
        ancien = Manche([10, 20], [["Croque-monsieur", "Mondor"], ["Croque-Monsieur"]],
                        {"Croque-monsieur": [5,5,3,3], "Croque-Monsieur": [5,6,3,5],
                         "Mondor": [8,6,8,6], "Bœuf Bourguignon": [10,8,7,8]},
                        ["Bœuf Bourguignon"] + [None]*8, [0] + [None]*8,
                        dernier="Bœuf Bourguignon en A1.")
        restauree = Manche.restaurer(json.loads(json.dumps(ancien.sauvegarde())))
        self.assertEqual(restauree.plateau[0], "Bœuf bourguignon")
        self.assertEqual(restauree.mains[0], ["Croque-monsieur", "Mont d’Or"])
        self.assertEqual(restauree.dernier, "Bœuf bourguignon en A1.")
        restauree.jouer_tour(20, "Croque-monsieur gratiné", 1)
        self.assertEqual(restauree.valeurs[restauree.plateau[1]], [5,6,3,5])
        self.assertEqual(restauree.valeurs["Croque-monsieur"], [5,5,3,3])
        self.assertEqual(Manche.restaurer(restauree.sauvegarde()), restauree)

    def test_changement_de_camp_visible_en_entrainement(self):
        from PIL import Image
        from bot.visuels import ESPACE, MARGE, PORCELAINE, TUILE
        from PIL.ImageColor import getrgb
        x = MARGE + TUILE[0] + ESPACE + 110
        y = MARGE + TUILE[1] + ESPACE + 5
        for capture, camp in ((False, 1), (True, 0)):
            _, fichier = plateau_tutoriel("Éloïse", "Croissant", "B1", capture)
            with Image.open(fichier.fp) as rendu:
                self.assertEqual(rendu.getpixel((x, y)), getrgb(PORCELAINE[camp][0]))
