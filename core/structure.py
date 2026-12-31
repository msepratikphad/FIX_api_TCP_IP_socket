import os
import re
import struct
import pandas as pd
from collections import namedtuple

BYTE_ORDER = "little"
bo = BYTE_ORDER
EXCEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.xlsx")

# text fields sent as text + spaces + one NUL (sheet Field names, normalised)
FIXED_WIDTH_FIELDS = {"client_id", "participant_id", "user_reference_text"}

# short names you may use in your dicts -> the sheet's Field name (normalised)
ALIASES = {
    "instrument_id": "instrument_identifier", "order_qty": "order_quantity",
    "disclosed_qty": "disclosed_quantity", "user_reference": "user_reference_text",
    "strategy_trigger_seq": "strategy_trigger_sequence_number", "smpf_id": "smpf_order_identifier",
    "market_protection": "market_protection_percentage",
    "ml_order_attribute_id": "ml_order_attribute_identifier", "legs": "individual_leg_request_details",
    "last_update_no": "lastupdateno",

}

Field = namedtuple("Field", "name type size ref")


def _norm(name):
    """'Order Price' -> 'order_price'"""
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _clean(v):
    """Excel cell -> plain value ('' for empty, 101.0 -> 101)."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return str(v).strip() if isinstance(v, str) else v


# ---- load the sheets once ----------------------------------------------------
STRUCTS = {}
for _, r in pd.read_excel(EXCEL_FILE, sheet_name="Structures", dtype=object).iterrows():
    sname, field = _clean(r["Struct"]), _clean(r["Field"])
    if sname == "" or field == "":
        continue
    STRUCTS.setdefault(str(sname), []).append(
        Field(str(field), str(_clean(r["Type"])).lower(), int(_clean(r["Size"]) or 0), str(_clean(r["Ref"]))))

ATTR_BITS = {}                                   # name -> bit number, from the OrderAttributeBits sheet
try:
    for _, r in pd.read_excel(EXCEL_FILE, sheet_name="OrderAttributeBits", dtype=object).iterrows():
        if _clean(r.iloc[0]) != "":
            ATTR_BITS[str(_clean(r.iloc[0])).upper()] = int(_clean(r.iloc[1]))
except Exception:
    pass                                         # no such sheet: "attr" fields then accept numbers only

_INT = re.compile(r"^(u|unsigned)?_?(int|short|long|word|dword|qword|byte)\d*$")


# ---- one field ---------------------------------------------------------------
def to_int(value):
    if value in (None, ""):
        return 0
    if isinstance(value, (bool, int, float)):
        return int(value)
    return int(str(value).strip(), 0)            # accepts "12" and "0x0c"


def fixed_text(value, size):
    raw = ("" if value in (None, "") else str(value)).strip().encode("ascii")
    if len(raw) > size - 1:
        raise ValueError(f"'{value}' is longer than {size - 1} characters")
    return raw.ljust(size - 1, b" ") + b"\0"


def encode_value(kind, size, value, name=""):
    kind = kind.strip().lower()
    m = _INT.match(kind)
    if m:                                        # int, uint, int16, ...
        return to_int(value).to_bytes(size, bo, signed=not m.group(1))
    if kind in ("double", "float"):
        return struct.pack(("<" if bo == "little" else ">") + {4: "f", 8: "d"}[size], float(value or 0))
    if kind in ("string", "text"):
        if isinstance(value, (bytes, bytearray)):        # e.g. the private token, sent back untouched
            return bytes(value).ljust(size, b"\0")[:size]
        if kind == "text" or _norm(name) in FIXED_WIDTH_FIELDS:
            return fixed_text(value, size)
        return ("" if value in (None, "") else str(value)).encode("ascii")[:size].ljust(size, b"\0")
    if kind == "bytes":
        if isinstance(value, int):                       # e.g. Echo defined as bytes: send the number
            return value.to_bytes(size, bo)
        if isinstance(value, str):
            value = bytes.fromhex(value.replace(" ", ""))
        return bytes(value or b"").ljust(size, b"\0")[:size]
    if kind == "attr":                                   # 3, "IOC" or "IOC|DAY" -> bit mask
        if isinstance(value, (int, float)):
            mask = int(value)
        else:
            mask = 0
            for token in str(value or "").replace(",", "|").replace("+", "|").split("|"):
                token = token.strip().upper()
                if token and token != "LIMIT":
                    mask |= 1 << ATTR_BITS[token]        # KeyError = name not on OrderAttributeBits
        return mask.to_bytes(size, bo)
    if isinstance(value, (bytes, bytearray)):            # unknown type name: decide by the value
        return bytes(value).ljust(size, b"\0")[:size]
    try:
        return to_int(value).to_bytes(size, bo, signed=True)
    except ValueError:
        return str(value).encode("ascii")[:size].ljust(size, b"\0")


# ---- one structure (nested structures and arrays are followed through Ref) ---
def _array_ref(f, fields, i):
    elem, _, named = f.ref.partition("|")
    return elem.strip(), (named.strip() or fields[i - 1].name)     # count field: after "|", else the row above


def build_struct(struct_name, values):
    """Bytes of any structure on the Structures sheet. values = {field name: value}."""
    fields = STRUCTS[str(struct_name)]
    vals = {ALIASES.get(_norm(k), _norm(k)): v for k, v in values.items()}
  
    for i, f in enumerate(fields):          # array counts are set from the list length
        if f.type == "array":
            _, count_name = _array_ref(f, fields, i)
            vals[_norm(count_name)] = len(vals.get(_norm(f.name)) or [])

    out = b""
    for f in fields:
        key = _norm(f.name)
        if f.type == "nested":
            out += build_struct(f.ref.partition("|")[0].strip(), vals)
        elif f.type == "array":
            for item in vals.get(key) or []:
                out += build_struct(f.ref.partition("|")[0].strip(), item)
        elif key.startswith("reserved"):
            out += bytes(f.size)
        else:
            out += encode_value(f.type, f.size, vals.get(key), f.name)
    return out


def build_sized(struct_name, values):
    """Same as build_struct, but also fills the 'message_size' header field with the real length."""
    vals = dict(values)
    vals["message_size"] = 0
    vals["message_size"] = len(build_struct(struct_name, vals))  
    return build_struct(struct_name, vals)

def _decode_value(kind, size, chunk):
    m = _INT.match(kind)
    if m:
        return int.from_bytes(chunk, bo, signed=not m.group(1))
    if kind in ("double", "float"):
        return struct.unpack(("<" if bo == "little" else ">") + {4: "f", 8: "d"}[size], chunk)[0]
    if kind in ("string", "text"):
        return chunk.split(b"\0", 1)[0].decode("ascii", "replace").rstrip()
    if kind == "attr":                                   # bit mask -> "IOC|DAY"
        mask = int.from_bytes(chunk, bo)
        names = [n for n, b in sorted(ATTR_BITS.items(), key=lambda kv: kv[1]) if mask & (1 << b)]
        return "|".join(names) if names else mask
    return chunk.hex()                                   # bytes and unknown types


def decode_struct(struct_name, buf, off=0):
    """Bytes -> ({field name: value}, next offset), using the Structures sheet."""
    fields = STRUCTS[str(struct_name)]
    res = {}
    for i, f in enumerate(fields):
        elem = f.ref.partition("|")[0].strip()
        if f.type == "nested":
            res[f.name], off = decode_struct(elem, buf, off)
            continue
        if f.type == "array":
            _, count_name = _array_ref(f, fields, i)
            items = []
            for _ in range(int(res.get(count_name) or 0)):
                item, off = decode_struct(elem, buf, off)
                items.append(item)
            res[f.name] = items
            continue
        size = f.size or max(0, len(buf) - off)
        if off + size > len(buf):
            res["_truncated"] = True
            return res, len(buf)
        chunk = buf[off:off + size]
        off += size
        if not _norm(f.name).startswith("reserved"):
            res[f.name] = _decode_value(f.type, size, chunk)
    return res, off


def show_fields(data, indent=3):
    pad = " " * indent
    for k, v in data.items():
        if isinstance(v, dict):
            print(f"{pad}{k}:")
            show_fields(v, indent + 3)
        elif isinstance(v, list):
            for n, item in enumerate(v, 1):
                print(f"{pad}{k} [{n}]:")
                show_fields(item, indent + 3)
        else:
            print(f"{pad}{k:<30}: {v}")

