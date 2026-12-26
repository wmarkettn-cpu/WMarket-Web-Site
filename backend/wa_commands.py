"""Order commands the shop sends from its phone, on WhatsApp: « CONFIRMER WM-123456 ».

Only the numbers of Admin > WhatsApp > Configuration may use them (none by default). This module reads the text and holds
the rules; server.py applies them, with the same stock, loyalty and notification rules as the back-office.
"""
import re
import unicodedata
from typing import Optional

# word -> (new status, statuses it may start from). None = only read the order
ACTIONS: dict[str, tuple] = {
    "CONFIRMER": ("confirmee", ("en_attente",)),
    "REFUSER": ("annulee", ("en_attente", "confirmee", "en_preparation")),
    "PREPARATION": ("en_preparation", ("confirmee",)),
    "EXPEDIER": ("expediee", ("confirmee", "en_preparation")),
    "STATUT": (None, ()),
}
HELP = ("Commandes possibles :\n" + "\n".join(f"{word} WM-123456" for word in ACTIONS))


def parse(text: str) -> Optional[tuple[str, str]]:
    """(action, order number). The number is empty when only the word is right; None when it is not a command."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().upper().strip()
    word, _, rest = plain.partition(" ")
    if plain == "AIDE":
        return "AIDE", ""
    if word not in ACTIONS:
        return None
    m = re.fullmatch(r"(?:WM)?[\s-]*(\d{3,10})[\s.!]*", rest.strip())
    return word, f"WM-{m[1]}" if m else ""
