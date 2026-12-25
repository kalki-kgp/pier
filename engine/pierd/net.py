"""Network paths between Macs.

A peer can be reachable several ways at once (a cable and Wi-Fi). macOS routes link-local
addresses (169.254.x.x, what a direct cable gets) through the primary interface, usually Wi-Fi,
so connections here are bound to the interface they are meant to use.
"""

import errno
import http.client
import ipaddress
import json
import re
import socket
import subprocess
import time

IP_BOUND_IF = 25  # <netinet/in.h>
RANK = {"same": 0, "thunderbolt": 1, "usb": 2, "ethernet": 3, "wifi": 4, "network": 5}


def interfaces() -> dict[str, dict]:
    """Active interfaces that can lead to another Mac: name → {ip, net, kind}."""
    ports = _hardware_ports()
    out = subprocess.run(["ifconfig"], capture_output=True, text=True).stdout
    found = {}
    for block in re.split(r"\n(?=\S)", out):
        name = block.split(":", 1)[0]
        if not re.match(r"(en|bridge)\d+$", name) or "status: inactive" in block:
            continue
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+) netmask 0x([0-9a-f]{8})", block)
        if not m:
            continue
        net = ipaddress.ip_network((m.group(1), bin(int(m.group(2), 16)).count("1")), strict=False)
        found[name] = {"ip": m.group(1), "net": net, "kind": _kind(name, ports.get(name, ""), net)}
    return found


def _hardware_ports() -> dict[str, str]:
    """bridge0 → 'Thunderbolt Bridge', en0 → 'Wi-Fi', …"""
    out = subprocess.run(["networksetup", "-listallhardwareports"], capture_output=True, text=True).stdout
    return {dev: port for port, dev in re.findall(r"Hardware Port: (.+)\nDevice: (\S+)", out)}


def _kind(name: str, port: str, net) -> str:
    if "Wi-Fi" in port:
        return "wifi"
    if "Thunderbolt" in port and "Ethernet" not in port:
        return "thunderbolt"
    # Two Macs joined by a plain USB-C cable get a link-local network on "Ethernet Adapter (enN)".
    # (or on a port networksetup doesn't list at all).
    if (not port or port.startswith("Ethernet Adapter (")) and net.is_link_local:
        return "usb"
    return "ethernet"


def connect(ip: str, port: int, iface: str | None, timeout: float) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        if iface:
            s.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, socket.if_nametoindex(iface))
        s.connect((ip, port))
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return s
    except BaseException:
        s.close()
        raise


def best_path(ips: list[str], port: int, ifaces: dict[str, dict]) -> dict:
    """The best working way to a peer: {ip, iface, link, latency_ms}. Every candidate is
    actually connected to, so a dead cable never wins over live Wi-Fi."""
    mine = {i["ip"] for i in ifaces.values()} | {"127.0.0.1"}
    if any(ip in mine for ip in ips if not ip.startswith("169.254.")) or any(ip in mine for ip in ips):
        return {"ip": "127.0.0.1", "iface": None, "link": "same", "latency_ms": 0.0}
    tries = [(RANK[i["kind"]], ip, name, i["kind"]) for name, i in ifaces.items()
             for ip in ips if ipaddress.ip_address(ip) in i["net"]]
    error = None
    for _, ip, name, kind in sorted(tries):
        try:
            best = min(_connect_ms(ip, port, name) for _ in range(3))
        except OSError as e:
            error = e
            continue
        return {"ip": ip, "iface": name, "link": kind, "latency_ms": round(best, 1)}
    if error and error.errno == errno.EHOSTUNREACH:
        # What macOS answers when the app isn't allowed on the local network.
        raise ConnectionError("Pier may be blocked in System Settings > Privacy & Security > Local Network")
    raise ConnectionError(f"Found, but not answering ({error or 'no shared network'})")


def _connect_ms(ip, port, iface) -> float:
    t0 = time.perf_counter()
    connect(ip, port, iface, 1.0).close()
    return (time.perf_counter() - t0) * 1000


def request(peer: dict, method: str, path: str, body: dict | None = None, timeout: float = 5) -> dict:
    """One JSON request to a peer's pierd over its chosen path."""
    conn = http.client.HTTPConnection(peer["ip"], peer["port"], timeout=timeout)
    conn.sock = connect(peer["ip"], peer["port"], peer.get("iface"), timeout)
    try:
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None,
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read() or b"{}")
        if resp.status >= 400:
            raise RuntimeError((data.get("error") or {}).get("message") or f"HTTP {resp.status}")
        return data
    finally:
        conn.close()
