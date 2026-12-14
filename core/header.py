                                               # lookup.py got None and len() failed
from core.structure import build_struct

PRODUCT_ID = 12

def build_header(code, total_size, seq=0):
    return build_struct("MessageHeader", {
        "exchange_time_stamp": 0, "message_code": code, "error_code": 0,
        "message_sequence_no": seq, "message_size": total_size, "product_id": PRODUCT_ID})