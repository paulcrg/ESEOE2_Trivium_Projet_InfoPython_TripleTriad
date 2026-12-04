from functools import lru_cache
from io import BytesIO
from pathlib import Path
from unicodedata import normalize

from PIL import Image, ImageDraw, ImageFont

from bot.manche import CASES
from jeu.carte import Carte

CASSIS = 0xA87998
FOND = "#302130"
CREME = "#FFF3F5"
CAMPS = ("#274C70", "#79394C")
BORDS = ("#91C9FF", "#FFA7AF")


@lru_cache
def police(taille):
    return ImageFont.truetype(str(Path(__file__).resolve().parents[1] / "assets/polices/DejaVuSans.ttf"), taille)


def dessiner_carte(dessin, x, y, nom, valeurs, camp, etiquette):
    fond = CAMPS[camp] if camp is not None else "#50374F"
    bord = BORDS[camp] if camp is not None else "#A87998"
    dessin.rounded_rectangle((x, y, x + 224, y + 172), radius=13, fill=fond, outline=bord, width=3)
    etiquette = normalize("NFC", etiquette)
    if dessin.textlength(etiquette, font=police(15)) > 197:
        while etiquette and dessin.textlength(etiquette + "…", font=police(15)) > 197:
            etiquette = etiquette[:-1]
        etiquette += "…"
    dessin.text((x+12, y+7), etiquette, font=police(15), fill=CREME)
    if nom is None:
        return
    for valeur, (dx, dy) in zip(valeurs, ((112, 45), (203, 86), (112, 144), (21, 86))):
        dessin.text((x+dx, y+dy), Carte.formaterValeur(valeur), font=police(27), fill=CREME, anchor="mm")
    lignes = [""]
    for mot in nom.split():
        suite = (lignes[-1] + " " + mot).strip()
        if lignes[-1] and dessin.textlength(suite, font=police(18)) > 144:
            lignes.append(mot)
        else:
            lignes[-1] = suite
    dessin.multiline_text((x+112, y+86), "\n".join(lignes), font=police(18), fill=CREME,
                          anchor="mm", align="center", spacing=2)


def png(image):
    fichier = BytesIO()
    image.save(fichier, "PNG")
    fichier.seek(0)
    return fichier


def image_plateau(partie, pseudos):
    image = Image.new("RGB", (716, 560), FOND)
    dessin = ImageDraw.Draw(image)
    for i, nom in enumerate(partie.plateau):
        ligne, colonne = divmod(i, 3)
        camp = partie.camps[i]
        etiquette = CASES[i] if camp is None else f"{CASES[i]}  ·  {pseudos[camp]}"
        dessiner_carte(dessin, 10+colonne*236, 10+ligne*184, nom,
                       partie.valeurs.get(nom), camp, etiquette)
    return png(image)


def image_fiche(carte):
    image = Image.new("RGB", (245, 193), FOND)
    dessiner_carte(ImageDraw.Draw(image), 10, 10, carte.nom,
                   (carte.haut, carte.droite, carte.bas, carte.gauche), None, f"Niv. {carte.niveau}")
    return png(image)
