import threading
import time
import pandas as pd

from core import settings
from core.exchange import recv_exact
from core.header import read_header
from core.structure import build_sized, decode_struct, show_fields, STRUCTS
from core.fetch_testdata import load_orders, norm
from core.messagecodes import MessageCodes
from core.wire import size_of
from report import REPORT

PREFIX_DIGITS = settings.number("length_prefix_digits", 5)
PRODUCT_ID = settings.number("product_id_logon")
DEFAULTS = settings.values()               # added to every message; ignored by messages without that field


def _blank(v):
    return v is None or v == "" or (isinstance(v, float) and v != v)


class Entry:
    """Sends the TestData rows of any message code and reads the replies listed on the MessageCodes sheet."""

    def __init__(self, sock, files, first_seq=1):
        self.sock = sock
        self.files = list(files)                       # workbooks that have a TestData sheet
        self.codes = MessageCodes()
        self.seq = first_seq - 1
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # ---- heartbeat ------------------------------------------------------------
    def start_heartbeat(self, every=None):
        every = every or settings.number("heartbeat_interval_sec", 60)
        def beat():
            while not self._stop.wait(every):
                try:
                    self.send_raw(build_sized(10000, {"message_code": 10000, "product_id": PRODUCT_ID}))
                except OSError:
                    return
        threading.Thread(target=beat, daemon=True).start()

    def stop(self):
        self._stop.set()

    # ---- TestData ---------------------------------------------------------------
    def scan(self):
        """{message code: number of enabled rows}, in the order they appear in the files."""
        found = {}
        for path in self.files:
            try:
                df = pd.read_excel(path, sheet_name="TestData", dtype=object)
            except Exception as e:
                print(f"   cannot read TestData of {path}: {e}")
                continue
            df.columns = [str(c).strip() for c in df.columns]
            enabled = next((c for c in df.columns if norm(c) == "enabled"), None)
            msg = next((c for c in df.columns if norm(c) == "message"), None)
            if not enabled or not msg:
                continue
            for _, r in df.iterrows():
                if str(r[enabled]).strip().upper() == "Y" and not _blank(r[msg]):
                    code = int(float(r[msg]))
                    found[code] = found.get(code, 0) + 1
        return found

    def load(self, code):
        rows = []
        for path in self.files:
            try:
                rows += [(order, path) for order in load_orders(code, path)]
            except Exception as e:
                print(f"   skipped {path}: {e}")
        return rows

    def describe(self):
        print("message codes found in the TestData files:")
        for code, n in self.scan().items():
            known = "" if self.codes.known(code) else "   <-- NOT on the MessageCodes sheet"
            layout = "" if str(code) in STRUCTS else "   <-- NO layout on the Structures sheet"
            print(f"  {code:<6} {self.codes.name(code):<45} rows={n}  replies={self.codes.responses(code)}{known}{layout}")

    # ---- building / sending / receiving -------------------------------------------
    @staticmethod
    def _ref(order):
        return order.get("user_reference_text") or order.get("user_reference") or order.get("case") or ""

    def build(self, code, order, sequenced=True):
        if sequenced:
            self.seq += 1
        return build_sized(code, {**DEFAULTS, **order, "message_code": code,
                                  "message_sequence_no": self.seq if sequenced else 0,
                                  "product_id": PRODUCT_ID})

    def show(self, msg):
        code = read_header(msg)["Message Code"]
        if str(code) in STRUCTS:
            data, _ = decode_struct(code, msg)
            show_fields(data)
        elif len(msg) > size_of("MessageHeader"):
            print("   body:", msg[size_of("MessageHeader"):].hex())

    def brief(self, msg):
        """One line per message, for downloads with many messages."""
        code = read_header(msg)["Message Code"]
        if str(code) not in STRUCTS:
            return msg[size_of("MessageHeader"):].hex()[:200]
        data, _ = decode_struct(code, msg)
        data.pop("Message Header", None)
        return "  ".join(f"{k}={v}" for k, v in data.items() if not isinstance(v, (dict, list)))[:200]

    def send_raw(self, msg, source=None):
        code = read_header(msg)["Message Code"]
        if code != 10000:                                  # heartbeats are not printed or logged
            print(f"--- sending {code} {self.codes.name(code)} ({len(msg)} bytes) ---")
           
            self.show(msg)
            REPORT.log(source, "OUT", msg)
        with self._lock:
            self.sock.sendall(str(len(msg)).zfill(PREFIX_DIGITS).encode() + msg)

    def recv(self):
        head = recv_exact(self.sock, PREFIX_DIGITS)
        if not head.isdigit():
            raise RuntimeError(f"Bad length prefix {head!r}")
        n = int(head)
        body = recv_exact(self.sock, n)
        declared = read_header(body)["Message Size"]
        if n < declared <= 65535:                          # prefix undercounts: read the missing bytes
            body += recv_exact(self.sock, declared - n)
        return body

    def drain(self):
        """Print and discard what arrived while idle, so it is not read as the reply to the next send."""
        self.sock.settimeout(0.3)
        while True:
            try:
                resp = self.recv()
            except TimeoutError:
                return
            code = read_header(resp)["Message Code"]
            if code != 10000:
                print(f"   (received while idle: {code} {self.codes.name(code)})")

    # ---- run one message code -----------------------------------------------------
    def run(self, code, wait=15):
        if not self.codes.known(code):
            print(f"Message {code} is not on the MessageCodes sheet")
            return
        if str(code) not in STRUCTS:
            print(f"Message {code} has no layout on the Structures sheet")
            return
        rows = self.load(code)
        if not rows:
            print(f"No enabled TestData rows for message {code}")
            return
        responses, ends = set(self.codes.responses(code)), set(self.codes.end_codes(code))
        print(f"\n== {code} {self.codes.name(code)}: {len(rows)} row(s), replies {sorted(responses) or 'none'}"
              + (f", ends with {sorted(ends)}" if ends else ""))
        if ends:
            self._run_stream(code, rows, ends)
        else:
            self._run_orders(code, rows, responses, wait)

    def _run_orders(self, code, rows, responses, wait):
        """Sequenced requests: each reply is matched to its request by the sequence number."""
        sent = {}
        for order, source in rows:
            msg = self.build(code, order)
            sent[self.seq] = (order, source)
            print(f"Sending {code} seq={self.seq} ref={self._ref(order)} ({len(msg)} bytes)")
            self.send_raw(msg, source)
        if not responses:                                  # a message without replies: nothing to wait for
            return
        pending = set(sent)
        deadline = time.time() + wait
        while pending and time.time() < deadline:
            self.sock.settimeout(max(0.5, deadline - time.time()))
            try:
                resp = self.recv()
            except TimeoutError:
                break
            header = read_header(resp)
            rcode, err, seq = header["Message Code"], header["Error Code"], header["Message Sequence No"]
            if rcode == 10000:
                continue
            hit = sent.get(seq)
            source = hit[1] if hit else rows[0][1]
            flag = "   REJECTED" if self.codes.is_rejection(rcode) else ""
            print(f"Received {rcode} {self.codes.name(rcode)}  seq={seq}  "
                  f"ref={self._ref(hit[0]) if hit else '?'}  error={err}{flag}")
            REPORT.log(source, "IN", resp)
            self.show(resp)
            if rcode == 1000 and len(pending) == 1:        # a 1000 has no sequence number of its own
                only = next(iter(pending))
                REPORT.result(sent[only][1], sent[only][0], resp)
                pending.discard(only)
            elif hit and seq in pending and (rcode in responses or err != 0):
                REPORT.result(source, hit[0], resp)
                pending.discard(seq)
        for seq in sorted(pending):
            order, source = sent[seq]
            print(f"No final response for seq={seq} ref={self._ref(order)}")
            REPORT.no_response(source, order, wait)

    def _run_stream(self, code, rows, ends, gap=20):
        """Downloads: collect every message until an 'End of ...' reply arrives."""
        for order, source in rows:
            self.send_raw(self.build(code, order, sequenced=False), source)
            count = 0
            while True:
                self.sock.settimeout(gap)
                try:
                    resp = self.recv()
                except TimeoutError:
                    print(f"no end message after {gap} seconds, {count} message(s) received")
                    REPORT.no_response(source, order, gap)
                    break
                rcode = read_header(resp)["Message Code"]
                if rcode == 10000:
                    continue
                count += 1
                print(f"   {rcode} {self.codes.name(rcode)}: {self.brief(resp)}")
                REPORT.log(source, "IN", resp)
                if rcode in ends:
                    print(f"finished, {count} message(s)")
                    REPORT.result(source, order, resp)
                    break
