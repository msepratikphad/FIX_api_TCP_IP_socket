from core import settings, wire
from core.structure import build_struct, build_sized, show_fields
from encryption.encryption import tdes_encrypt


class HostLookup:

    def build_request(self):
        code = settings.number("lookup_request_code", 101)
        password = settings.text("password")
        enc = tdes_encrypt(build_struct("LookupPasswordInfo", settings.values()),
                           password, settings.text("encryption_public_key"))
        values = {**settings.values(),                       # logon_id, trading_member_id, component_category...
                  "message_code": code,
                  "message_sequence_no": 0,
                  "product_id": settings.number("product_id_lookup"),
                  "encrypted_data_message_size": len(enc),
                  "encrypted_data_buffer": enc}
        return build_sized(code, values)

    def host_lookup(self):
        """Returns (interactive ip, port, token as hex, None)."""
        if settings.flag("skip_lookup"):
            print("skip_lookup = TRUE, using the gateway_* values from config.xlsx")
            return (settings.text("gateway_host"), settings.number("gateway_port"),
                    settings.text("gateway_token"), None)

        response_code = settings.number("lookup_response_code", 102)
        msg = self.build_request()
        with wire.connect(settings.text("lookup_host"), settings.number("lookup_port")) as s:
            print(f"Sending host lookup ({len(msg)} bytes)")
            wire.send(s, msg)
            resp, data = wire.receive(s, response_code)

        token = wire.raw_field(response_code, resp, "Private Token Key").hex()
        data.pop("Private Token Key", None)
        show_fields(data)
        if data["Lookup Status"] != 0:
            raise RuntimeError(f"Host lookup failed, status {data['Lookup Status']}")
        print(f"   gateway_token (for skip_lookup): {token}")
        return data["Interactive IP Address"], data["Interactive Port no"], token, None
