import re
import pandas as pd
from core.structure import EXCEL_FILE


def _blank(v):
    return v is None or v == "" or (isinstance(v, float) and v != v)


def parse_codes(cell):
    """102 -> [102];  '7825, 7850,' -> [7825, 7850];  empty -> []"""
    if _blank(cell):
        return []
    if isinstance(cell, (int, float)):
        return [int(cell)]
    return [int(float(x)) for x in str(cell).replace(";", ",").split(",") if x.strip()]


class MessageCodes:
    """The MessageCodes sheet of config.xlsx: name, source and replies of every message code."""

    def __init__(self, path=EXCEL_FILE, sheet="MessageCodes"):
        df = pd.read_excel(path, sheet_name=sheet, dtype=object)
        df.columns = [str(c).strip() for c in df.columns]
        self.info = {}
        for _, r in df.iterrows():
            if _blank(r.get("Code")):
                continue
            self.info[int(float(r["Code"]))] = {
                "name": "" if _blank(r.get("Name")) else str(r["Name"]).strip(),
                "responses": parse_codes(r.get("Responses")),
                "end": parse_codes(r.get("End Codes")) if "End Codes" in df.columns else [],   # optional column
            }

    def known(self, code):
        return code in self.info

    def name(self, code):
        return self.info.get(code, {}).get("name") or f"msg {code}"

    def responses(self, code):
        return self.info.get(code, {}).get("responses", [])

    def end_codes(self, code):
        """A download ends with a reply named 'End of ...' (or the codes of the optional 'End Codes' column)."""
        info = self.info.get(code, {})
        if info.get("end"):
            return info["end"]
        return [c for c in info.get("responses", []) if re.match(r"\s*end\b", self.name(c), re.I)]

    def is_rejection(self, code):
        return bool(re.search(r"reject|error|invalid", self.name(code), re.I))