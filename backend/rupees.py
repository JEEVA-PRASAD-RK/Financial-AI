"""Amounts the Indian way: ₹1,23,456."""


def group(value, places: int = 0) -> str:
    """12,34,567 (and 12,34,567.80 with two places), always without a sign."""
    text = f"{abs(float(value or 0)):.{places}f}"
    whole, _, paise = text.partition(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = f"{head[-2:]},{tail}"
        head = head[:-2]
    return (f"{head},{tail}" if head else tail) + (f".{paise}" if paise else "")


def inr(value, places: int = 0) -> str:
    """₹1,23,456 or -₹1,23,456."""
    text = group(value, places)
    minus = "-" if float(value or 0) < 0 and text.strip("0.,") else ""
    return f"{minus}₹{text}"
