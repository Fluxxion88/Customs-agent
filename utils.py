"""Helper utilities for number formatting, FIO splitting, phone normalization."""


def normalize_number(value):
    """Convert value to float with dot decimal, no thousands separator.
    Returns the value as-is if not numeric."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    s = str(value).strip().replace(",", ".").replace(" ", "")
    try:
        return float(s)
    except ValueError:
        return value


def normalize_phone(value):
    """Strip leading '+' from phone number."""
    if value is None:
        return None
    s = str(value).strip()
    if s.startswith("+"):
        s = s[1:]
    # Return as int if purely numeric
    try:
        return int(s)
    except ValueError:
        return s


def split_fio(fio_str):
    """Split 'LastName FirstName Patronymic' into (last, first, patronymic).
    Returns (fio, '', '') if less than 2 parts."""
    if not fio_str or not str(fio_str).strip():
        return ("", "", "")
    parts = str(fio_str).strip().split()
    if len(parts) >= 3:
        return (parts[0], parts[1], parts[2])
    elif len(parts) == 2:
        return (parts[0], parts[1], "")
    else:
        return (parts[0], "", "")


def upper_transform(value):
    """Uppercase a string value."""
    if value is None:
        return None
    return str(value).strip().upper()
