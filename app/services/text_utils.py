"""Pomocné funkcie pre prácu s textom."""

import re


def same_name(first, second):
    """Zhodujú sa dva názvy bez ohľadu na veľkosť písmen a okolité
    medzery?

    Používa ``casefold`` v Pythone namiesto SQL ``lower()``: SQLite
    pozná veľké/malé písmená len pre ASCII, takže "Štandard" a
    "štandard" by databáza považovala za rôzne názvy.
    """

    return (first or "").strip().casefold() == (second or "").strip().casefold()


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_NUMBER_LIKE = re.compile(r"^[+-]?[\d\s.,]+$")


def safe_cell(value):
    """Ošetrí hodnotu pre export do CSV/XLSX proti vloženiu vzorca
    (formula injection).

    Text začínajúci na ``=``, ``+``, ``-``, ``@`` (alebo tabulátor /
    návrat vozíka) by Excel a LibreOffice spustili ako vzorec - napr.
    meno zamestnanca ``=HYPERLINK(...)``. Takému textu sa pridá na
    začiatok apostrof, čím sa zobrazí ako obyčajný text. Čísla a texty
    vyzerajúce ako číslo (napr. ``-1,50``) ostávajú bez zmeny.
    """

    if not isinstance(value, str) or not value:
        return value

    if value.startswith(_FORMULA_PREFIXES) and not _NUMBER_LIKE.match(value):
        return "'" + value

    return value
