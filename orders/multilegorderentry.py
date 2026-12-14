import threading
import time
from core.exchange import recv_exact, text
import struct
from core.decoder import print_message
from core.structure import build_sized, decode_struct, show_fields
from core.fetch_testdata import load_orders
from report import REPORT
SOURCE = "MultiLeg_config.xlsx"          # the same file name load_orders reads

BIT_ORDER = "lsb" 

BYTE_ORDER = "little"
PREFIX_DIGITS = 5
PRODUCT_ID = 12
bo = BYTE_ORDER
LOGON_ID = 45001       # "lsb": the first bit row is bit 0 (rightmost). "msb": the first bit row is bit 7.
TESTDATA_FILE = "MultiLeg_config.xlsx"




DEFAULTS = {"Logon_Id":45001,}
ORDERS = load_orders(7800,TESTDATA_FILE)

def fixed_text(value, size):
    raw = (value or "").strip().encode("ascii")
    if len(raw) > size - 1:
        raise ValueError(f"'{value}' is longer than {size - 1} characters")
    return raw.ljust(size - 1, b" ") + b"\0"


def i(value, size, signed=True):
    return int(value).to_bytes(size, bo, signed=signed)


class MultiLegOrderEntry:

    def __init__(self, sock, first_seq=1):
        self.sock = sock
        self.seq = first_seq - 1
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # ---- keeps the connection alive -------------------------------------
    def start_heartbeat(self, every=60):
        def beat():
            while not self._stop.wait(every):
                try:
                    self.send_raw(build_sized(10000, {"message_code": 10000, "product_id": PRODUCT_ID}))
                except OSError:
                    return
        threading.Thread(target=beat, daemon=True).start()

    def stop(self):
        self._stop.set()

    def build_7800(self, order):
        self.seq += 1
        # CHANGED: one call. The order's own values override DEFAULTS; the header and size are filled in.
        return build_sized(7800, {**DEFAULTS, **order, "message_code": 7800,
                                  "message_sequence_no": self.seq, "product_id": PRODUCT_ID})


    
    def send_raw(self, msg):
        code = int.from_bytes(msg[4:6], bo, signed=True)
        if code == 7800:                                   # decode the bytes that are about to be sent
            print(f"--- sending {code} ({len(msg)} bytes) ---")
            data, _ = decode_struct(7800, msg)             # CHANGED: reads the layout from the sheet
            show_fields(data)
        REPORT.log(SOURCE, "OUT", msg)
        with self._lock:
            self.sock.sendall(str(len(msg)).zfill(PREFIX_DIGITS).encode() + msg)

    def recv(self):
        head = recv_exact(self.sock, PREFIX_DIGITS)
        if not head.isdigit():
            raise RuntimeError(f"Bad length prefix {head!r}")
        return recv_exact(self.sock, int(head))

    def show_7825(self, resp):
        data, _ = decode_struct(7825, resp)
        show_fields(data)

    # ---- run -------------------------------------------------------------
    def send_orders(self, wait =15):
        orders = ORDERS
        sent = {}                                         # sequence no -> order
        for order in orders:
            msg = self.build_7800(order)
            sent[self.seq] = order
            print(f"Sending 7800 seq={self.seq} ref={order.get('user_reference', '')} ({len(msg)} bytes)")
            
            self.send_raw(msg)

        pending = set(sent)
        deadline = time.time() + wait
        while pending and time.time() < deadline:
            self.sock.settimeout(max(0.5, deadline - time.time()))
            try:
                resp = self.recv()
            except TimeoutError:
                break
            code = int.from_bytes(resp[4:6], bo, signed=True)
            err = int.from_bytes(resp[6:8], bo, signed=True)
            seq = int.from_bytes(resp[8:12], bo)
            if code == 10000:
                print("Heartbeat alive")
                continue
            ref = sent.get(seq, {}).get("user_reference", "?")
            print(f"Received {code}  seq={seq}  ref={ref}  error={err}")
            REPORT.log(SOURCE, "IN", resp)
            if code == 1000:
                print("   Error String:", text(resp[16:116]))
                if len(pending) == 1:                      # a 1000 has no sequence number
                    only = next(iter(pending))
                    REPORT.result(SOURCE, sent[only], resp)
                    pending.discard(only)
                continue
            if code == 7825:
                self.show_7825(resp)
                if seq in pending:
                    REPORT.result(SOURCE, sent[seq], resp)
                pending.discard(seq)
            elif err != 0:
                print("   Rejected with error code", err)
                if seq in pending:
                    REPORT.result(SOURCE, sent[seq], resp)
                pending.discard(seq)
            else:
                print("   body:", resp[16:].hex())
        for seq in sorted(pending):
            print(f"No final response for seq={seq} ref={sent[seq].get('user_reference_text', '')}")
            REPORT.no_response(SOURCE, sent[seq], wait)