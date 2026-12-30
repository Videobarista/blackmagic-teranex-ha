"""Check that a Home Assistant integration only talks to its own device.

Runs with the Python standard library only (no installs), on Python 3.10+.
It reads the integration's manifest and source code and fails when it finds
anything that could send data elsewhere:

1. Manifest: exactly the expected local IoT class and connectivity, no
   dependencies, no discovery other than the exact matcher allowed below,
   and no Python requirements other than the ones allowed below.
2. Files: only Python, JSON, YAML and the brand images, so no code in a
   form this check cannot read.
3. No listeners: nothing opens a server, webhook, HTTP view or UDP socket.
4. One kind of connection: this integration speaks the Teranex Ethernet
   Protocol over a plain TCP stream, so the only connection allowed is
   asyncio.open_connection(), only in the file listed below, and only to the
   host and port the client was created with. No HTTP client at all.
5. Nothing that bypasses these checks: no other processes, and no code that
   is built, imported or looked up by name at run time.
6. No hard-coded addresses: no URLs with a host, host names or IP addresses
   in the code; every address comes from the configuration.

What it does not cover: Home Assistant itself. The runtime side (every
connection goes to the configured host and port) is checked by the tests.

Usage: python3 scripts/check_local_only.py [path/to/custom_components/<domain>]
"""

from __future__ import annotations

import ast
import ipaddress
import json
from pathlib import Path
import re
import sys

# ---------------------------------------------------------------------------
# Settings per integration
# ---------------------------------------------------------------------------
# The Teranex is controlled over one TCP connection (port 9800 by default).
# The protocol client in protocol.py opens it; nothing else may.
CONNECTION_FILES = {"protocol.py"}
# The only call that may open that connection: asyncio's TCP stream helper.
ALLOWED_CONNECT_CALLS = {("asyncio", "open_connection")}
# Its first two arguments must be exactly these: the host and port the client
# was created with, which come from the config entry. A literal address, or
# an address taken from anything else, fails the check.
CONNECTION_TARGET = ("self.host", "self.port")
# No HTTP at all, so no file may create a Home Assistant HTTP client session.
SESSION_FILES: set[str] = set()
# Names of a client object through which connect calls may be made outside
# CONNECTION_FILES. None: the rest of the code only uses TeranexClient's own
# methods (async_start, async_send, ...), never a connect call.
CLIENT_NAMES: set[str] = set()
# The IoT class the manifest must declare: the unit pushes every change over
# the local network.
EXPECTED_IOT_CLASS = "local_push"
# Python requirements that are allowed (none: standard library only).
ALLOWED_REQUIREMENTS: set[str] = set()
# Home Assistant integrations this one may depend on (none needed).
ALLOWED_DEPENDENCIES: set[str] = set()
# Discovery that is allowed, exactly as written here. Zeroconf lets Home
# Assistant notice the mDNS announcement a Teranex makes on the local
# network (_blackmagic._tcp with class Teranex). Home Assistant listens for
# it, not the integration, and the integration only takes the announced
# address and port, which then go through the same single connection call
# as an address entered by hand. Any other discovery, or a looser matcher
# (another service type, or no class), fails the check.
ALLOWED_DISCOVERY: dict[str, list[dict[str, object]]] = {
    "zeroconf": [{"type": "_blackmagic._tcp.local.", "properties": {"class": "teranex"}}],
}
# Literal addresses that are allowed in the code (none needed here).
ALLOWED_ADDRESSES: set[str] = set()
# File types that may exist in the integration folder: Python code, the
# manifest and translations (JSON), services and quality scale (YAML) and
# the brand icons (PNG). __pycache__ folders, Python's own cache of the same
# source files, are skipped.
ALLOWED_SUFFIXES = {".json", ".png", ".py", ".yaml"}
# Single files of another type that are allowed, by path inside the
# integration folder (none: the brand folder holds only the icons, and the
# note that explains them lives in Brand/ at the repository root).
ALLOWED_FILES: set[str] = set()
# How the manifest says the integration connects, which users filter on in
# the Marketplace: only over the local network, never "cloud" or anything else.
EXPECTED_CONNECTIVITY = ["network"]
# Modules this integration has no reason to use at all: it speaks a plain
# TCP text protocol, never makes an HTTP request and never builds a URL.
EXTRA_FORBIDDEN_MODULES = {
    "aiohttp",
    "homeassistant.helpers.aiohttp_client",
    "urllib",
}

# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------
FORBIDDEN_DEPENDENCIES = {"cloud", "webhook"}
# Discovery makes Home Assistant watch the network (or, for MQTT, a broker)
# on the integration's behalf. Only what ALLOWED_DISCOVERY lists may be used.
FORBIDDEN_MANIFEST_KEYS = {"bluetooth", "dhcp", "homekit", "mqtt", "ssdp", "zeroconf"}
# Modules that talk to the network on their own, serve, start other
# processes or load code at run time.
FORBIDDEN_MODULES = {
    "aiohttp.web",
    "ftplib",
    "http.client",
    "http.server",
    "httpx",
    "importlib",
    "multiprocessing",
    "paho",
    "requests",
    "smtplib",
    "socket",
    "socketserver",
    "subprocess",
    "telnetlib",
    "urllib.request",
    "websockets",
    "xmlrpc",
    "homeassistant.components.cloud",
    "homeassistant.components.http",
    "homeassistant.components.mqtt",
    "homeassistant.components.webhook",
    "homeassistant.helpers.httpx_client",
} | EXTRA_FORBIDDEN_MODULES
# Calls that listen for incoming connections or open a UDP socket.
LISTEN_CALLS = {
    "create_datagram_endpoint",
    "create_server",
    "create_unix_server",
    "register_view",
    "start_server",
    "start_unix_server",
}
# Calls that open outgoing connections.
CONNECT_CALLS = {
    "create_connection",
    "open_connection",
    "open_unix_connection",
    "sock_connect",
    "ws_connect",
}
SESSION_METHODS = {"delete", "get", "head", "options", "patch", "post", "put", "request"}
SESSION_FACTORIES = {"async_create_clientsession", "async_get_clientsession"}
# Calls that start another process, which could reach the network freely.
PROCESS_CALLS = {"create_subprocess_exec", "create_subprocess_shell"}
OS_PROCESS_CALLS = {"popen", "startfile", "system"}
OS_PROCESS_PREFIXES = ("exec", "spawn", "posix_spawn")
# Built-in functions that run or import code this check cannot read.
DYNAMIC_CALLS = {"__import__", "compile", "eval", "exec"}
# A string naming a network API could be used with getattr() to reach it
# without a visible call or import.
NETWORK_NAMES = LISTEN_CALLS | CONNECT_CALLS | SESSION_FACTORIES | PROCESS_CALLS | DYNAMIC_CALLS

_URL = re.compile(r"\b(?:https?|wss?|ftp|mqtts?|tcp|udp)://([^\s/'\"{}]+)", re.IGNORECASE)
_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_IPV6 = re.compile(r"(?<![\w:.])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:.])")
_TLDS = (
    "app|arpa|at|be|biz|ch|cloud|cn|co|com|de|dev|dk|es|eu|fi|fr|home|info|io|it|"
    "jp|lan|local|me|net|nl|no|org|pl|ru|se|site|tv|uk|us|xyz"
)
_HOSTNAME = re.compile(rf"(?:[a-z0-9-]+\.)+(?:{_TLDS})\.?", re.IGNORECASE)


def _is_ip(text: str) -> bool:
    """Return whether text is a valid IP address (a version number is not)."""
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _call_name(node: ast.Call) -> tuple[str, str]:
    """Return (attribute or function name, name of the object it is called on)."""
    func = node.func
    if isinstance(func, ast.Attribute):
        owner = func.value
        if isinstance(owner, ast.Attribute):
            return func.attr, owner.attr
        if isinstance(owner, ast.Name):
            return func.attr, owner.id
        return func.attr, ""
    if isinstance(func, ast.Name):
        return func.id, ""
    return "", ""


