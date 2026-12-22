"""The user's proxies on 127.0.0.1, with their logins kept here (Settings -> Proxies).

Each proxy the user saves gets a port on this computer. A client (the agent's HTTP tools, the
browser, curl in a command) uses that port as a proxy with no password: an HTTP proxy (CONNECT,
or a plain request with a whole address) and a SOCKS5 one on the same port. The relay logs in to
the real proxy (HTTP, HTTPS or SOCKS5, its user and password from the system's store) and passes
the bytes on. The login never leaves the app: not in a tool's arguments, not in the environment
of a command, not in anything the model reads.

Only connections from this computer are taken (the ports listen on 127.0.0.1). A relay never
uses another of the app's relays as its real proxy, and a request that comes back to the relay
that sent it is refused: no circle of connections, whatever the settings say. The browser gets
the relay as a plain HTTP proxy with no login, so leanpage starts no relay of its own for it.

A proxy the user switched off keeps its port and answers every client that it is off (HTTP 503,
or SOCKS5 "not allowed"): an agent that still has its address hears why nothing goes through,
and the address waits for it unchanged.

A chat under a security program (Settings -> Bug bounty) has ports of its own, one for each kind of
client. A connection there is made only where the program lets it, to the very addresses that were
checked, straight out or on through the proxy chosen for it (services/program_desk.py decides). The
app's network server and the gate before the agent's tools ask there too, over plain HTTP.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import ipaddress
import json
import secrets
import socket
import ssl
import threading
from dataclasses import dataclass, field

CHUNK = 65536
TIMEOUT = 15.0        # connecting to the real proxy, its login and its answer
HANDSHAKE = 15.0      # for a client to say where it goes
HEAD_LIMIT = 65536    # the headers of one request a client sends
HEARD_OUT = 5.0       # what a refused client still sends is read for so long, and dropped
MARK = "X-Workroom-Relay"
ASKED = "/workroom/program/"  # what a program's desk is asked on a chat's own port
QUIET = 3.0           # seconds without traffic after which a tunnel is no longer one of a host's "at once"
NOT_LET = "Refused by the security program"  # the status line's words: often all a client shows


class RelayError(Exception):
    """A connection that could not be made. status: the HTTP answer for an HTTP client;
    socks: the SOCKS5 reply code for a SOCKS client."""

    def __init__(self, message: str, status: int = 502, socks: int = 1):
        super().__init__(message)
        self.status, self.socks = status, socks


@dataclass
class Upstream:
    """The real proxy: kind ("http", "https" or "socks5"), where it is, and its login."""
    kind: str
    host: str
    port: int
    username: str = ""
    password: str = field(default="", repr=False)
    off: bool = False  # switched off by the user: every connection is refused, saying so

    def authorization(self) -> str:
        token = base64.b64encode(f"{self.username}:{self.password}".encode("utf-8")).decode("ascii")
        return f"Proxy-Authorization: Basic {token}\r\n" if self.username or self.password else ""


def loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return host.strip().lower() in {"localhost", "localhost.", "ip6-localhost"}


class ProxyRelay:
    """The relays, in a thread of their own. apply() sets which proxies listen where."""

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self.servers: dict[str, asyncio.base_events.Server] = {}
        self.upstreams: dict[str, Upstream] = {}
        self.ports: dict[str, int] = {}
        self.guards: dict[str, dict[str, tuple]] = {}  # chat -> use -> (its listener, its port)
        # Marks this app's own requests to an HTTP proxy: one that comes back is a circle.
        self.token = secrets.token_hex(12)
        self.lock = threading.Lock()

    # The thread ---------------------------------------------------------------------------------
    def _ensure(self):
        with self.lock:
            if self.loop is not None:
                return
            self.loop = asyncio.new_event_loop()
            ready = threading.Event()

            def run():
                asyncio.set_event_loop(self.loop)
                self.loop.call_soon(ready.set)
                self.loop.run_forever()

            self.thread = threading.Thread(target=run, name="proxy-relay", daemon=True)
            self.thread.start()
            ready.wait(5)

    def _call(self, coroutine, timeout=10):
        self._ensure()
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def apply(self, proxies: list[dict]) -> dict[str, int]:
        """proxies: {"id", "kind", "host", "port", "username", "password", "local_port"}. Each listens
        on its local_port when it is free (an address the agent and the settings already know),
        else on another; the ports in use come back by id. Those not given stop."""
        return self._call(self._apply(list(proxies)))

    def guard(self, desk, seat) -> dict[str, int]:
        """The ports of a chat under a security program: use -> port, the same ones as long as the
        chat keeps them."""
        from sim_gui.services.program_desk import USES
        return self._call(self._guard(desk, seat, USES))

    def unguard(self, chat):
        if self.loop is not None and chat in self.guards:
            self._call(self._unguard(chat))

    def own_ports(self) -> set[int]:
        return {*self.ports.values(), *(port for uses in self.guards.values() for _server, port in uses.values())}

    def close(self):
        if self.loop is None:
            return
        with contextlib.suppress(Exception):
            for chat in list(self.guards):
                self._call(self._unguard(chat), timeout=5)
            self._call(self._apply([]), timeout=5)
        self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread is not None:
            self.thread.join(timeout=2)
        self.loop = None

    async def _apply(self, proxies):
        wanted = {str(row["id"]): row for row in proxies}
        for identifier in [key for key in self.servers if key not in wanted]:
            server = self.servers.pop(identifier)
            server.close()
            self.upstreams.pop(identifier, None)
            self.ports.pop(identifier, None)
        for identifier, row in wanted.items():
            self.upstreams[identifier] = Upstream(str(row["kind"]), str(row["host"]), int(row["port"]),
                                                  str(row.get("username") or ""), str(row.get("password") or ""),
                                                  bool(row.get("off")))
            asked = int(row.get("local_port") or 0)
            if identifier in self.servers and (not asked or asked == self.ports.get(identifier)):
                continue  # listening already: the new login and address apply to the next connection
            if identifier in self.servers:
                self.servers.pop(identifier).close()
            server = await self._listen(identifier, asked)
            self.servers[identifier] = server
            self.ports[identifier] = server.sockets[0].getsockname()[1]
        return dict(self.ports)

    async def _guard(self, desk, seat, uses):
        kept = self.guards.setdefault(seat.chat, {})
        for use in uses:
            if use not in kept:
                async def handle(reader, writer, use=use):
                    await self._guarded(desk, seat, use, reader, writer)
                server = await asyncio.start_server(handle, "127.0.0.1", 0)
                kept[use] = (server, server.sockets[0].getsockname()[1])
        return {use: port for use, (_server, port) in kept.items()}

    async def _unguard(self, chat):
        for server, _port in self.guards.pop(chat, {}).values():
            server.close()

    async def _listen(self, identifier, port):
        async def handle(reader, writer):
            await self._serve(identifier, reader, writer)
        for candidate in ([port] if port else []) + [0]:
            try:
                return await asyncio.start_server(handle, "127.0.0.1", candidate)
            except OSError:
                continue
        raise OSError("no free port on 127.0.0.1")

    # One client ---------------------------------------------------------------------------------
    async def _serve(self, identifier, reader, writer):
        upstream = None
        try:
            first = await asyncio.wait_for(reader.readexactly(1), HANDSHAKE)
            upstream = self.upstreams.get(identifier)
            if upstream is None:
                return
            if first == b"\x05":
                await self._socks_client(upstream, reader, writer)
            else:
                await self._http_client(upstream, first, reader, writer)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError,
                RelayError, UnicodeError, ValueError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()

    async def _http_client(self, upstream, first, reader, writer):
        head = first + await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HANDSHAKE)
        if len(head) > HEAD_LIMIT:
            return await self._answer(reader, writer, 431, "Request headers too large")
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3:
            return await self._answer(reader, writer, 400, "Not a proxy request")
        method, target, version = parts
        headers = [line for line in lines[1:] if line]
        if any(line.lower().startswith(MARK.lower() + ":") and line.split(":", 1)[1].strip() == self.token for line in headers):
            return await self._answer(reader, writer, 508, "The proxy leads back to this relay")
        try:
            if method.upper() == "CONNECT":
                host, port = split_target(target, 443)
                up_reader, up_writer = await self._tunnel(upstream, host, port)
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                await writer.drain()
                return await pipe(reader, writer, up_reader, up_writer)
            if not target.lower().startswith("http://"):
                return await self._answer(reader, writer, 400, "A proxy request names the whole address (http://…), or uses CONNECT")
            kept = [line for line in headers if line.split(":", 1)[0].strip().lower() not in
                    {"proxy-authorization", "proxy-connection", "connection", "keep-alive"}]
            if upstream.kind in ("http", "https"):
                # The real proxy takes the whole address; one request per connection, so each one
                # carries the login. No mark: the proxy passes a request's headers on to the site,
                # which would see it (the address check alone keeps this request from a circle).
                up_reader, up_writer = await self._open(upstream)
                request = (f"{method} {target} {version}\r\n" + "".join(line + "\r\n" for line in kept) +
                           upstream.authorization() + "Connection: close\r\n\r\n")
            else:
                address = target[len("http://"):]
                authority, _, path = address.partition("/")
                host, port = split_target(authority, 80)
                up_reader, up_writer = await self._tunnel(upstream, host, port)
                request = (f"{method} /{path} {version}\r\n" + "".join(line + "\r\n" for line in kept) +
                           "Connection: close\r\n\r\n")
            up_writer.write(request.encode("latin-1"))
            await up_writer.drain()
            return await pipe(reader, writer, up_reader, up_writer)
        except RelayError as error:
            return await self._answer(reader, writer, error.status, str(error))

    async def _socks_client(self, upstream, reader, writer):
        count = (await reader.readexactly(1))[0]
        await reader.readexactly(count)
        writer.write(b"\x05\x00")  # no password: only this computer reaches the port
        await writer.drain()
        version, command, _, kind = await reader.readexactly(4)
        host = await read_socks_address(reader, kind)
        port = int.from_bytes(await reader.readexactly(2), "big")
        if version != 5 or command != 1:
            writer.write(b"\x05\x07\x00\x01" + bytes(6))  # only CONNECT
            return await writer.drain()
        try:
            up_reader, up_writer = await self._tunnel(upstream, host, port)
        except RelayError as error:
            writer.write(bytes([5, error.socks, 0, 1]) + bytes(6))
            return await writer.drain()
        writer.write(b"\x05\x00\x00\x01" + bytes(6))
        await writer.drain()
        await pipe(reader, writer, up_reader, up_writer)

    async def _answer(self, reader, writer, status, text):
        """The relay's own answer, the last word of a connection. The client may still be sending its body:
        closed on it at once, the connection would break off and take the answer with it."""
        body = (text + "\n").encode("utf-8")
        reason = {400: "Bad Request", 401: "Unauthorized", 403: NOT_LET, 407: "Proxy Authentication Required",
                  429: NOT_LET, 431: "Request Header Fields Too Large",
                  502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout",
                  508: "Loop Detected"}.get(status, "Error")
        writer.write(f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/plain; charset=utf-8\r\n"
                     f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("latin-1") + body)

        async def heard_out():
            while await reader.read(CHUNK):
                pass
        with contextlib.suppress(Exception):
            await writer.drain()
            writer.write_eof()
            await asyncio.wait_for(heard_out(), HEARD_OUT)

    # A chat under a security program --------------------------------------------------------------
    async def _guarded(self, desk, seat, use, reader, writer):
        from sim_gui.services.program_desk import Refused
        try:
            first = await asyncio.wait_for(reader.readexactly(1), HANDSHAKE)
            if first == b"\x05":
                return await self._guarded_socks(desk, seat, use, reader, writer)
            head = first + await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HANDSHAKE)
            lines = head.decode("latin-1").split("\r\n")
            parts, headers = lines[0].split(" "), [line for line in lines[1:] if line]
            if len(parts) != 3:
                return await self._answer(reader, writer, 400, "Not a proxy request")
            method, target, version = parts[0].upper(), parts[1], parts[2]
            if any(line.lower().startswith(MARK.lower() + ":") for line in headers):
                return await self._answer(reader, writer, 508, "The proxy leads back to this relay")
            try:
                if target.startswith(ASKED):
                    return await self._asked(desk, seat, target[len(ASKED):], headers, reader, writer)
                if method == "CONNECT":
                    target = target if target.rpartition(":")[2].isdigit() else target + ":443"
                    return await self._guarded_tunnel(desk, seat, use, target, reader, writer,
                                                      b"HTTP/1.1 200 Connection established\r\n\r\n")
                if not target.lower().startswith("http://"):
                    return await self._answer(reader, writer, 400, "A proxy request names the whole address (http://…), or uses CONNECT")
                await self._guarded_request(desk, seat, use, method, target, version, headers, reader, writer)
            except (Refused, RelayError) as error:
                await self._answer(reader, writer, error.status, str(error))
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError, UnicodeError,
                ValueError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()

    async def _asked(self, desk, seat, action, headers, reader, writer):
        """The gate or the network server asks the program's desk; only they have the chat's token."""
        sent = {name.strip().lower(): value.strip() for name, _, value in (line.partition(":") for line in headers)}
        if not secrets.compare_digest(sent.get("authorization", "").encode(), f"Bearer {seat.token}".encode()):
            return await self._answer(reader, writer, 401, "Not this chat's token")
        size = int(sent.get("content-length") or 0)
        if not 0 <= size <= 2_000_000:
            return await self._answer(reader, writer, 400, "Too much to ask at once")
        told = json.dumps(await desk.api(seat, action, json.loads(await reader.readexactly(size) or b"{}")), ensure_ascii=False).encode("utf-8")
        writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(told)}\r\nConnection: close\r\n\r\n".encode() + told)
        await writer.drain()

    async def _guarded_socks(self, desk, seat, use, reader, writer):
        from sim_gui.services.program_desk import Refused
        await reader.readexactly((await reader.readexactly(1))[0])
        writer.write(b"\x05\x00")
        await writer.drain()
        version, command, _, kind = await reader.readexactly(4)
        if kind == 3:  # the name as it was sent: turned into letters and back it could be another one
            host = (await reader.readexactly((await reader.readexactly(1))[0])).decode("latin-1")
        else:
            host = await read_socks_address(reader, kind)
        port = int.from_bytes(await reader.readexactly(2), "big")
        if version != 5 or command != 1:
            writer.write(b"\x05\x07\x00\x01" + bytes(6))
            return await writer.drain()
        try:
            await self._guarded_tunnel(desk, seat, use, f"[{host}]:{port}" if ":" in host else f"{host}:{port}", reader, writer,
                                       b"\x05\x00\x00\x01" + bytes(6))
        except (Refused, RelayError) as error:
            writer.write(bytes([5, getattr(error, "socks", 2), 0, 1]) + bytes(6))
            await writer.drain()

    async def _guarded_tunnel(self, desk, seat, use, target, reader, writer, ready):
        passage = await desk.admit(seat, use, target)
        try:
            up_reader, up_writer = await self._go(desk, seat, use, passage)
            passage.finish("connected")
            writer.write(ready)
            await writer.drain()
            await self._watched(passage, reader, writer, up_reader, up_writer)
        finally:
            passage.finish("broken off")  # said only when nothing was said before
            passage.leave()

    async def _guarded_request(self, desk, seat, use, method, target, version, headers, reader, writer):
        """A plain HTTP request: the whole of it is seen, so its page is checked, the program's headers
        go with it and the site's answer counts for its pace."""
        passage = await desk.admit(seat, use, target, method)
        ours = {name.lower() for name in passage.headers}
        kept = [line for line in headers if line.split(":", 1)[0].strip().lower() not in
                {"proxy-authorization", "proxy-connection", "connection", "keep-alive", *ours}]
        kept += [f"{name}: {value}" for name, value in passage.headers.items()]
        try:
            way = None if passage.own else self.upstreams.get(desk.way(seat, use) or "")
            if way is not None and way.kind in ("http", "https") and not passage.by_address:
                up_reader, up_writer = await self._open(way)
                line, login = f"{method} {target} {version}", way.authorization()
            else:
                up_reader, up_writer = await self._go(desk, seat, use, passage)
                line, login = f"{method} /{target[len('http://'):].partition('/')[2]} {version}", ""
            up_writer.write((line + "\r\n" + "".join(row + "\r\n" for row in kept) + login + "Connection: close\r\n\r\n").encode("latin-1", "replace"))
            await up_writer.drain()
            answer = asyncio.create_task(self._status(passage, up_reader, writer))
            try:
                await self._watched(passage, reader, writer, up_reader, up_writer, after=answer)
            finally:
                answer.cancel()
        finally:
            passage.finish("no answer")
            passage.leave()

    @staticmethod
    async def _status(passage, up_reader, writer):
        """The head of the site's answer, handed on; its status is told to the desk."""
        while True:
            head = await up_reader.readuntil(b"\r\n\r\n")
            writer.write(head)
            lines = head.decode("latin-1").split("\r\n")
            status = (lines[0].split(" ") + [""])[1]
            if status.isdigit() and not status.startswith("1"):  # 100 Continue comes before the answer itself
                wait = next((line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("retry-after:")), "")
                passage.finish(status, int(wait) if wait.isdigit() else None)
                return

    async def _go(self, desk, seat, use, passage):
        """The connection a passage stands for: to the addresses that were checked, or through the
        user's proxy to the name (to the address, when it is the address that lets it in)."""
        try:
            identifier = "" if passage.own else desk.way(seat, use)
            if identifier:
                upstream = self.upstreams.get(identifier)
                if upstream is None:
                    raise RelayError("The proxy chosen for this chat is not running", 503, 1)
                name = str(passage.addresses[0]) if passage.by_address and passage.addresses else passage.host
                return await self._tunnel(upstream, name, passage.port)
            if passage.own and passage.port in self.own_ports():
                raise RelayError("That is this app's own relay: a circle", 508, 2)
            places = [str(address) for address in passage.addresses] or ([] if passage.row is not None else [passage.host])
            if not places:
                raise RelayError(f"{passage.host} leads to no address (DNS)", 502, 4)
            last = None
            for place in places:
                try:
                    return await asyncio.wait_for(asyncio.open_connection(place, passage.port), TIMEOUT)
                except (OSError, asyncio.TimeoutError) as error:
                    last = error
            raise RelayError(f"{passage.host}:{passage.port} cannot be reached: {last or 'no answer'}", 502, 4)
        except Exception as error:
            passage.finish(f"unreachable: {error}"[:200])
            raise

    @staticmethod
    async def _watched(passage, reader, writer, up_reader, up_writer, after=None):
        async def rest():
            while True:
                await asyncio.sleep(QUIET / 3)
                passage.rest(QUIET)
        resting = asyncio.create_task(rest())
        try:
            await pipe(reader, writer, up_reader, up_writer, passage.touch, after, getattr(passage, "count", None))
        finally:
            resting.cancel()

    # The real proxy -----------------------------------------------------------------------------
    async def _open(self, upstream):
        if upstream.off:
            raise RelayError("This proxy is switched off by the user (Settings -> Proxies in the app)", 503, 2)
        if loopback(upstream.host) and upstream.port in self.own_ports():
            raise RelayError("The proxy is this app's own relay: that would be a circle", 508, 2)
        try:
            context = ssl.create_default_context() if upstream.kind == "https" else None
            return await asyncio.wait_for(asyncio.open_connection(
                upstream.host, upstream.port, ssl=context, server_hostname=upstream.host if context else None), TIMEOUT)
        except asyncio.TimeoutError:
            raise RelayError(f"The proxy {upstream.host}:{upstream.port} did not answer", 504, 4) from None
        except OSError as error:
            raise RelayError(f"The proxy {upstream.host}:{upstream.port} cannot be reached: {error}", 502, 4) from None

    async def _tunnel(self, upstream, host, port):
        """A connection through the real proxy to host:port, ready for the client's bytes."""
        up_reader, up_writer = await self._open(upstream)
        try:
            if upstream.kind in ("http", "https"):
                authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
                up_writer.write((f"CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n" + upstream.authorization() +
                                 f"{MARK}: {self.token}\r\n\r\n").encode("latin-1"))
                await up_writer.drain()
                answer = await asyncio.wait_for(up_reader.readuntil(b"\r\n\r\n"), TIMEOUT)
                status = answer.split(b" ", 2)[1:2]
                code = int(status[0]) if status and status[0].isdigit() else 0
                if code == 407:
                    raise RelayError("The proxy did not take the login saved for it", 502, 2)
                if code == 508:
                    raise RelayError("The proxy leads back to this relay", 508, 2)
                if code != 200:
                    raise RelayError(f"The proxy refused the connection to {authority} (HTTP {code or '?'})", 502, 5)
            else:
                await socks_connect(up_reader, up_writer, upstream, host, port)
            return up_reader, up_writer
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError) as error:
            up_writer.close()
            raise RelayError(f"The proxy broke off: {type(error).__name__}", 502, 1) from None
        except RelayError:
            up_writer.close()
            raise


