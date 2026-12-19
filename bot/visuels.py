from functools import lru_cache
from io import BytesIO
from pathlib import Path
from unicodedata import normalize

from PIL import Image, ImageDraw, ImageFont
from resvg_py import svg_to_bytes

from bot.manche import CASES, Manche
from jeu.carte import CATALOGUE_CARTES, Carte
from jeu.noms import cle_nom

ASSETS = Path(__file__).resolve().parents[1] / "assets"
CASSIS = 0xA87998
FOND = "#4C344A"
IVOIRE = "#FFF6E6"
ENCRE = "#302835"
VIDE = "#60475C"
TUILE = (300, 250)
LARGEUR_MAIN = 216
ESPACE = 12

# Bandeau, texte du bandeau, valeurs et contour.
PORCELAINE = (
    ("#174D61", "#FFF8E8", "#174D61", "#277088"),
    ("#77480E", "#FFF5DB", "#785018", "#D29434"),
)
NEUTRE = ("#593D54", "#FFF6E6", "#583952", "#A87998")


@lru_cache
def police(taille, gras=False):
    nom = "DejaVuSans-Bold.ttf" if gras else "DejaVuSans.ttf"
    return ImageFont.truetype(str(ASSETS / "polices" / nom), taille)


@lru_cache(maxsize=128)
def illustration(nom, taille=(204, 84)):
    chemin = ASSETS / "plats" / (cle_nom(nom).replace(" ", "-") + ".svg")
    if not chemin.is_file():
        return None  # Une carte personnalisée reste lisible par son nom et ses valeurs.
    octets = svg_to_bytes(svg_path=str(chemin), style_sheet="#legende { display: none; }",
                          skip_system_fonts=True)
    with Image.open(BytesIO(octets)) as source:
        dessin = source.convert("RGBA")
    dessin = dessin.crop(dessin.getchannel("A").getbbox())
    dessin.thumbnail(taille, Image.Resampling.LANCZOS)
    return dessin


def abreger(texte, fonte, largeur):
    texte = " ".join(normalize("NFC", texte).split())
    if fonte.getlength(texte) <= largeur:
        return texte
    while texte and fonte.getlength(texte + "…") > largeur:
        texte = texte[:-1]
    return texte + "…"


