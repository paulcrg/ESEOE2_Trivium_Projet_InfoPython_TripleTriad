"""Trois défis pour apprendre à capturer des cartes."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import discord

from bot.catalogue import PAR_NOM, valeurs_chiffrees
from bot.manche import CASES, COTES, Manche
from bot.navigation import Bouton, ajouter_menu, ouvrir
from bot.visuels import CASSIS, image_plateau
from jeu.regles import resoudre


@dataclass(frozen=True)
class Defi:
    """
    Objet représentant un exercice de capture à résoudre en un coup

    Attributs : titre -> str
                objectif -> str
                indice -> str
                cibles -> dict[str, str]
                main -> tuple[str, ...]
                options -> tuple[str, ...]
    """

    titre: str
    objectif: str
    indice: str
    cibles: dict[str, str]
    main: tuple[str, ...]
    options: tuple[str, ...] = ()


DEFIS = (
    Defi(
        "Première prise",
        "Capture la Baguette en B2.",
        "Depuis B1, ton côté droit affronte le 3 à gauche de la Baguette.",
        {"B2": "Baguette"},
        ("Croissant", "Frites"),
    ),
    Defi(
        "Double prise",
        "Retourne les deux plats en un coup.",
        "Depuis B2, compare le haut et la gauche de ton plat aux deux valeurs en face.",
        {"A2": "Burger", "B1": "Tiramisu"},
        ("Crêpe", "Raclette"),
    ),
    Defi(
        "Combo Plus",
        "Capture trois plats avec la règle Plus.",
        "En B2, cherche deux sommes égales. Les deux cartes retournées pourront attaquer A1.",
        {"A1": "Baguette", "A2": "Burger", "B1": "Raclette"},
        ("Frites", "Tiramisu"),
        ("plus",),
    ),
)


def position_defi(numero: int) -> Manche:
    """Place les cartes de départ du défi."""
    defi = DEFIS[numero]
    valeurs = {
        nom: [getattr(PAR_NOM[nom], cote) for cote in COTES] for nom in (*defi.main, *defi.cibles.values())
    }
    p = Manche([1, 0], [list(defi.main), []], valeurs, [None] * 9, [None] * 9, options=list(defi.options))
    for case, nom in defi.cibles.items():
        i = CASES.index(case)
        p.plateau[i], p.camps[i] = nom, 1
    return p


def essayer(p: Manche, nom: str, case: str) -> tuple[bool, str]:
    """Joue le coup proposé et indique si toutes les cibles ont été capturées."""
    i = CASES.index(case)
    if nom not in p.mains[0] or p.plateau[i] is not None:
        raise ValueError("Coup indisponible.")
    contacts: list[str] = []
    prises = resoudre(p.plateau, p.camps, p.valeurs, nom, i, 0, p.options, contacts)
    p.mains[0].remove(nom)
    p.plateau[i], p.camps[i] = nom, 0
    p.derniere_case, p.retournees = i, list(prises)
    for cible in prises:
        p.camps[cible] = 0
    detail = "\n".join(contacts) or "Aucun côté en contact. Les diagonales ne comptent pas."
    return 1 not in p.camps, detail


def plateau_tutoriel(pseudo: str, p: Manche, numero: int) -> tuple[discord.Embed, discord.File]:
    """Prépare le plateau et le texte du défi pour Discord."""
    noms = [pseudo, "Trivium Bot"]
    image = image_plateau(p, noms, 0, exercice=f"{numero + 1} / {len(DEFIS)}")
    cartes = [
        f"{CASES[i]} {nom} ({noms[p.camp_de(i)]}) · {valeurs_chiffrees(p.valeurs[nom])}"
        for i, nom in enumerate(p.plateau)
        if nom
    ]
    cartes.extend(f"En main {nom} · {valeurs_chiffrees(p.valeurs[nom])}" for nom in p.mains[0])
    description = ". ".join(cartes)
    fichier = discord.File(image, filename="exercice.jpg", description=description)
    embed = discord.Embed(title=f"Défi {numero + 1}/{len(DEFIS)} · {DEFIS[numero].titre}", colour=CASSIS)
    embed.set_image(url="attachment://exercice.jpg")
    return embed, fichier


async def ouvrir_entrainement(
    interaction: discord.Interaction, numero: int = 0, coup: tuple[str, str] | None = None
) -> None:
    """Affiche le défi ou le résultat du coup joué."""
    p = position_defi(numero)
    defi = DEFIS[numero]
    if coup:
        gagne, detail = essayer(p, *coup)
        titre = "Défi réussi !" if gagne else "Essaie encore"
        texte = f"**{titre}** · {coup[0]} en {coup[1]}\n{detail}"
    else:
        texte = f"**{defi.objectif}** Choisis un plat puis une case."
    embed, fichier = await asyncio.to_thread(plateau_tutoriel, interaction.user.display_name, p, numero)
    await ouvrir(interaction, texte, embed=embed, fichier=fichier, vue=Entrainement(numero, fini=bool(coup)))


class Entrainement(discord.ui.View):
    """
    Menu permettant de choisir une carte puis une case pour résoudre un défi
    """

    def __init__(self, numero: int = 0, selection: str | None = None, fini: bool = False) -> None:
        super().__init__(timeout=300)
        defi = DEFIS[numero]

        def action(
            label: str,
            fonction: Callable[[discord.Interaction], Awaitable[None]],
            ligne: int,
            style: discord.ButtonStyle = discord.ButtonStyle.secondary,
            bloque: bool = False,
        ) -> None:
            bouton = Bouton(label=label, row=ligne, style=style, disabled=bloque)

            async def clic(interaction: discord.Interaction) -> None:
                if self.is_finished():
                    await interaction.response.defer()
                    return
                self.stop()
                await fonction(interaction)

            bouton.action = clic
            self.add_item(bouton)

        async def recommencer(interaction: discord.Interaction) -> None:
            await ouvrir_entrainement(interaction, numero)

        async def suivant(interaction: discord.Interaction) -> None:
            await ouvrir_entrainement(interaction, (numero + 1) % len(DEFIS))

        async def indice(interaction: discord.Interaction) -> None:
            await interaction.response.edit_message(
                content=f"**{defi.objectif}**\nIndice · {defi.indice}", view=Entrainement(numero, selection)
            )

        if fini:
            action("Réessayer", recommencer, 0)
            action(
                "Défi suivant" if numero + 1 < len(DEFIS) else "Premier défi",
                suivant,
                0,
                discord.ButtonStyle.primary,
            )
        elif selection:
            for i, case in enumerate(CASES):

                async def poser(interaction: discord.Interaction, cible: str = case) -> None:
                    await ouvrir_entrainement(interaction, numero, (selection, cible))

                action(case, poser, i // 3, bloque=case in defi.cibles)
            action("Changer de plat", recommencer, 3)
            action("Indice", indice, 3)
        else:
            for i, plat in enumerate(defi.main, 1):

                async def choisir(interaction: discord.Interaction, nom: str = plat) -> None:
                    valeurs = position_defi(numero).valeurs[nom]
                    await interaction.response.edit_message(
                        content=f"**{defi.objectif}**\n{nom} · {valeurs_chiffrees(valeurs)} · Choisis une case.",
                        view=Entrainement(numero, nom),
                    )

                action(f"{i} · {plat}", choisir, 0, discord.ButtonStyle.primary)
            action("Indice", indice, 1)
            action("Autre défi", suivant, 1)
        ajouter_menu(self, 3 if selection else 1)
