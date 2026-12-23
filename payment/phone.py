"""Kenyan M-Pesa phone number normalisation."""


def normalize_kenyan_phone(raw):
    """Return 2547XXXXXXXX / 2541XXXXXXXX, or None if invalid."""
    if raw is None:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) == 12 and digits.startswith("254") and digits[3] in "17":
        return digits
    if len(digits) == 10 and digits.startswith("0") and digits[1] in "17":
        return "254" + digits[1:]
    if len(digits) == 9 and digits[0] in "17":
        return "254" + digits
    return None
