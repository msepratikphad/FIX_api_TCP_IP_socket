import datetime as dt
import json
import os
import re
from openpyxl import load_workbook
from core.structure import decode_struct,STRUCTS,bo


OUT_DIR = "output"
SESSION = dt.datetime.now().strftime("%Y%m%d_%H%M%S")          # one report file per program run
_RULE = re.compile(r"^\s*(.+?)\s*(>=|<=|!=|=|>|<)\s*(.*?)\s*$")


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def flatten(d, out=None):
    """Nested decoded message -> {normalised field name: value}; the first occurrence wins."""
    out = {} if out is None else out
    for k, v in d.items():
        if isinstance(v, dict):
            flatten(v, out)
        elif not isinstance(v, list):
            out.setdefault(norm(k), v)
    return out


def _cmp(a, op, e):
    try:
        a, e = float(a), float(e)
    except (TypeError, ValueError):
        a, e = str(a).strip(), str(e).strip()
    return {"=": a == e, "!=": a != e, ">": a > e, "<": a < e, ">=": a >= e, "<=": a <= e}[op]


class Report:
    def __init__(self):
        self.messages = []                 # [time, direction, code, seq, error, detail, source]
        self.results = {}                  # source file -> {case name: {column: value}}
        self._errors = None

    def _error_text(self, code):           # reason text from download.json, if it exists
        if self._errors is None:
            try:
                with open("download.json", encoding="utf-8") as f:
                    items = json.load(f)["error code download"]["error_codes"]
                self._errors = {e["error_code"]: e["reason"] for e in items}
            except Exception:
                self._errors = {}
        return self._errors.get(code, "")

    # ---- every message sent or received ------------------------------------
    def log(self, source, direction, msg):
        code = int.from_bytes(msg[4:6], bo, signed=True)
        if code == 10000:                  # heartbeats are not logged
            return
        seq = int.from_bytes(msg[8:12], bo)
        err = int.from_bytes(msg[6:8], bo, signed=True)
        try:
            detail = json.dumps(decode_struct(code, msg)[0], default=str) if str(code) in STRUCTS else msg[16:].hex()
        except Exception:
            detail = msg[16:].hex()
        self.messages.append([dt.datetime.now().strftime("%H:%M:%S.%f")[:-3], direction, code, seq, err,
                              detail[:3000], source])

    # ---- one finished order -------------------------------------------------
    def result(self, source, order, resp):
        code = int.from_bytes(resp[4:6], bo, signed=True)
        err = int.from_bytes(resp[6:8], bo, signed=True)
        flat = {}
        if str(code) in STRUCTS:
            flat = flatten(decode_struct(code, resp)[0])
        flat["error_text"] = flat.get("error_string") or (self._error_text(err) if err else "")

        details, ok = [], True
        expected = order.get("expected_response")
        if expected not in (None, ""):
            good = code == int(float(expected))
            ok &= good
            details.append(f"{'PASS' if good else 'FAIL'} Response Code = {int(float(expected))}"
                           + ("" if good else f" (actual {code})"))
        for part in str(order.get("extra_checks") or "").split(";"):
            if not part.strip():
                continue
            m = _RULE.match(part)
            if not m:
                details.append(f"FAIL bad check '{part.strip()}'")
                ok = False
                continue
            field, op, value = m.groups()
            if norm(field) not in flat:
                details.append(f"FAIL {field} {op} {value} (field not in response)")
                ok = False
                continue
            good = _cmp(flat[norm(field)], op, value)
            ok &= good
            details.append(f"{'PASS' if good else 'FAIL'} {field} {op} {value}"
                           + ("" if good else f" (actual {flat[norm(field)]})"))
        self._store(source, order, {
            "result": ("PASS" if ok else "FAIL") if details else "n/a",
            "response_code": code, "check_details": "; ".join(details), "_flat": flat})

    def no_response(self, source, order, wait):
        self._store(source, order, {"result": "FAIL", "response_code": "",
                                    "check_details": f"no response within {wait} seconds", "_flat": {}})

    def _store(self, source, order, row):
        case = order.get("case") or order.get("user_reference_text") or ""
        row["run_time"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.results.setdefault(source, {})[str(case).strip()] = row

    # ---- write the workbooks -----------------------------------------------
    def save(self):
        os.makedirs(OUT_DIR, exist_ok=True)
        sources = set(self.results) | {m[6] for m in self.messages if m[6]}
        for source in sorted(sources):
            if not os.path.exists(source):
                print(f"Report: cannot find {source}, skipped")
                continue
            wb = load_workbook(source)
            ws = wb["TestData"]
            cols = {norm(c.value): c.column for c in ws[1] if c.value is not None}
            case_col = cols.get("case")
            for row_no in range(2, ws.max_row + 1):
                case = str(ws.cell(row_no, case_col).value or "").strip() if case_col else ""
                res = self.results.get(source, {}).get(case)
                if not res:
                    continue
                for header_cell in ws[1]:
                    if header_cell.value is None:
                        continue
                    h = str(header_cell.value).strip()
                    key = norm(h)
                    if h.lower().startswith("resp:"):
                        val = res["_flat"].get(norm(h[5:]))
                        if isinstance(val, (bytes, bytearray)):
                            val = val.hex()
                    elif key in ("result", "response_code", "check_details", "run_time"):
                        val = res.get(key)
                    else:
                        continue                               # input columns are never changed
                    if val is not None:
                        ws.cell(row_no, header_cell.column).value = val
            if "Messages" in wb.sheetnames:
                del wb["Messages"]
            ms = wb.create_sheet("Messages")
            ms.append(["Time", "Direction", "Code", "Seq", "Error", "Detail"])
            for m in self.messages:
                if m[6] in (source, None):
                    ms.append(m[:6])
            path = os.path.join(OUT_DIR, f"{os.path.splitext(os.path.basename(source))[0]}_{SESSION}.xlsx")
            wb.save(path)
            print(f"Report saved: {path}")


REPORT = Report()
