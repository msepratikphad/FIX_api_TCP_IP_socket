import asyncio
import glob
import traceback

from auth.lookup import HostLookup
from auth.logon import Logon
from download.messagecode import Download
from orders.entry import Entry
from report import REPORT

# every workbook named *_config.xlsx with a TestData sheet; config.xlsx itself has no underscore, so it is not picked up
TESTDATA_FILES = sorted(glob.glob("*_config.xlsx"))

HELP = """commands:
  list            show the message codes found in the TestData files
  send <code>     send the enabled TestData rows of a message code, e.g. send 7500   (several codes allowed)
  all             send every message code found, in the order they appear in the files
  help            show this list
  logoff          stop and close the connection (quit and exit do the same)"""


async def main():
    lookup_socket = s = entry = None
    try:
        ip, port, token, lookup_socket = await asyncio.to_thread(HostLookup().host_lookup)
        s = await asyncio.to_thread(Logon().logon, ip, port, token)
        if not s:
            print("Logon failed, stopping.")
            return

        entry = Entry(s, TESTDATA_FILES)
        entry.start_heartbeat()                              # starts now, so it also covers the downloads

        d = Download(s)
        try:
            await asyncio.to_thread(d.error_codes)
            await asyncio.to_thread(d.message_codes)
        except Exception as e:
            print(e)

        else:
            print("\nConnection is OPEN and logged on. Heartbeat is running.")
            print(f"TestData files: {TESTDATA_FILES}")
            print(HELP)
            while True:
                parts = (await asyncio.to_thread(input, "nonfix> ")).strip().lower().split()
                if not parts:
                    continue
                cmd = parts[0]
                if cmd in ("logoff", "quit", "exit"):
                    break
                if cmd == "list":
                    entry.describe()
                elif cmd in ("send", "all"):
                    try:
                        codes = list(entry.scan()) if cmd == "all" else [int(x) for x in parts[1:]]
                        if not codes:
                            print("usage: send <message code>")
                            continue
                        entry.drain()
                        for code in codes:
                            await asyncio.to_thread(entry.run, code)
                        REPORT.save()
                    except ConnectionError as err:
                        traceback.print_exc()
                        print("Gateway closed the connection:", err)
                        break
                    except Exception as err:
                        traceback.print_exc()
                        print("Send failed:", err)
                elif cmd in ("help", "?"):
                    print(HELP)
                else:
                    print("unknown command, type help")
        finally:
            d.save_json("download.json")

            
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        print("Closing connection.")
        if entry:
            entry.stop()
        try:
            REPORT.save()
        except Exception as err:
            print("Saving the report failed:", err)
        for sock in (s, lookup_socket):
            if sock:
                try:
                    sock.close()
                except OSError:
                    pass


if __name__ == "__main__":
    asyncio.run(main())

