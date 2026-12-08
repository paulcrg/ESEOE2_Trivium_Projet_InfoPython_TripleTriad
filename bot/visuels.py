from functools import lru_cache
from io import BytesIO
from pathlib import Path
from unicodedata import normalize

from PIL import Image, ImageDraw, ImageFont
from resvg_py import svg_to_bytes

from bot.manche import CASES
from jeu.carte import Carte
from jeu.noms import cle_nom

ASSETS = Path(__file__).resolve().parents[1] / "assets"
CASSIS = 0xA87998
FOND = "#4C344A"
IVOIRE = "#FFF6E6"
ENCRE = "#302835"
VIDE = "#60475C"
TUILE = (300, 250)
MARGE = 16
ESPACE = 12

# Bandeau, texte du bandeau, valeurs et contour.
PORCELAINE = (
    ("#174D61", "#FFFFFF", "#174D61", "#277088"),
    ("#F1BF65", "#38260C", "#785018", "#D29434"),
)
NEUTRE = ("#593D54", "#FFF6E6", "#583952", "#A87998")


@lru_cache
def police(taille, gras=False):
    nom = "DejaVuSans-Bold.ttf" if gras else "DejaVuSans.ttf"
    return ImageFont.truetype(str(ASSETS / "polices" / nom), taille)


@lru_cache(maxsize=128)
def illustration(nom):
    chemin = ASSETS / "plats" / (cle_nom(nom).replace(" ", "-") + ".svg")
    if not chemin.is_file():
        return None  # Une carte personnalisée reste lisible par son nom et ses valeurs.
    octets = svg_to_bytes(svg_path=str(chemin), style_sheet="#legende { display: none; }",
                          skip_system_fonts=True)
    with Image.open(BytesIO(octets)) as source:
        dessin = source.convert("RGBA")
    dessin = dessin.crop(dessin.getchannel("A").getbbox())
    dessin.thumbnail((216, 91), Image.Resampling.LANCZOS)
    return dessin


def abreger(texte, fonte, largeur):
    texte = " ".join(normalize("NFC", texte).split())
    if fonte.getlength(texte) <= largeur:
        return texte
    while texte and fonte.getlength(texte + "…") > largeur:
        texte = texte[:-1]
    return texte + "…"


