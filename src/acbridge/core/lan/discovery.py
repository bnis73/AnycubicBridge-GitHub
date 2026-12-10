"""Find Anycubic printers on the local network.

SSDP M-SEARCH to 239.255.255.250:1900 with `ST: ac:3dprinter:` (Anycubic Slicer Next's ssdplib), then `ssdp:all`.
A Kobra answers with an empty datagram or a reply containing `ac:3dprinter` / `:18910/`. Only the address the
reply came from is used, only private/link-local/loopback IPv4, and a sender counts as a printer only when its own
`GET /info` answers. Extra addresses (the user's saved printers, a simulator on 127.0.0.1) are probed directly.
"""

import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import handshake

GROUP = ("239.255.255.250", 1900)


@dataclass
class Found:
    ip: str
    port: int
    name: str
    model_id: str
    model_name: str
    lan_mode: bool
    serial: str = ""


def _msearch(st):
    return ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: %s\r\n\r\n"
            % st).encode()


def _private(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.version == 4 and (a.is_private or a.is_link_local or a.is_loopback)
    except ValueError:
        return False


def ssdp_candidates(timeout=2.5):
    found = set()
    for st in ("ac:3dprinter:", "ssdp:all"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            s.settimeout(0.3)
            s.bind(("", 0))
            for _ in range(2):
                s.sendto(_msearch(st), GROUP)
                time.sleep(0.2)
            end = time.time() + timeout
            replies = 0
            while time.time() < end and replies < 64:
                try:
                    data, (addr, port) = s.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    break
                replies += 1
                if not _private(addr):
                    continue
                text = data.decode("utf-8", "replace").lower()
                if not data or "ac:3dprinter" in text or ":18910/" in text:
                    found.add(addr)
        except OSError:
            pass
        finally:
            s.close()
        if found:
            break
    return found


def probe(ip, port=handshake.INFO_PORT, timeout=2.5):
    try:
        info = handshake.get_info(ip, port, timeout)
    except handshake.HandshakeError:
        return None
    if not info.get("token") and not info.get("modelId"):
        return None
    return Found(ip=ip, port=port, name=str(info.get("deviceName") or info.get("modelName") or ip),
                 model_id=str(info.get("modelId") or ""), model_name=str(info.get("modelName") or ""),
                 lan_mode=str(info.get("ctrlType") or "").lower() == "lan", serial=str(info.get("cn") or ""))


def discover(extra=(), timeout=2.5):
    """[Found] from SSDP plus `extra` [(ip, port)]."""
    targets = {(ip, handshake.INFO_PORT) for ip in ssdp_candidates(timeout)}
    targets |= {(ip, int(port)) for ip, port in extra}
    if not targets:
        return []
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda t: probe(*t), sorted(targets)))
    return [r for r in results if r]
