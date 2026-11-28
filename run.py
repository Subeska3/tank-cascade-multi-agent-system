"""Start WewaNet: an embedded XMPP server, the SPADE agents and the dashboard.

    python run.py              -> open http://127.0.0.1:8080
    python run.py --port 9000
"""
import argparse
import asyncio
import logging

import spade

from wewanet.server import start_server, session


async def main(port):
    await start_server(port=port)
    print(f"\nWewaNet dashboard running at http://127.0.0.1:{port}  (Ctrl+C to stop)\n")
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await session.shutdown()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    spade.run(main(p.parse_args().port), embedded_xmpp_server=True)
