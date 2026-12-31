from core import settings, wire
from core.structure import build_struct, build_sized, show_fields
from encryption.encryption import tdes_encrypt
 
 
class Logon:
 
    def __init__(self):
        self.last_seq = 0          # Message Sequence No returned in the logon response header
 
    def build_request(self, token):
        code = settings.number("logon_request_code", 5001)
        password = settings.text("password")
        info = build_struct("LogonPasswordInfo", settings.values())
        enc = tdes_encrypt(info, password, settings.text("encryption_public_key"))
        values = {**settings.values(),                       # logon_id, versions, unique_identifier...
                  "message_code": code,
                  "message_sequence_no": 0,
                  "product_id": settings.number("product_id_logon"),
                  "private_token_key": bytes.fromhex(token),
                  "encrypted_data_message_size": len(enc),
                  "encrypted_data_buffer": enc}
        return build_sized(code, values)
 
    def logon(self, ip, port, token):
        """Returns the open, logged-on socket, or None if the logon is refused."""
        msg = self.build_request(token)
        s = wire.connect(ip, port)
        try:
            print(f"Sending logon ({len(msg)} bytes)")
            wire.send(s, msg)
            _, data = wire.receive(s, settings.number("logon_response_code", 5002))
        except Exception:
            s.close()
            raise
        show_fields(data)
        if data["Logon Status"] != 0:
            print("Logon refused:", data["Failure Reason"])
            s.close()
            return None
        self.last_seq = data["Message Header"]["Message Sequence No"]
        return s