def split_target(target: str, default: int) -> tuple[str, int]:
    target = target.strip()
    if target.startswith("["):
        host, _, rest = target[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port = target.rpartition(":") if target.count(":") == 1 else (target, "", "")
    if not host:
        raise RelayError("No address to go to", 400, 1)
    try:
        number = int(port) if port else default
    except ValueError:
        raise RelayError("A wrong port", 400, 1) from None
    if not 0 < number < 65536:
        raise RelayError("A wrong port", 400, 1)
    return host, number


async def read_socks_address(reader, kind) -> str:
    if kind == 1:
        return socket.inet_ntop(socket.AF_INET, await reader.readexactly(4))
    if kind == 4:
        return socket.inet_ntop(socket.AF_INET6, await reader.readexactly(16))
    if kind == 3:
        size = (await reader.readexactly(1))[0]
        return (await reader.readexactly(size)).decode("idna")
    raise RelayError("A SOCKS address of an unknown kind", 400, 8)


async def socks_connect(reader, writer, upstream, host, port):
    """RFC 1928 and, with a login, RFC 1929: a CONNECT through a SOCKS5 proxy; names go to it."""
    login = bool(upstream.username or upstream.password)
    writer.write(b"\x05\x02\x00\x02" if login else b"\x05\x01\x00")
    await writer.drain()
    version, method = await asyncio.wait_for(reader.readexactly(2), TIMEOUT)
    if version != 5 or method == 0xFF:
        raise RelayError("The SOCKS proxy took none of the ways to log in", 502, 2)
    if method == 2:
        user, password = upstream.username.encode("utf-8"), upstream.password.encode("utf-8")
        writer.write(bytes([1, len(user)]) + user + bytes([len(password)]) + password)
        await writer.drain()
        _, status = await asyncio.wait_for(reader.readexactly(2), TIMEOUT)
        if status != 0:
            raise RelayError("The SOCKS proxy did not take the login saved for it", 502, 2)
    try:
        address = ipaddress.ip_address(host)
        target = (b"\x01" if address.version == 4 else b"\x04") + address.packed
    except ValueError:
        name = host.encode("idna")
        target = b"\x03" + bytes([len(name)]) + name
    writer.write(b"\x05\x01\x00" + target + port.to_bytes(2, "big"))
    await writer.drain()
    version, reply, _, kind = await asyncio.wait_for(reader.readexactly(4), TIMEOUT)
    await read_socks_address(reader, kind)
    await reader.readexactly(2)
    if reply != 0:
        raise RelayError(f"The SOCKS proxy refused the connection to {host}:{port} (code {reply})", 502, reply)


async def pipe(reader, writer, up_reader, up_writer, traffic=None, after=None, sent=None):
    """Bytes both ways until one side is done. traffic: called for every piece; after: a task that
    hands on the beginning of what comes back; sent: told how much each piece that goes out holds."""
    async def copy(source, target, begun=None):
        try:
            if begun is not None:
                with contextlib.suppress(asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                    await begun
            while data := await source.read(CHUNK):
                if traffic is not None:
                    traffic()
                if sent is not None and target is up_writer:
                    sent(len(data))
                target.write(data)
                await target.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            with contextlib.suppress(Exception):
                if target.can_write_eof():
                    target.write_eof()
    try:
        await asyncio.gather(copy(reader, up_writer), copy(up_reader, writer, after))
    finally:
        for side in (writer, up_writer):
            with contextlib.suppress(Exception):
                side.close()


RELAY = ProxyRelay()
