from encryption.encryption import tdes_encrypt
from core.header import build_header
from core.exchange import recv_exact, text
import socket


HOST = "172.27.49.48"
PORT = 11171
LOGON_ID = 45001
TRADING_MEMBER_ID = 45000           
COMPONENT_CATEGORY = 36           
PASSWORD = "shru.1812"  
NEW_PASSWORD = ""
PUBLIC_KEY = "~!@#$%^&*={};<>?"    
PRODUCT_ID = 12
BYTE_ORDER = "little"     
PREFIX_DIGITS = 5  
bo = BYTE_ORDER 

class HostLookup:
    
    def build_101(self):
        pw_struct = PASSWORD.encode("ascii")[:11].ljust(11, b"\0")
        enc = tdes_encrypt(pw_struct, PASSWORD, PUBLIC_KEY)

        body_after_header = (
            LOGON_ID.to_bytes(4, BYTE_ORDER, signed=True)
            + TRADING_MEMBER_ID.to_bytes(4, BYTE_ORDER, signed=True)
            + COMPONENT_CATEGORY.to_bytes(2, BYTE_ORDER, signed=True)
            + len(enc).to_bytes(4, BYTE_ORDER, signed=True)
            + enc.ljust(512, b"\0")
        )

        message_size = len(body_after_header) + 16  # 16 bytes for the header itself
        header = build_header(101, message_size)
        size = len(header) + len(body_after_header)
        print(f"Message Size: {size} bytes")
        return header + body_after_header

    def host_lookup(self):
        body = self.build_101()
        frame = str(len(body)).zfill(PREFIX_DIGITS).encode() + body
        with socket.create_connection((HOST, PORT), timeout=10) as s:
            print(f"Connecting to {HOST}:{PORT}")
            s.sendall(frame)
            s.settimeout(10)
            head = recv_exact(s, PREFIX_DIGITS)
            if not head.isdigit():
                return 
            resp = recv_exact(s, int(head))

            code = int.from_bytes(resp[4:6], BYTE_ORDER, signed=True)
            err = int.from_bytes(resp[6:8], BYTE_ORDER, signed=True)
            print(f"\nMessage Code: {code}   Error Code: {err}")

            if code == 102:
                o = 16
                status = int.from_bytes(resp[o:o + 2], bo, signed=True); o += 2
                ip1 = text(resp[o:o + 33]); o += 33
                port1 = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
                ip2 = text(resp[o:o + 33]); o += 33
                port2 = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
                custom = text(resp[o:o + 129]); o += 129
                token = resp[o:o + 129]
                print("Lookup Status        : ", status)
                print("Interactive IP       : ", ip1)
                print("Interactive Port     : ", port1)
                print("Broadcast IP         : ", ip2)
                print("Broadcast Port       : ", port2)
                print("CustomAttributes     : ", custom)
                print("Token                : ", bytes.fromhex(token.hex()).ljust(129, b"\0")[:65])
                PRIVET_TOKEN_KEY = token.hex()
                INTRACTIVE_IP = ip1
                INTRACTIVE_PORT = port1
            elif code == 1000:
                print("Error String:", text(resp[16:116]))
            
            return ip1, port1, token.hex(), s
