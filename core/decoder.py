import datetime

bo = "little"
        # add more as you learn them: {8060: F8060, ...}

try:                               # optional: error text from the saved download
    import json
    with open("download.json", encoding="utf-8") as f:
        ERRORS = {e["error_code"]: e["reason"]
                  for e in json.load(f)["error code download"]["error_codes"]}
except Exception:
    ERRORS = {}


def _read(layout, buf, o):
    out = {}
    for name, size, kind in layout:
        chunk = buf[o:o + size]
        o += size
        if kind == "t":
            out[name] = chunk.split(b"\0", 1)[0].decode("ascii", "replace").rstrip()
        elif kind == "hex":
            out[name] = chunk.hex(" ")
        elif kind == "time":
            t = int.from_bytes(chunk, bo)
            out[name] = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        else:
            out[name] = int.from_bytes(chunk, bo, signed=(kind == "i"))
    return out, o


def print_message(resp):
    head, o = _read(HEADER, resp, 0)
    err = head["error_code"]
    print(f"   code={head['message_code']}  seq={head['sequence_no']}  size={head['message_size']}  "
          f"error={err}" + (f" ({ERRORS[err]})" if err in ERRORS else ""))
    layout = LAYOUTS.get(head["message_code"])
    if layout:
        body, end = _read(layout, resp, o)
        for k, v in body.items():
            print(f"   {k:<20}: {v}")
        if end != len(resp):
            print(f"   !! layout covers {end - o} bytes, body has {len(resp) - o}")
        return
    print("   (layout not known, hex dump)")
    for n in range(o, len(resp), 16):                       # 16 bytes per row with an ASCII column
        row = resp[n:n + 16]
        txt = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        print(f"   {n - o:04d}  {row.hex(' '):<47}  {txt}")