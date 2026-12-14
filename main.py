import asyncio
import traceback

from auth.lookup import HostLookup
from auth.logon import Logon
from download.messagecode import Download
from orders.orderentry import OrderEntry
from orders.ordermod import ModOrderEntry
from orders.multilegorderentry import MultiLegOrderEntry
from report import REPORT

HELP = """commands:
  orders     send the single orders (7500) from the order entry sheet
  modify     send the modification orders(7575) from the order sheet
  multileg   send the multi-leg orders (7800) from the multi-leg sheet
  all        send both
  help       show this list
  logoff     stop and close the connection (quit and exit do the same)"""


def drain(obj):
    """Print and discard whatever arrived while we were idle, so old messages are not read as replies."""
    obj.sock.settimeout(0.3)
    while True:
        try:
            resp = obj.recv()
        except TimeoutError:
            return
        code = int.from_bytes(resp[4:6], "little", signed=True)
        if code != 10000:                                    # exchange heartbeats are not interesting
            print(f"   (received while idle: message {code})")


async def run_orders(oe, mloe,moe,which):
    drain(oe)
    oe.seq = mloe.seq = moe.seq = max(oe.seq, mloe.seq,moe.seq)                # one running sequence for both order types
    if which in ("orders", "all"):
        await asyncio.to_thread(oe.send_orders)
        oe.seq = mloe.seq = max(oe.seq, mloe.seq,moe.seq)
    if which in ("multileg", "all"):
        await asyncio.to_thread(mloe.send_orders)
        oe.seq = mloe.seq = max(oe.seq, mloe.seq,moe.seq)
    if which in ("modify", "all"):
        await asyncio.to_thread(moe.send_orders)
        oe.seq = mloe.seq = max(oe.seq, mloe.seq,moe.seq)
    REPORT.save()


async def main():
    lookup_socket = s = oe = None
    try:
        # 1. host lookup
        ip, port, token, lookup_socket = await asyncio.to_thread(HostLookup().host_lookup)

        # 2. logon (returns the open gateway socket)
        s = await asyncio.to_thread(Logon().logon, ip, port, token)
        # if not s:
        #     print("Logon failed, stopping.")
        #     return

        # heartbeat starts now, so the connection stays alive during the downloads too
        oe = OrderEntry(s)
        moe = ModOrderEntry(s)
        mloe = MultiLegOrderEntry(s)
        oe.start_heartbeat()                                 # only one heartbeat thread for the shared socket

        # 3. error code download, 4. message code download
        d = Download(s)
        try:
            await asyncio.to_thread(d.error_codes)
            await asyncio.to_thread(d.message_codes)
        except Exception as e:
            traceback.print_exc()
            print("Download problem:", e)
        finally:
            d.save_json("download.json")                     # saved even if a download times out

        # 5. hold the connection and wait for commands
        print("\nConnection is OPEN and logged on. Heartbeat is running.")
        # print(HELP)
        while True:
            cmd = (await asyncio.to_thread(input, "nonfix> ")).strip().lower()
            if cmd in ("logoff", "quit", "exit"):
                break
            if cmd in ("orders", "multileg","modify", "all"):
                try:
                    await run_orders(oe, mloe, moe,cmd)
                except ConnectionError as e:
                    traceback.print_exc()
                    print("Gateway closed the connection:", e)
                    break
                except Exception as e:
                    traceback.print_exc()
                    print("Order run failed:", e)
            elif cmd in ("help", "?"):
                print(HELP)
            elif cmd:
                print("unknown command, type help")
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        print("Closing connection.")
        if oe:
            oe.stop()                                        # stops the heartbeat thread
        for sock in (s, lookup_socket):
            if sock:
                try:
                    REPORT.save()
                    sock.close()
                except OSError:
                    pass


if __name__ == "__main__":
    asyncio.run(main())