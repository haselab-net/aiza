"""Wire format of a browser unlock window issued by aiza-unlockd."""
import re


def valid_unlock_generation(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{48}", value) is not None