def _connection_target(node: ast.Call) -> tuple[str, str]:
    """Return the host and port arguments of a connect call, as source text."""
    args = [ast.unparse(arg) for arg in node.args[:2]]
    keywords = {kw.arg: ast.unparse(kw.value) for kw in node.keywords if kw.arg}
    host = args[0] if args else keywords.get("host", "")
    port = args[1] if len(args) > 1 else keywords.get("port", "")
    return host, port


def check_manifest(integration: Path) -> list[str]:
    """Check the manifest for cloud use, discovery and extra requirements."""
    manifest = json.loads((integration / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    iot_class = str(manifest.get("iot_class", ""))
    if iot_class != EXPECTED_IOT_CLASS:
        problems.append(f"manifest.json: iot_class is {iot_class!r}, not {EXPECTED_IOT_CLASS!r}")
    connectivity = manifest.get("connectivity")
    if connectivity != EXPECTED_CONNECTIVITY:
        problems.append(
            f"manifest.json: connectivity is {connectivity!r}, not {EXPECTED_CONNECTIVITY!r}"
        )
    dependencies = set(manifest.get("dependencies", [])) | set(
        manifest.get("after_dependencies", [])
    )
    for dependency in sorted(dependencies):
        if dependency in FORBIDDEN_DEPENDENCIES or dependency not in ALLOWED_DEPENDENCIES:
            problems.append(f"manifest.json: depends on {dependency!r}")
    for key in sorted(FORBIDDEN_MANIFEST_KEYS & set(manifest)):
        if manifest[key] != ALLOWED_DISCOVERY.get(key):
            problems.append(f"manifest.json: declares {key!r} discovery that is not allowed")
    for requirement in manifest.get("requirements", []):
        name = re.split(r"[<>=!~\[; @]", requirement, maxsplit=1)[0].lower()
        if name not in {r.lower() for r in ALLOWED_REQUIREMENTS}:
            problems.append(f"manifest.json: requirement {requirement!r} is not allowed")
    return problems


def check_files(integration: Path) -> list[str]:
    """Check that the folder holds nothing this check cannot read."""
    problems = []
    for path in sorted(integration.rglob("*")):
        relative = path.relative_to(integration.parent)
        if "__pycache__" in relative.parts:
            continue
        if path.relative_to(integration).as_posix() in ALLOWED_FILES and not path.is_symlink():
            continue
        if path.is_symlink():
            problems.append(f"{relative}: symbolic link")
        elif path.is_file() and path.suffix.lower() not in ALLOWED_SUFFIXES:
            problems.append(f"{relative}: file type {path.suffix or '(none)'!r} is not allowed")
    return problems


def _check_call(node: ast.Call, path: Path, where: str) -> list[str]:
    """Check one call for listening, connecting, processes and dynamic code."""
    name, owner = _call_name(node)
    bare = isinstance(node.func, ast.Name)
    if name in LISTEN_CALLS:
        return [f"{where}: {name}() listens for connections"]
    if name in CONNECT_CALLS:
        if path.name not in CONNECTION_FILES:
            if owner in CLIENT_NAMES:
                return []
            return [f"{where}: {name}() outside {sorted(CONNECTION_FILES)}"]
        if (owner, name) not in ALLOWED_CONNECT_CALLS:
            return [f"{where}: {owner + '.' if owner else ''}{name}() is not an allowed connection"]
        host, port = _connection_target(node)
        if (host, port) != CONNECTION_TARGET:
            return [f"{where}: {name}() connects to ({host}, {port}), not {CONNECTION_TARGET}"]
        return []
    if name in SESSION_METHODS and "session" in owner.lower() and path.name not in SESSION_FILES:
        return [f"{where}: {owner}.{name}() outside {sorted(SESSION_FILES)}"]
    if name in SESSION_FACTORIES and path.name not in SESSION_FILES:
        return [f"{where}: {name}() outside {sorted(SESSION_FILES)}"]
    if name in PROCESS_CALLS or (
        owner == "os" and (name in OS_PROCESS_CALLS or name.startswith(OS_PROCESS_PREFIXES))
    ):
        return [f"{where}: {name}() starts another process"]
    if bare and name in DYNAMIC_CALLS:
        return [f"{where}: {name}() runs code this check cannot read"]
    return []


def _check_string(text: str, where: str) -> list[str]:
    """Check one string constant for addresses and names of network APIs."""
    if text in ALLOWED_ADDRESSES:
        return []
    problems = []
    if text in NETWORK_NAMES or text in FORBIDDEN_MODULES:
        problems.append(f"{where}: names {text!r}, which could reach it at run time")
    for match in _URL.finditer(text):
        problems.append(f"{where}: hard-coded address {match.group(0)!r}")
    for match in (*_IPV4.finditer(text), *_IPV6.finditer(text)):
        candidate = match.group(0)
        ipv6_shaped = "::" in candidate or candidate.count(":") == 7
        if _is_ip(candidate) and (":" not in candidate or ipv6_shaped):
            problems.append(f"{where}: hard-coded IP address {candidate!r}")
    if _HOSTNAME.fullmatch(text.strip()):
        problems.append(f"{where}: hard-coded host name {text!r}")
    return problems


def check_source(path: Path, relative: str) -> list[str]:
    """Check one Python file of the integration."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
    problems = []

    for node in ast.walk(tree):
        where = f"{relative}:{getattr(node, 'lineno', '?')}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                + [f"{node.module}.{alias.name}" for alias in node.names if node.module]
            )
            for name in names:
                if any(name == m or name.startswith(f"{m}.") for m in FORBIDDEN_MODULES):
                    problems.append(f"{where}: imports {name}")
        elif isinstance(node, ast.Call):
            problems += _check_call(node, path, where)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            problems += _check_string(node.value, where)
    return problems


def find_integration(argv: list[str]) -> Path:
    """Return the integration folder (argument, or the only one in custom_components)."""
    if len(argv) > 1:
        return Path(argv[1])
    root = Path(__file__).resolve().parents[1] / "custom_components"
    folders = [p for p in root.iterdir() if (p / "manifest.json").is_file()]
    if len(folders) != 1:
        raise SystemExit(f"Expected one integration in {root}, found {len(folders)}")
    return folders[0]


def main(argv: list[str]) -> int:
    """Run all checks and report."""
    integration = find_integration(argv)
    problems = check_manifest(integration) + check_files(integration)
    files = sorted(path for path in integration.rglob("*.py") if "__pycache__" not in path.parts)
    for path in files:
        problems += check_source(path, str(path.relative_to(integration.parent)))

    print(f"Local-only check of {integration.name}: {len(files)} Python files")
    if problems:
        for problem in problems:
            print(f"  FAIL {problem}")
        return 1
    print(
        f"  OK   manifest: {EXPECTED_IOT_CLASS}, connectivity {EXPECTED_CONNECTIVITY[0]},"
        " no dependencies or requirements"
    )
    print(f"  OK   discovery: only {', '.join(sorted(ALLOWED_DISCOVERY))} for the Teranex itself")
    print("  OK   only Python, JSON, YAML and brand images in the integration folder")
    print("  OK   no listeners, webhooks, HTTP views or UDP sockets")
    print("  OK   no HTTP clients: plain TCP to the Teranex only")
    print(
        f"  OK   one connection call, in {', '.join(sorted(CONNECTION_FILES))}, "
        f"to {CONNECTION_TARGET[0]}:{CONNECTION_TARGET[1]}"
    )
    print("  OK   no other processes, no code loaded or looked up at run time")
    print("  OK   no hard-coded addresses")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
