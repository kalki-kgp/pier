"""macOS's own Bonjour (dns_sd.h in libSystem) through ctypes: register one service and follow
every other one, on all interfaces. mDNSResponder deals with cables and networks coming and going."""

import ctypes as C
import select
import socket
import struct
import sys
import threading
import time

_lib = C.CDLL("/usr/lib/libSystem.B.dylib")
_Ref = C.c_void_p
_u32, _i32, _u16, _s, _p = C.c_uint32, C.c_int32, C.c_uint16, C.c_char_p, C.c_void_p
_RegisterCB = C.CFUNCTYPE(None, _Ref, _u32, _i32, _s, _s, _s, _p)
_BrowseCB = C.CFUNCTYPE(None, _Ref, _u32, _u32, _i32, _s, _s, _s, _p)
_ResolveCB = C.CFUNCTYPE(None, _Ref, _u32, _u32, _i32, _s, _s, _u16, _u16, _p, _p)
_AddrCB = C.CFUNCTYPE(None, _Ref, _u32, _u32, _i32, _s, _p, _u32, _p)
_lib.DNSServiceRegister.argtypes = [C.POINTER(_Ref), _u32, _u32, _s, _s, _s, _s, _u16, _u16, _s, _RegisterCB, _p]
_lib.DNSServiceBrowse.argtypes = [C.POINTER(_Ref), _u32, _u32, _s, _s, _BrowseCB, _p]
_lib.DNSServiceResolve.argtypes = [C.POINTER(_Ref), _u32, _u32, _s, _s, _s, _ResolveCB, _p]
_lib.DNSServiceGetAddrInfo.argtypes = [C.POINTER(_Ref), _u32, _u32, _u32, _s, _AddrCB, _p]
_lib.DNSServiceRefSockFD.argtypes = _lib.DNSServiceProcessResult.argtypes = [_Ref]
_lib.DNSServiceRefDeallocate.argtypes, _lib.DNSServiceRefDeallocate.restype = [_Ref], None
ADD, IPV4 = 2, 1


class Bonjour:
    """Calls found(name, id, port, ips) whenever a service appears or its addresses change, and
    lost(name) when it leaves. All callbacks run on this object's thread."""

    def __init__(self, service: str, name: str, port: int, node_id: str, found, lost):
        self.service, self.name, self.port, self.node_id = service.encode(), name.encode()[:63], port, node_id
        self.found, self.lost = found, lost
        self.stopped = False
        self.refs: dict[object, tuple] = {}  # key → (ref, callback kept alive)
        self.seen: dict[bytes, dict] = {}    # service name → {ifs, id, port, host, ips}

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.stopped = True  # mDNSResponder withdraws the service when this process's socket closes

    def _run(self):
        while not self.stopped:
            try:
                self._open()
                while not self.stopped:
                    fds = {_lib.DNSServiceRefSockFD(ref): ref for ref, _ in self.refs.values()}
                    for fd in select.select(list(fds), [], [], 1)[0]:
                        # A callback may have closed other refs; those are gone from self.refs.
                        if any(ref is fds[fd] for ref, _ in self.refs.values()):
                            _check(_lib.DNSServiceProcessResult(fds[fd]))
            except Exception as e:
                print(f"bonjour: {e}, starting again", file=sys.stderr, flush=True)
                time.sleep(2)
            finally:
                for key in list(self.refs):
                    self._drop(key)
                self.seen.clear()

    def _add(self, key, fn, cb, *args):
        self._drop(key)
        ref = _Ref()
        _check(fn(C.byref(ref), *args, cb, None))
        self.refs[key] = (ref, cb)

    def _drop(self, key):
        if item := self.refs.pop(key, None):
            _lib.DNSServiceRefDeallocate(item[0])

    def _open(self):
        txt = b"id=" + self.node_id.encode()
        txt = bytes([len(txt)]) + txt
        self._add("register", _lib.DNSServiceRegister, _RegisterCB(lambda *a: None), 0, 0, self.name,
                  self.service, None, None, socket.htons(self.port), len(txt), txt)
        self._add("browse", _lib.DNSServiceBrowse, _BrowseCB(self._browsed), 0, 0, self.service, None)

    def _browsed(self, _ref, flags, iface, err, name, regtype, domain, _ctx):
        if err:
            return
        if flags & ADD:
            s = self.seen.setdefault(name, {"ifs": set(), "ips": set()})
            s["ifs"].add(iface)
            if ("resolve", name) not in self.refs:
                self._add(("resolve", name), _lib.DNSServiceResolve, _ResolveCB(
                    lambda r, f, i, e, full, host, port, n, txt, c: self._resolved(name, e, host, port, C.string_at(txt, n))),
                    0, 0, name, regtype, domain)
        elif s := self.seen.get(name):
            s["ifs"].discard(iface)
            if not s["ifs"]:
                del self.seen[name]
                self._drop(("resolve", name))
                self._drop(("addr", name))
                self.lost(name.decode(errors="replace"))

    def _resolved(self, name, err, host, port, txt):
        s = self.seen.get(name)
        if err or s is None:
            return
        fields, i = {}, 0
        while i < len(txt):
            k, _, v = txt[i + 1:i + 1 + txt[i]].partition(b"=")
            fields[k], i = v, i + 1 + txt[i]
        s["id"], s["port"] = fields.get(b"id", b"").decode(), socket.ntohs(port)
        if s.get("host") != host:
            s["host"], s["ips"] = host, set()
            self._add(("addr", name), _lib.DNSServiceGetAddrInfo, _AddrCB(
                lambda r, f, i, e, h, sa, ttl, c: self._address(name, f, e, sa)), 0, 0, IPV4, host)
        else:
            self._tell(name)

    def _address(self, name, flags, err, sockaddr):
        s = self.seen.get(name)
        if err or s is None or not sockaddr:
            return
        ip = socket.inet_ntoa(struct.unpack("4s", C.string_at(sockaddr + 4, 4))[0])
        (s["ips"].add if flags & ADD else s["ips"].discard)(ip)
        self._tell(name)

    def _tell(self, name):
        s = self.seen[name]
        if s["id"] and s["ips"]:
            self.found(name.decode(errors="replace"), s["id"], s["port"], sorted(s["ips"]))


def _check(err: int):
    if err:
        raise OSError(f"dns_sd error {err}")
