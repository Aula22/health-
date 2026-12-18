"""Small text helpers."""
import unicodedata


def fold(value: str) -> str:
    """Accent-insensitive, case-insensitive form used for sorting and searching.

    "Côte d'Ivoire" -> "cote d'ivoire". Stored in countries.sort_name so ordering
    and search behave the same on every database collation.
    """
    decomposed = unicodedata.normalize("NFKD", value)
    return decomposed.encode("ascii", "ignore").decode("ascii").casefold().strip()
