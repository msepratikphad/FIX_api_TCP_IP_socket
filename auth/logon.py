
from core.header import build_header
from core.exchange import recv_exact, text
from encryption.encryption import tdes_encrypt
import socket

INTRACTIVE_PORT = 0
INTRACTIVE_IP = ""
LOGON_ID = 45001
TRADING_MEMBER_ID = 45000
MAJOR_VERSION = 25
MINOR_VERSION = 1
PRIVET_TOKEN_KEY = ""
PASSWORD = "shru.1812"  
NEW_PASSWORD = ""
PUBLIC_KEY = "~!@#$%^&*={};<>?"    
UNIQUE_ID = 202650299
ENCRYPTED_DATA_MESSAGE_SIZE = 0
ENCRYPTION_DATA_bUFFER = b""
BYTE_ORDER = "little" 
PREFIX_DIGITS = 5   
bo = BYTE_ORDER



class Logon:

    def __init__(self):
        self.logon_id = LOGON_ID
        self.trading_member_id = TRADING_MEMBER_ID
        self.major_version = MAJOR_VERSION
        self.minor_version = MINOR_VERSION
        self.unique_id = UNIQUE_ID
        self.encrypted_data_message_size = ENCRYPTED_DATA_MESSAGE_SIZE
        self.encryption_data_buffer = ENCRYPTION_DATA_bUFFER
    

    def build_5001(self, token):
        token_bytes = bytes.fromhex(token)
        token_field = token_bytes.ljust(129, b"\0")
        pw_struct = (PASSWORD.encode("ascii")[:11].ljust(11, b"\0")+ NEW_PASSWORD.encode("ascii")[:11].ljust(11, b"\0"))
        enc = tdes_encrypt(pw_struct, PASSWORD, PUBLIC_KEY)
        HEADER_CODE = 5001
        body_after_header = (
            LOGON_ID.to_bytes(4, bo, signed=True)
            + TRADING_MEMBER_ID.to_bytes(4, bo, signed=True)
            + MAJOR_VERSION.to_bytes(2, bo, signed=True)
            + MINOR_VERSION.to_bytes(2, bo, signed=True)
            + token_field
            + UNIQUE_ID.to_bytes(4, bo, signed=True)
            + len(enc).to_bytes(4, bo, signed=True)
            + enc.ljust(512, b"\0")
        )

        MESSAGE_SIZE = len(body_after_header) + 16 
        header = build_header(HEADER_CODE, MESSAGE_SIZE)
        print(f"token size: {len(token)} bytes")
        print(f"Message Size: {MESSAGE_SIZE} bytes")
        print("token sent :", token_field[:65])
    
        m = build_header(5001, 16 + len(body_after_header)) + body_after_header
        return header + body_after_header

    def logon(self, ip, port, token):
        body = self.build_5001(token)
        frame = str(len(body)).zfill(PREFIX_DIGITS).encode() + body
        s = socket.create_connection((ip, port), timeout=100)
        print(f"\nConnecting to {ip}:{port}")
        print(f"Sending 5001 ({len(body)} bytes)")
        s.sendall(frame)
        s.settimeout(10)
        head = recv_exact(s, PREFIX_DIGITS)
        if not head.isdigit():
            return
        resp = recv_exact(s, int(head))

        code = int.from_bytes(resp[4:6], bo, signed=True)
        err = int.from_bytes(resp[6:8], bo, signed=True)
        print(f"\nMessage Code: {code}   Error Code: {err}")
        if code == 5002:
            o = 16
            status = int.from_bytes(resp[o:o + 2], bo, signed=True); o += 2
            failuar = text(resp[o:o + 501]); o += 501
            logonid = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
            logontime = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
            tradingmemberid = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
            tradingmembername = text(resp[o:o + 41]); o += 41
            clearingmemberid = int.from_bytes(resp[o:o + 4], bo, signed=True); o += 4
            userstatus = text(resp[o:o + 1]); o += 1
            exchangetime = int.from_bytes(resp[o:o + 32], bo, signed=True); o += 32
            exchangebeginningofdaytimestamp = int.from_bytes(resp[o:o+4], bo, signed=True); o+= 4
            umc =text(resp[o:o+31]); o+=31
            timezone = int.from_bytes(resp[o:o+32],bo,signed=True);o+=32
            basecurcode =text(resp[o:o+4]);o+=4
            exchangename = text(resp[o:o+129]);o+=129
            print("Responce Code        : ", code)
            print("Logon Status         : ", status)
            print("Failure Reason       : ", failuar)    
            print("Logon ID             : ", logonid)
            print("Logon Time           : ", logontime)
            print("Trading Member ID    : ", tradingmemberid)
            print("Trading Member Name  : ", tradingmembername)
            print("Clearing Member ID   : ", clearingmemberid)
            print("User Status          : ", userstatus)
            print("Exchange Time        : ", exchangetime)
            print("Exchange Beginning\nof day time stamp : ",exchangebeginningofdaytimestamp)
            print("UMC                  : ",umc)
            print("Time Zone Offset     : ",timezone)
            print("Base Currancy Code   : ",basecurcode)
            print("Exchange Name        : ",exchangename)
        elif code == 1000:
            print("Error String:", text(resp[16:116]))
        return s
