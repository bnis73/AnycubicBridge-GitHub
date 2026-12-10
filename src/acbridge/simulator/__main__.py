"""Run printer simulators without the GUI: python -m acbridge.simulator [--model 20025] [--ace 1] [--count 1].
Every simulator calls itself SIMULATOR and its serial starts with SIM-. It is not a printer."""

import argparse
import time

from .printer import SimPrinter


def main():
    p = argparse.ArgumentParser(description="Anycubic Bridge printer simulator (not a printer)")
    p.add_argument("--model", default="20025", help="20025 = Kobra S1, 20029 = Kobra S1 Max")
    p.add_argument("--ace", type=int, default=1, help="number of simulated ACE units (0-2)")
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--http-port", type=int, default=0)
    p.add_argument("--speed", type=float, default=30.0)
    p.add_argument("--no-tls", action="store_true")
    a = p.parse_args()
    sims = []
    for i in range(a.count):
        s = SimPrinter(a.model, ace_units=a.ace, host=a.host, http_port=(a.http_port + i) if a.http_port else 0,
                       tls=not a.no_tls, speed=a.speed)
        sims.append(s)
        print("%s  serial %s  info port %d  mqtt port %d" % (s.name, s.serial, s.http_port, s.mqtt_port))
    print("Add them in Anycubic Bridge with host %s and the ports above. Ctrl+C stops." % a.host)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    for s in sims:
        s.close()


if __name__ == "__main__":
    main()
