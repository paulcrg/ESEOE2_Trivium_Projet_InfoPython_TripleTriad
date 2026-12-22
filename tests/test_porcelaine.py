"""Tests des illustrations, du catalogue et des anciens noms des plats."""

import json
import unittest
from io import BytesIO
from unittest.mock import MagicMock
from xml.etree import ElementTree

from bot.catalogue import PAR_NOM, suggestions, trouver_carte
from bot.entrainement import essayer, plateau_tutoriel, position_defi
from bot.manche import Manche
from bot.visuels import ASSETS, illustration
from jeu.noms import ANCIENS_NOMS, cle_nom


class Porcelaine(unittest.IsolatedAsyncioTestCase):
    def test_tous_les_svg_correspondent_aux_cartes(self) -> None:
        cles = {cle_nom(nom).replace(" ", "-"): nom for nom in PAR_NOM}
        self.assertEqual(len(cles), len(PAR_NOM))
        self.assertEqual(set(cles), {p.stem for p in (ASSETS / "plats").glob("*.svg")})
        for cle, nom in cles.items():
            racine = ElementTree.parse(ASSETS / "plats" / (cle + ".svg")).getroot()
            self.assertEqual(racine.findtext("{*}title"), nom)
            self.assertIsNotNone(racine.find(".//*[@id='legende']"))
            rendu = illustration(nom)
            assert rendu is not None
            self.assertTrue(rendu.getbbox(), nom)

    def test_deux_fiches_ont_des_fichiers_independants(self) -> None:
        from bot.visuels import image_fiche

        carte = PAR_NOM["Croissant"]
        with image_fiche(carte) as premiere:
            contenu = premiere.read()
        with image_fiche(carte) as seconde:
            self.assertEqual(seconde.read(), contenu)
        autre = carte.copier()
        autre.haut = 10 if carte.haut != 10 else 1
        self.assertNotEqual(image_fiche(autre).read(), contenu)

    async def test_recherche_des_plats(self) -> None:
        for ancien, nouveau in ANCIENS_NOMS.items():
            self.assertIs(trouver_carte(ancien), PAR_NOM[nouveau])
        for saisie, nom in (
            ("boeuf bourguignon", "Bœuf bourguignon"),
            ("mont d'or", "Mont d’Or"),
            ("pates carbonara", "Pâtes à la carbonara"),
        ):
            self.assertIs(trouver_carte(saisie), PAR_NOM[nom])
            self.assertIn(nom, [o.value for o in await suggestions(MagicMock(), saisie)])

    def test_ancienne_partie_avec_deux_croques(self) -> None:
        ancien = Manche(
            [10, 20],
            [["Croque-monsieur", "Mondor"], ["Croque-Monsieur"]],
            {
                "Croque-monsieur": [5, 5, 3, 3],
                "Croque-Monsieur": [5, 6, 3, 5],
                "Mondor": [8, 6, 8, 6],
                "Bœuf Bourguignon": [10, 8, 7, 8],
            },
            ["Bœuf Bourguignon"] + [None] * 8,
            [0] + [None] * 8,
            dernier="Bœuf Bourguignon en A1.",
        )
        restauree = Manche.restaurer(json.loads(json.dumps(ancien.sauvegarde())))
        self.assertEqual(restauree.plateau[0], "Bœuf bourguignon")
        self.assertEqual(restauree.mains[0], ["Croque-monsieur", "Mont d’Or"])
        self.assertEqual(restauree.dernier, "Bœuf bourguignon en A1.")
        restauree.jouer_tour(20, "Croque-monsieur gratiné", 1)
        self.assertEqual(restauree.plateau[1], "Croque-monsieur gratiné")
        self.assertEqual(restauree.valeurs["Croque-monsieur gratiné"], [5, 6, 3, 5])
        self.assertEqual(restauree.valeurs["Croque-monsieur"], [5, 5, 3, 3])
        self.assertEqual(Manche.restaurer(restauree.sauvegarde()), restauree)

    def test_main_privee_et_plateau_ont_le_meme_bandeau(self) -> None:
        from PIL import Image, ImageColor, ImageStat

        from bot.visuels import IVOIRE, PORCELAINE, image_plateau

        partie = Manche.nouvelle(11, 22)
        for camp in (0, 1):
            partie.jouer(partie.joueurs[camp], partie.mains[camp][0], camp * 8)
        noms = ["Paul", "Philippe"]
        for camp in (0, 1):
            with Image.open(image_plateau(partie, noms, camp)) as image:
                couleur = ImageColor.getrgb(PORCELAINE[camp][0])
                self.assertEqual(image.size, (1152, 816))
                # La couleur est mesurée en haut du bandeau, au-dessus du symbole du camp.
                # La première carte en main est en (126, 660), celles du plateau en A1 et C3.
                for x, y, attendu in [
                    (126 + 7, 660 + 5, couleur),
                    (303 + camp * 370 + 7, 143 + camp * 312 + 5, couleur),
                    (310, 670, ImageColor.getrgb(IVOIRE)),
                ]:
                    mediane = ImageStat.Stat(image.crop((x, y, x + 8, y + 2))).median
                    self.assertLessEqual(max(abs(a - b) for a, b in zip(mediane, attendu)), 8)
        with Image.open(image_plateau(partie, noms)) as publique:
            self.assertEqual(publique.size, (1040, 625))

    def test_partage_du_plateau_sans_melanger_les_mains(self) -> None:
        from bot.visuels import dessiner_plateau, image_plateau

        partie = Manche.nouvelle(11, 22)
        noms = ["Paul", "Philippe"]
        partie.jouer(11, partie.mains[0][0], 4)
        commun = dessiner_plateau(partie, noms)
        avant = commun.tobytes()
        for camp in (0, 1, None):
            partage = image_plateau(partie, noms, camp, commun)
            distinct = image_plateau(partie, noms, camp)
            self.assertEqual(partage.read(), distinct.read())
            self.assertEqual(commun.tobytes(), avant)

    def test_changement_de_camp_visible_en_entrainement(self) -> None:
        from PIL import Image, ImageStat
        from PIL.ImageColor import getrgb

        from bot.visuels import PORCELAINE

        p = position_defi(0)
        for camp in (1, 0):
            if camp == 0:
                essayer(p, "Croissant", "B1")
            _, fichier = plateau_tutoriel("Éloïse", p, 0)
            with Image.open(BytesIO(fichier.fp.read())) as rendu:
                self.assertEqual(rendu.size, (1152, 816))
                couleur = ImageStat.Stat(rendu.crop((518, 303, 524, 307))).median
                attendu = getrgb(PORCELAINE[camp][0])
                self.assertLess(max(abs(a - b) for a, b in zip(couleur, attendu)), 40)
