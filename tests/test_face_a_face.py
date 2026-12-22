"""Contrôles du rendu JPEG que Discord reçoit en Open et en Classique."""

import unittest
from unittest.mock import patch

from PIL import Image

from bot import visuels
from bot.manche import Manche


class FaceAFace(unittest.TestCase):
    def setUp(self) -> None:
        self.partie = Manche.nouvelle(11, 22, options=["open"])
        self.noms = ["Paul", "Philippe"]

    def test_deux_mains_et_scores_fixes_pour_les_deux_joueurs(self) -> None:
        partie = self.partie
        grille = visuels.dessiner_plateau(partie, self.noms)
        avant = grille.tobytes()
        for camp in (0, 1):
            with patch.object(visuels, "placer_carte", wraps=visuels.placer_carte) as placer:
                fichier = visuels.image_plateau(partie, self.noms, camp, grille)
            appels = [appel.args for appel in placer.call_args_list]
            self.assertEqual(len(appels), 10)
            for ligne, joueur in ((appels[:5], 1 - camp), (appels[5:], camp)):
                self.assertEqual([a[4] for a in ligne], partie.mains[joueur])
                self.assertTrue(all(a[6] == joueur for a in ligne))
                self.assertTrue(all(a[1] + a[3] < b[1] for a, b in zip(ligne, ligne[1:])))
                self.assertGreaterEqual(ligne[0][1], 0)
                self.assertLessEqual(ligne[-1][1] + ligne[-1][3], 1344)
            self.assertLess(appels[0][2], appels[5][2])
            self.assertEqual([a[7] for a in appels[5:]], [f"Carte {i}" for i in range(1, 6)])
            with Image.open(fichier) as image:
                self.assertEqual(image.size, (1344, 1008))
                self.assertEqual(image.format, "JPEG")
                centre = image.crop((0, 330, 1344, 810)).tobytes()
                if camp == 0:
                    reference = centre
                else:
                    self.assertEqual(centre, reference)
        self.assertEqual(grille.tobytes(), avant)

    def test_aucune_fuite_vers_le_public_ou_le_mode_classique(self) -> None:
        p = self.partie
        for opt in ("open", "cache"):
            p.options = [opt]
            avant = visuels.image_plateau(p, self.noms).getvalue()
            prive = visuels.image_plateau(p, self.noms, 0).getvalue()
            p.mains[1].reverse()
            self.assertEqual(avant, visuels.image_plateau(p, self.noms).getvalue())
            self.assertEqual(prive == visuels.image_plateau(p, self.noms, 0).getvalue(), opt == "cache")

    def test_format_stable_jusqua_la_derniere_carte(self) -> None:
        p = self.partie
        noms = ["Éloïse" * 6, "Trivium Bot"]
        for tour in range(10):
            for mode, taille in (("open", (1344, 1008)), ("cache", (1152, 816))):
                p.options = [mode]
                for camp in (0, 1):
                    with self.subTest(tour=tour, mode=mode, camp=camp):
                        with Image.open(visuels.image_plateau(p, noms, camp)) as image:
                            self.assertEqual(image.size, taille)
                            image.verify()
            if tour < 9:
                p.jouer_tour(p.joueurs[p.tour], *p.choix()[0])
        self.assertEqual([len(main) for main in p.mains], [0, 1])
