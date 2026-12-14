"""Read presence from the router's local web interface."""

from dataclasses import dataclass
from http.client import HTTPException
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
from ipaddress import IPv4Address, IPv4Network
import json
import re
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .auth import login_form

MAX_RESPONSE = 1024 * 1024
LAN_NETWORKS = tuple(
    IPv4Network(network)
    for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class RouterError(Exception):
    """The router returned an invalid response or became unreachable."""


class InvalidAuth(RouterError):
    """The router rejected authentication."""


@dataclass(frozen=True)
class Host:
    """A device as reported by the cable box."""

    name: str
    ip: str | None
    active: bool
    last_seen: str | None = None
    link: str | None = None


def normalize_mac(address: object) -> str | None:
    """Convert the MAC formats returned by the host and Wi-Fi endpoints."""
    if not isinstance(address, str):
        return None
    address = address.lower().replace(":", "").replace("-", "")
    if not re.fullmatch(r"[a-f0-9]{12}", address):
        return None
    return ":".join(address[index:index + 2] for index in range(0, 12, 2))


def optional_text(value: object) -> str | None:
    """Keep short, non-empty text fields from the router."""
    if not isinstance(value, str):
        return None
    return value.strip()[:120] or None


def parse_hosts(payload: object) -> dict[str, Host]:
    """Decode the host snapshot without retaining unrelated router data."""
    try:
        rows = payload[0]["hosts"]["list"]
    except (IndexError, KeyError, TypeError):
        raise RouterError("Unexpected host list") from None
    if not isinstance(rows, list):
        raise RouterError("Unexpected host list")
    hosts = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        mac = normalize_mac(row.get("macaddress"))
        active = row.get("active")
        if mac is None or not isinstance(active, bool):
            continue
        name = optional_text(row.get("hostname"))
        try:
            raw_ip = row.get("ipaddress")
            ip = str(IPv4Address(raw_ip)) if isinstance(raw_ip, str) else None
        except ValueError:
            ip = None
        previous = hosts.get(mac)
        if previous is None or active or not previous.active:
            hosts[mac] = Host(
                name or mac,
                ip,
                active,
                optional_text(row.get("lastseen")),
                optional_text(row.get("link")),
            )
    if rows and not hosts:
        raise RouterError("Host list contains no recognized devices")
    return hosts


class NoRedirect(HTTPRedirectHandler):
    """Prevent requests and login data from following redirects."""

    def redirect_request(self, *args, **kwargs):
        return None


class Router:
    """A cookie-backed session used by one polling coordinator."""

    def __init__(self, address: str, password: str) -> None:
        ip = IPv4Address(address)
        if not any(ip in network for network in LAN_NETWORKS):
            raise ValueError("The router must have a private IPv4 address")
        if not password or len(password.encode()) > 256 or re.search(r"[\r\n\0]", password):
            raise InvalidAuth("Invalid password format")
        self.origin = f"http://{ip}"
        self.password = password
        self.cookies = CookieJar()
        self.opener = build_opener(
            ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(self.cookies)
        )
        self.logged_in = False
        self.closed = False
        self.lock = Lock()

    def _cookie(self, name: str, request: Request) -> str:
        # Use a separate request so urllib supplies the current cookie header
        # when it actually sends the request.
        probe = Request(request.full_url)
        self.cookies.add_cookie_header(probe)
        cookies = SimpleCookie(probe.get_header("Cookie", ""))
        return unquote(cookies[name].value) if name in cookies else ""

    def _request(self, path: str, form: dict | None = None) -> tuple[int, object]:
        headers = {"Accept": "application/json", "Referer": self.origin + "/"}
        data = None
        if form is not None:
            data = urlencode(form).encode("ascii")
            headers["Origin"] = self.origin
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=utf-8"
        request = Request(f"{self.origin}/api/v1/{path}", data=data, headers=headers)
        csrf = self._cookie("Host-csrf_token", request)
        if csrf:
            if not re.fullmatch(r"[!-~]{1,256}", csrf):
                raise RouterError("Invalid session cookie")
            request.add_header("X-Csrf-Token", csrf)
        try:
            with self.opener.open(request, timeout=8) as response:
                if form is not None:
                    return response.status, None
                body = response.read(MAX_RESPONSE + 1)
        except HTTPError as error:
            status = error.code
            error.close()
            return status, None
        except (URLError, OSError, HTTPException):
            raise RouterError("Router connection failed") from None
        if len(body) > MAX_RESPONSE:
            raise RouterError("Router response exceeds 1 MiB")
        try:
            return response.status, json.loads(body)
        except (ValueError, RecursionError):
            raise RouterError("Router response is not valid JSON") from None

    def _login(self) -> None:
        self.cookies.clear()
        status, _ = self._request("login-params", {"login": "admin"})
        if status != 201:
            raise RouterError(f"Login challenge returned HTTP {status}")
        request = Request(f"{self.origin}/api/v1/login")
        salt = self._cookie("salt", request)
        nonce = self._cookie("nonce", request)
        if not re.fullmatch(r"[./A-Za-z0-9]{1,16}", salt) or not re.fullmatch(r"[0-9]{1,32}", nonce):
            raise RouterError("Unrecognized login challenge")
        status, _ = self._request("login", login_form(self.password, salt, nonce))
        if status in (400, 401, 403):
            raise InvalidAuth("Router login rejected")
        if status != 201:
            raise RouterError(f"Login returned HTTP {status}")
        self.logged_in = True
        status, payload = self._request("authenticated")
        if status in (401, 403) or (
            status == 200 and payload in ([{"authenticated": "false"}], [{"authenticated": False}])
        ):
            self.logged_in = False
            raise InvalidAuth("Router did not authenticate this session")
        if status != 200 or payload not in ([{"authenticated": "true"}], [{"authenticated": True}]):
            raise RouterError("Unexpected authentication response")

    def get_hosts(self) -> dict[str, Host]:
        """Read the host snapshot."""
        return parse_hosts(self.read("hosts"))

    def read(self, path: str) -> object:
        """Read one API endpoint and renew an expired session once."""
        with self.lock:
            if self.closed:
                raise RouterError("Router session is closed")
            if not self.logged_in:
                self._login()
            status, payload = self._request(path)
            if status in (401, 403):
                self.logged_in = False
                self._login()
                status, payload = self._request(path)
            if status != 200:
                raise RouterError(f"Router read returned HTTP {status}")
            return payload

    def close(self) -> None:
        """End the local login when the entry is unloaded."""
        with self.lock:
            self.closed = True
            try:
                if self.logged_in:
                    self._request("logout", {})
            except RouterError:
                pass
            finally:
                self.logged_in = False
                self.cookies.clear()