def dessiner_carte(image, x, y, nom, valeurs, camp, etiquette, position=""):
    d = ImageDraw.Draw(image)
    w, h = TUILE
    cadre = (x, y, x + w - 1, y + h - 1)
    if nom is None:
        d.rounded_rectangle(cadre, radius=17, fill=VIDE)
        d.text((x+15, y+9), position, font=police(20, True), fill="#E9DEE6")
        d.text((x+w//2, y+h//2), "+", font=police(40), fill="#D9C6D4", anchor="mm")
        return

    bandeau, texte, accent, bord = NEUTRE if camp is None else PORCELAINE[camp]
    d.rounded_rectangle(cadre, radius=17, fill=IVOIRE, outline=bord, width=4)
    d.rounded_rectangle((x+2, y+2, x+w-3, y+39), radius=15, fill=bandeau)
    d.rectangle((x+2, y+24, x+w-3, y+39), fill=bandeau)
    if camp == 0:
        d.ellipse((x+13, y+13, x+28, y+28), fill=texte)
    elif camp == 1:
        d.polygon([(x+20, y+10), (x+30, y+20), (x+20, y+30), (x+10, y+20)], fill=texte)
    debut = 38 if camp is not None else 14
    fonte = police(23, True)
    d.text((x+debut, y+20), abreger(etiquette, fonte, w-debut-(61 if position else 12)),
           font=fonte, fill=texte, anchor="lm")
    if position:
        d.text((x+w-13, y+20), position, font=police(19, True), fill=texte, anchor="rm")

    for valeur, (dx, dy) in zip(valeurs, ((150, 61), (274, 128), (150, 224), (26, 128))):
        d.text((x+dx, y+dy), Carte.formaterValeur(valeur), font=police(35, True),
               fill=accent, anchor="mm")
    plat = illustration(nom)
    if plat is not None:
        image.paste(plat, (x+(w-plat.width)//2, y+127-plat.height//2), plat)
    fonte = police(22, True)
    for taille in range(22, 14, -1):
        fonte = police(taille, True)
        if fonte.getlength(nom) <= w-18:
            break
    d.text((x+w//2, y+187), abreger(nom, fonte, w-18), font=fonte, fill=ENCRE, anchor="mm")


def png(image):
    fichier = BytesIO()
    image.save(fichier, "PNG")
    fichier.seek(0)
    return fichier


def image_grille(plateau, valeurs, camps, pseudos):
    w, h = TUILE
    image = Image.new("RGB", (3*w+2*(MARGE+ESPACE), 3*h+2*(MARGE+ESPACE)), FOND)
    for i, nom in enumerate(plateau):
        ligne, colonne = divmod(i, 3)
        camp = camps[i]
        dessiner_carte(image, MARGE+colonne*(w+ESPACE), MARGE+ligne*(h+ESPACE),
                       nom, valeurs.get(nom), camp, pseudos[camp] if camp is not None else "", CASES[i])
    return png(image)


@lru_cache(maxsize=1)
def fond_partie():
    with Image.open(ASSETS / "plateau" / "cassis-trame.png") as fond:
        return fond.convert("RGB")


@lru_cache(maxsize=128)
def tuile_de_jeu(largeur, nom, valeurs, camp, etiquette, position):
    # Même dessin pour la main et le plateau. Seule la taille change.
    tuile = Image.new("RGBA", TUILE)
    dessiner_carte(tuile, 0, 0, nom, valeurs, camp, etiquette, position)
    hauteur = round(largeur * TUILE[1] / TUILE[0])
    return tuile.resize((largeur, hauteur), Image.Resampling.LANCZOS)


def placer_carte(image, x, y, largeur, nom, valeurs, camp, etiquette, position=""):
    tuile = tuile_de_jeu(largeur, nom, tuple(valeurs), camp, etiquette, position)
    image.paste(tuile, (x, y), tuile)


def image_plateau(partie, pseudos, camp_main=None, selection=None):
    if camp_main is None:
        image = fond_partie().crop((0, 0, 1040, 625))
    else:
        image = fond_partie().copy()
    dessin = ImageDraw.Draw(image)
    tour = min(partie.coups + 1, 9)
    statut = "FIN" if partie.coups == 9 else "TOUR"
    dessin.text((1008, 28), statut, font=police(15, True), fill="#F4D4E1", anchor="rm")
    dessin.text((1008, 59), f"{tour:02} / 09", font=police(27, True), fill=IVOIRE, anchor="rm")
    noms = [abreger(nom, police(22, True), 315) for nom in pseudos]
    dessin.text((29, 113), "  vs  ".join(noms), font=police(22, True), fill=IVOIRE, anchor="lm")
    for numero in range(9):
        x = 770 + numero * 27
        couleur = "#735269"
        if numero < partie.coups:
            couleur = "#AF7E9F"
        elif numero == partie.coups:
            couleur = "#FFDEEF"
        dessin.rounded_rectangle((x, 108, x + 21, 115), 2, fill=couleur)

    for case, nom in enumerate(partie.plateau):
        ligne, colonne = divmod(case, 3)
        x = 247 + colonne * 185
        y = 143 + ligne * 156
        camp = partie.camps[case]
        if nom is None:
            couleur = "#644158" if selection else "#50364E"
            bord = "#B789A5" if selection else "#78566E"
            dessin.rounded_rectangle((x, y, x + 176, y + 147), 10, fill=couleur, outline=bord)
            dessin.text((x+13, y+20), CASES[case], font=police(18, True), fill="#E1C4D6", anchor="lm")
            dessin.text((x+88, y+74), "+", font=police(23), fill="#BA9CB2", anchor="mm")
        else:
            placer_carte(image, x, y, 177, nom, partie.valeurs[nom], camp, pseudos[camp], CASES[case])

    if camp_main is not None:
        main = partie.mains[camp_main]
        dessin.text((30, 653), "Ta main", font=police(29, True), fill=IVOIRE, anchor="lm")
        unite = "CARTE" if len(main) == 1 else "CARTES"
        dessin.text((1009, 653), f"{len(main)} {unite}", font=police(16, True), fill="#F4D4E1", anchor="rm")
        if main:
            largeur = min(233, (image.width - 56 - 12 * (len(main)-1)) // len(main))
            debut = (image.width - len(main) * largeur - (len(main)-1) * 12) // 2
            for i, nom in enumerate(main):
                x = debut + i * (largeur + 12)
                if nom == selection:
                    bas = 678 + round(largeur * TUILE[1] / TUILE[0])
                    dessin.rounded_rectangle((x-3, 675, x+largeur+2, bas+2), 14, outline="#F4D4E1", width=3)
                placer_carte(image, x, 678, largeur, nom, partie.valeurs[nom], camp_main, f"Carte {i+1}")
    fichier = BytesIO()
    image.save(fichier, "JPEG", quality=92, subsampling=0)
    fichier.seek(0)
    return fichier


def image_fiche(carte):
    w, h = TUILE
    image = Image.new("RGB", (w+2*MARGE, h+2*MARGE), FOND)
    dessiner_carte(image, MARGE, MARGE, carte.nom,
                   (carte.haut, carte.droite, carte.bas, carte.gauche), None, f"Niveau {carte.niveau}")
    return png(image)
