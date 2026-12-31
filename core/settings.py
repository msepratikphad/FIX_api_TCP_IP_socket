import pandas as pd

from core import structure

_SETTINGS = {}


def _load():
    for df in pd.read_excel(structure.EXCEL_FILE, sheet_name=None, dtype=object).values():
        cols = {str(c).strip().lower(): c for c in df.columns}
        if "key" in cols and "value" in cols:                  # the sheet name does not matter
            for k, v in zip(df[cols["key"]], df[cols["value"]]):
                k = structure._clean(k)
                if k != "" and not str(k).startswith("---"):
                    _SETTINGS[str(k).strip().lower()] = structure._clean(v)
            return
    raise RuntimeError(f"No sheet with 'Key' and 'Value' columns in {structure.EXCEL_FILE}")


def get(key, default=None):
    """Value of a key. No default given = the key is mandatory."""
    value = _SETTINGS.get(key.lower(), "")
    if value != "":
        return value
    if default is None:
        raise KeyError(f"'{key}' is missing or blank on the Key/Value sheet of config.xlsx")
    return default


def text(key, default=None):
    return str(get(key, default))


def number(key, default=None):
    return int(float(get(key, default)))


def flag(key, default=False):
    return str(get(key, default)).strip().upper() in ("TRUE", "Y", "YES", "1")


def values():
    """Every non-blank setting, usable as default field values."""
    return {k: v for k, v in _SETTINGS.items() if v != ""}


_load()
structure.BYTE_ORDER = structure.bo = text("byte_order", "little").lower()