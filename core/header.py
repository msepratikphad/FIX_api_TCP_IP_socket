from core import settings
from core.structure import build_struct, decode_struct


def build_header(code, total_size, seq=0, product_id=None):
    values = {**settings.values(),                      # any header field can be given on the Key/Value sheet
              "message_code": code, "message_size": total_size, "message_sequence_no": seq,
              "product_id": settings.number("product_id_logon") if product_id is None else product_id}
    return build_struct("MessageHeader", values)        # fields with no value are sent as 0 / blank


def read_header(msg):
    """{field name: value}, wherever the sheet places each field."""
    return decode_struct("MessageHeader", msg)[0]
