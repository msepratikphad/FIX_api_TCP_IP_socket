import re
import pandas as pd

RESULT_PREFIXES = ("resp:", "response code", "result", "check details", "follow-ups", "run time")


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")         #'Order Price' -> 'order_price'


def _empty(v):
    return v is None or v == "" or (isinstance(v, float) and v != v)       # blank cell or NaN
LEG_RE = re.compile(r"^leg(\d+)_(.+)$")          # leg2_order_price -> (2, order_price)


def group_legs(order):
    """{leg1_x: .., leg2_x: .., other: ..} -> {other: .., legs: [{x: ..}, {x: ..}]}"""
    legs, rest = {}, {}
    for key, value in order.items():
        m = LEG_RE.match(key)
        if m:
            legs.setdefault(int(m.group(1)), {})[m.group(2)] = value
        else:
            rest[key] = value
    if legs:
        rest["legs"] = [legs[n] for n in sorted(legs)]        # only the legs that have values
    return rest

def load_orders(message=7500, path="TESTDATA_FILE", sheet="TestData"):
    df = pd.read_excel(path, sheet_name=sheet, dtype=object)               # object keeps big numbers exact
    df.columns = [str(c).strip() for c in df.columns]

    # the Enabled and Message columns are found by name, whatever their position
    enabled = next(c for c in df.columns if norm(c) == "enabled")
    msg_col = next(c for c in df.columns if norm(c) == "message")
    df = df[df[enabled].astype(str).str.strip().str.upper() == "Y"]
    df = df[df[msg_col].map(lambda v: not _empty(v) and int(float(v)) == int(message))]

    orders = []
    for _, row in df.iterrows():
        order = {}
        for col in df.columns:
            if col in (enabled, msg_col) or col.lower().startswith(RESULT_PREFIXES):
                continue                                                   # not part of the message
            v = row[col]
            if _empty(v):
                continue                                                   # blank cell: let DEFAULTS decide
            if isinstance(v, float) and v.is_integer():
                v = int(v)                                                 # 4857100.0 -> 4857100
            if isinstance(v, str):
                v = v.strip()
            order[norm(col)] = v
        orders.append(group_legs(order))
    return orders

