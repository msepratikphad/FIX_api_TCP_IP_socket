from core.header import build_header
from core.exchange import recv_exact, text
import socket
import json
import datetime
from core.decoder import print_message
                      # label -> collected messages

BYTE_ORDER = "little"
PREFIX_DIGITS = 5
PRODUCT_ID = 12
bo = BYTE_ORDER

# ---- check these three against the spec --------------------------------
ERROR_REQUEST_CODE = 9375            # error code download request (header + Last Updated Time)
ERROR_END_CODES = {9450}             # message that ends the error code download
MESSAGE_REQUEST_CODE = 9050          # message code download request
MESSAGE_END_CODES = {9150}           # message that ends the message code download
# ------------------------------------------------------------------------

LAST_UPDATED_TIME = 0
LAST_ORDER_TIME = 0
LAST_TRADE_TIME = 0
LAST_SPREAD_TIME = 0
LAST_TRADE_MODIFICATION_TIME = 0
RESERVED = 0
LAST_MULTILEG_ORDER_TIME = 0
LAST_MULTILEG_TRADE_TIME =0            # 0 = download everything


class Download:

    def __init__(self, sock):
        self.sock = sock      
        self.data = {}       # the logged-on interactive socket

    def build_request(self, code, body=b""):
        return build_header(code, 16 + len(body)) + body

    def send(self, msg):
        self.sock.sendall(str(len(msg)).zfill(PREFIX_DIGITS).encode() + msg)

    def recv(self):
        head = recv_exact(self.sock, PREFIX_DIGITS)
        if not head.isdigit():
            raise RuntimeError(f"Bad length prefix {head!r}")
        return recv_exact(self.sock, int(head))

    def run(self, request_code, end_codes, body=b"", label=""):
        msg = self.build_request(request_code, body)
        # print(f"\nSending {request_code} {label} ({len(msg)} bytes)")
        self.send(msg)
        self.sock.settimeout(20)
        count = 0
        bucket = self.data.setdefault(label, {"error_codes": [], "price_bands": [], "other": []})
        while True:
            resp = self.recv()
            code = int.from_bytes(resp[4:6], bo, signed=True)
            err = int.from_bytes(resp[6:8], bo, signed=True)
            size = int.from_bytes(resp[12:14], bo)
            if code == 10000:                       # heartbeat from the exchange
                continue
            if code == 1000:
                # print("Error String:", text(resp[16:116]))
                return
            count += 1
            if code == 9425:                        # error code entry
                o = 16
                ecode = int.from_bytes(resp[o:o + 2], bo, signed=True); o += 2
                updated = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
                reason = text(resp[o:o + 129])
                # print(f"   ErrorCode={ecode}  LastUpdated={updated}  Reason={reason}")
                bucket["error_codes"].append({"error_code": ecode, "last_updated": updated, "reason": reason})
            elif code == 4175:                      # instrument price band
                o = 16
                reserved = int.from_bytes(resp[o:o + 2], bo, signed=True); o += 2
                instr = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
                low = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
                high = int.from_bytes(resp[o:o + 4], bo, signed=True)
                # print(f"   Instrument={instr}  Low={low} ({low / 100:.2f})  High={high} ({high / 100:.2f})")
                bucket["price_bands"].append({"instrument_id": instr, "low": low, "high": high})
            else:
                # print("body:", resp[16:].hex())
                bucket["other"].append({"message_code": code, "error": err, "body_hex": resp[16:].hex()})

            if code in end_codes:
                print(f"{label} finished, {count} message(s)")
                return
    def save_json(self, path="download.json"):
        out = {"saved_at": datetime.datetime.now().isoformat(timespec="seconds"), **self.data}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
        print(f"Saved download data to {path}")      

    def error_codes(self):
        body = LAST_UPDATED_TIME.to_bytes(4, bo, signed=True)
        self.run(ERROR_REQUEST_CODE, ERROR_END_CODES, body, "error code download")

    def message_codes(self):
        body = (LAST_ORDER_TIME.to_bytes(4, bo, signed=True)
        +LAST_TRADE_TIME.to_bytes(4, bo, signed=True) 
        +LAST_SPREAD_TIME.to_bytes(4, bo, signed=True)
        +LAST_TRADE_MODIFICATION_TIME.to_bytes(4, bo, signed=True)
        +RESERVED.to_bytes(4, bo, signed=True)
        +LAST_MULTILEG_ORDER_TIME.to_bytes(4, bo, signed=True)
        +LAST_MULTILEG_TRADE_TIME.to_bytes(4, bo, signed=True)
        +RESERVED.to_bytes(4, bo, signed=True))
        self.run(MESSAGE_REQUEST_CODE, MESSAGE_END_CODES, body, "message code download")