def dessiner_carte(image, x, y, nom, valeurs, camp, etiquette, position="", largeur_carte=300):
    d = ImageDraw.Draw(image)
    w, h = largeur_carte, TUILE[1]
    cadre = (x, y, x + w - 1, y + h - 1)
    if nom is None:
        d.rounded_rectangle(cadre, radius=17, fill=VIDE)
        d.text((x+15, y+9), position, font=police(20, True), fill="#E9DEE6")
        d.text((x+w//2, y+h//2), "+", font=police(40), fill="#D9C6D4", anchor="mm")
        return

    bandeau, texte, accent, bord = NEUTRE if camp is None else PORCELAINE[camp]
    d.rounded_rectangle(cadre, radius=17, fill=IVOIRE, outline=bord, width=4)
    if camp is None:
        d.rounded_rectangle((x+2, y+2, x+w-3, y+39), radius=15, fill=bandeau)
        d.rectangle((x+2, y+24, x+w-3, y+39), fill=bandeau)
        fonte = police(23, True)
        d.text((x+14, y+20), abreger(etiquette, fonte, w-26), font=fonte, fill=texte, anchor="lm")
    else:
        fonte = police(21, True)
        libelle = abreger(etiquette, fonte, 176)
        largeur = max(96, round(fonte.getlength(libelle)) + 45)
        d.line((x+4, y+38, x+w-5, y+38), fill=bord, width=2)
        d.polygon([(x+4, y+14), (x+7, y+8), (x+14, y+4), (x+largeur, y+4),
                   (x+largeur-9, y+34), (x+4, y+34)], fill=bandeau)
        if camp == 0:
            d.ellipse((x+13, y+13, x+24, y+24), fill=texte)
        else:
            d.polygon([(x+19, y+12), (x+26, y+19), (x+19, y+26), (x+12, y+19)], fill=texte)
        d.text((x+31, y+19), libelle, font=fonte, fill=texte, anchor="lm")
    if position:
        d.text((x+w-15, y+19), position, font=police(17, True), fill=bandeau, anchor="rm")

    for valeur, (dx, dy) in zip(valeurs, ((w//2, 64), (w-26, 128), (w//2, 224), (26, 128))):
        d.text((x+dx, y+dy), Carte.formaterValeur(valeur), font=police(43 if camp is not None else 35, True),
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


@lru_cache(maxsize=1)
def fond_partie():
    with Image.open(ASSETS / "plateau" / "cassis-trame.png") as fond:
        return fond.convert("RGB")


@lru_cache(maxsize=128)
def tuile_de_jeu(largeur, nom, valeurs, camp, etiquette, position):
    # Même dessin pour la main et le plateau. Seule la taille change.
    base = 364 if largeur == LARGEUR_MAIN else TUILE[0]
    tuile = Image.new("RGBA", (base, TUILE[1]))
    dessiner_carte(tuile, 0, 0, nom, valeurs, camp, etiquette, position, base)
    hauteur = round(largeur * TUILE[1] / base)
    return tuile.resize((largeur, hauteur), Image.Resampling.LANCZOS)


def placer_carte(image, x, y, largeur, nom, valeurs, camp, etiquette, position=""):
    tuile = tuile_de_jeu(largeur, nom, tuple(valeurs), camp, etiquette, position)
    image.paste(tuile, (x, y), tuile)


def titre_partie(partie, pseudos):
    duel = " vs ".join(pseudos)
    return f"{duel} ({partie.niveau_ia})" if partie.niveau_ia else duel


def precharger_visuels():
    # Chaque plat est converti en image une seule fois, avant les premiers clics.
    fond_partie()
    for carte in CATALOGUE_CARTES:
        illustration(carte.nom)


@lru_cache(maxsize=9)
def case_vide(case):
    ligne, colonne = divmod(case, 3)
    x, y = 247 + colonne * 185, 143 + ligne * 156
    tuile = fond_partie().crop((x, y, x + 177, y + 148))
    dessin = ImageDraw.Draw(tuile)
    dessin.rounded_rectangle((0, 0, 176, 147), 10, fill="#50364E", outline="#78566E")
    dessin.text((13, 20), CASES[case], font=police(18, True), fill="#E1C4D6", anchor="lm")
    dessin.text((88, 74), "+", font=police(23), fill="#BA9CB2", anchor="mm")
    return tuile


def reperes(dessin: ImageDraw.ImageDraw, partie) -> None:
    """Le dernier coup reste lisible même si le joueur arrive après la pose."""
    if partie.derniere_case is None:
        return
    menthe = "#8DE8C5"
    for case in [partie.derniere_case, *partie.retournees]:
        l, c = divmod(case, 3)
        x, y = 247 + c * 185, 143 + l * 156
        couleur = IVOIRE if case == partie.derniere_case else menthe
        dessin.rounded_rectangle((x-3, y-3, x+179, y+150), 12, outline=couleur, width=3)


@lru_cache(maxsize=48)
def etiquette_score(camp: int, points: int, nom: str) -> Image.Image:
    # Un même score peut rester affiché plusieurs tours ou revenir après une reprise.
    x = (118, 922)[camp]
    couleur = ("#96E2F0", "#FFD080")[camp]
    image = fond_partie().crop((x-110, 300, x+110, 490))
    dessin = ImageDraw.Draw(image)
    dessin.text((112, 69), str(points), font=police(104, True), anchor="mm",
                fill="#332034", stroke_width=6, stroke_fill="#332034")
    dessin.text((110, 67), str(points), font=police(104, True), anchor="mm", fill=couleur)
    dessin.rounded_rectangle((27, 132, 193, 137), radius=2, fill=couleur)
    dessin.text((110, 163), abreger(nom, police(22, True), 200), font=police(22, True),
                fill=IVOIRE, anchor="mm", stroke_width=3, stroke_fill="#372137")
    return image


def progression(dessin: ImageDraw.ImageDraw, partie) -> None:
    for numero in range(9):
        x = 770 + numero * 27
        couleur = "#735269"
        if numero < partie.coups:
            couleur = "#AF7E9F"
        elif numero == partie.coups:
            couleur = "#FFDEEF"
        dessin.rounded_rectangle((x, 108, x + 21, 115), 2, fill=couleur)
    mode = "Solo   /   " + partie.niveau_ia if partie.niveau_ia else "Duel"
    visibilite = "Open" if "open" in partie.options else "Classique"
    dessin.text((30, 113), f"{mode}   ·   {visibilite}", font=police(21, True), fill=IVOIRE, anchor="lm")


def dessiner_plateau(partie, pseudos, exercice=None):
    """La grille commune ne contient jamais de carte en main."""
    image = fond_partie().crop((0, 0, 1040, 625))
    dessin = ImageDraw.Draw(image)
    tour = min(partie.coups + 1, 9)
    statut = "FIN" if partie.coups == 9 else "TOUR"
    if exercice:
        dessin.text((1008, 48), f"DÉFI   {exercice}", font=police(25, True), fill=IVOIRE, anchor="rm")
        dessin.text((30, 112), "Entraînement   ·   " + ("Plus" if "plus" in partie.options else "Classique"),
                    font=police(21, True), fill=IVOIRE, anchor="lm")
    else:
        dessin.text((1008, 28), statut, font=police(15, True), fill="#F4D4E1", anchor="rm")
        dessin.text((1008, 59), f"{tour:02} / 09", font=police(27, True), fill=IVOIRE, anchor="rm")
        progression(dessin, partie)
    for camp, x in enumerate((8, 812)):
        points = partie.camps.count(camp) if exercice else partie.score(camp)
        image.paste(etiquette_score(camp, points, pseudos[camp]), (x, 300))
        libelle = "SUR LA GRILLE" if exercice else ("SCORE FINAL" if partie.coups == 9 else "SCORE")
        dessin.text((x+110, 269), libelle,
                    font=police(17, True), fill=IVOIRE, anchor="mm", stroke_width=2, stroke_fill=FOND)

    for case, nom in enumerate(partie.plateau):
        ligne, colonne = divmod(case, 3)
        x = 247 + colonne * 185
        y = 143 + ligne * 156
        camp = partie.camps[case]
        if nom is None:
            image.paste(case_vide(case), (x, y))
        else:
            placer_carte(image, x, y, 177, nom, partie.valeurs[nom], camp, pseudos[camp], CASES[case])

    reperes(dessin, partie)
    return image


@lru_cache(maxsize=2)
def fond_prive(open_actif: bool) -> Image.Image:
    # Une rangée de 192 px par main. On élargit seulement les motifs latéraux.
    largeur, haut = (1344, 324) if open_actif else (1152, 132)
    fond = fond_partie()
    image = Image.new("RGB", (largeur, haut + 492 + 192), "#291D2C")
    milieu = fond.crop((460, 0, 765, 132))
    image.paste(milieu.resize((largeur - 735, 132)), (460, 0))
    marge = (largeur - 574) // 2
    for gauche, x in ((0, 0), (807, largeur - marge)):
        bord = fond.crop((gauche, 132, gauche + 233, 624))
        image.paste(bord.resize((marge, 492)), (x, haut))
    d = ImageDraw.Draw(image)
    if open_actif:
        d.line((0, haut - 2, largeur, haut - 2), fill="#91647F", width=2)
    d.line((0, haut + 492, largeur, haut + 492), fill="#91647F", width=2)
    return image


def rangee(image: Image.Image, partie: Manche, camp: int, y: int, largeur: int,
           adversaire: str | None = None) -> None:
    main = partie.mains[camp]
    debut = (image.width - len(main) * (largeur + ESPACE) + ESPACE) // 2
    for i, nom in enumerate(main):
        x = debut + i * (largeur + ESPACE)
        etiquette = adversaire if adversaire is not None else f"Carte {i+1}"
        placer_carte(image, x, y, largeur, nom, partie.valeurs[nom], camp, etiquette)


def vue_privee(plateau: Image.Image, partie: Manche, pseudos: list[str], camp: int,
               exercice=False) -> Image.Image:
    open_actif = "open" in partie.options
    image = fond_prive(open_actif).copy()
    haut = 324 if open_actif else 132
    marge = (image.width - 574) // 2
    # Garder le bandeau et la grille à leur taille d’origine dans les deux modes.
    image.paste(plateau.crop((0, 0, 460, 132)), (0, 0))
    image.paste(plateau.crop((765, 0, 1040, 132)), (image.width - 275, 0))
    image.paste(plateau.crop((233, 132, 807, 624)), (marge, haut))
    d = ImageDraw.Draw(image)
    for joueur, x in enumerate((marge // 2, image.width - marge // 2)):
        couleur = ("#96E2F0", "#FFD080")[joueur]
        points = str(partie.camps.count(joueur) if exercice else partie.score(joueur))
        libelle = "SUR LA GRILLE" if exercice else ("SCORE FINAL" if partie.coups == 9 else "SCORE")
        d.text((x, haut + 126), libelle, font=police(19, True), fill=IVOIRE, anchor="mm",
               stroke_width=2, stroke_fill=FOND)
        d.text((x, haut + 232), points, font=police(114, True), anchor="mm", fill=couleur,
               stroke_width=5, stroke_fill="#332034")
        d.rounded_rectangle((x-100, haut+304, x+100, haut+310), radius=3, fill=couleur)
        nom = abreger(pseudos[joueur], police(27, True), marge - 40)
        d.text((x, haut + 339), nom, font=police(27, True), anchor="mm", fill=IVOIRE,
               stroke_width=3, stroke_fill="#372137")

    lignes = [(camp, haut + 492)]
    if open_actif:
        lignes.insert(0, (1 - camp, 132))
    for joueur, y in lignes:
        nom = pseudos[joueur] if joueur != camp else None
        couleur = ("#96E2F0", "#FFD080")[joueur] if nom else IVOIRE
        titre = f"Main de {nom}" if nom is not None else "Ta main"
        n = len(partie.mains[joueur])
        if n == 0 and partie.coups == 9:
            if partie.score(0) == 5:
                resultat = "Mort subite" if "mort" in partie.options else "Égalité"
            else:
                gagnant = 0 if partie.score(0) > 5 else 1
                resultat = "Victoire de " + pseudos[gagnant]
            fonte = police(38, True)
            d.text((image.width//2, y+96), abreger(resultat, fonte, image.width-80),
                   font=fonte, fill=IVOIRE, anchor="mm")
            continue
        texte = f"{n} CARTE" if n == 1 else f"{n} CARTES"
        d.text((30, y+18), abreger(titre, police(25, True), image.width-260),
               font=police(25, True), fill=couleur, anchor="lm")
        d.text((image.width-30, y+18), texte, font=police(17, True), fill=couleur, anchor="rm")
        rangee(image, partie, joueur, y+36, LARGEUR_MAIN, nom)
    return image


def image_plateau(partie: Manche, pseudos: list[str], camp_main: int | None = None,
                  plateau: Image.Image | None = None, *, exercice=None) -> BytesIO:
    if plateau is None:
        plateau = dessiner_plateau(partie, pseudos, exercice)
    # Le message public ne reçoit jamais les mains, même en Open.
    image = plateau if camp_main is None else vue_privee(plateau, partie, pseudos, camp_main, bool(exercice))
    fichier = BytesIO()
    image.save(fichier, "JPEG", quality=81, subsampling=1, optimize=True)
    fichier.seek(0)
    return fichier


@lru_cache(maxsize=64)
def fiche_png(nom, valeurs, niveau):
    image = Image.new("RGB", (720, 526), FOND)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((14, 14, 705, 511), 26, fill=IVOIRE, outline="#C690AE", width=4)
    d.polygon([(18, 45), (222, 45), (200, 96), (18, 96)], fill=FOND)
    d.text((43, 69), f"NIVEAU  {niveau}", font=police(24, True), fill=IVOIRE, anchor="lm")
    d.text((663, 69), "T R I V I U M", font=police(19, True), fill=FOND, anchor="rm")
    plat = illustration(nom, (418, 208))
    if plat is not None:
        image.paste(plat, (360-plat.width//2, 222-plat.height//2), plat)
    for valeur, (x, y) in zip(valeurs, ((360, 77), (634, 224), (360, 370), (86, 224))):
        d.text((x, y), Carte.formaterValeur(valeur), font=police(74, True), fill=FOND, anchor="mm")
    d.line((54, 426, 666, 426), fill="#D6B2C7", width=2)
    fonte = police(35, True)
    if fonte.getlength(nom) > 610:
        fonte = police(30, True)
    d.text((360, 464), abreger(nom, fonte, 610), font=fonte, fill=ENCRE, anchor="mm")
    return png(image).getvalue()


def image_fiche(carte):
    # Discord ferme le fichier après envoi. Chaque demande a son propre flux.
    valeurs = (carte.haut, carte.droite, carte.bas, carte.gauche)
    return BytesIO(fiche_png(carte.nom, valeurs, carte.niveau))
