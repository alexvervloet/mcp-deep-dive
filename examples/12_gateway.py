"""
examples/12_gateway.py: a toy MCP gateway with a private registry (offline, no key).

One host talking to one server is the shape of every example so far. A company
runs dozens of servers and hundreds of callers. The pattern teams use for that
is a REGISTRY (a catalog of approved servers) plus a GATEWAY (one proxy that
every tool call goes through). This file builds a small version of both in
front of two of this repo's own servers, servers/calculator.py and
servers/notes.py.

What the gateway does here:

  - Reads a private registry: two entries shaped like the official MCP
    Registry's `server.json` (name, description, version), with a local
    launch hint in `_meta` because these servers are scripts, not packages.
  - Connects to each server once and builds one combined catalog. Tool names
    get a server prefix (`calc__calculator`, `notes__save_note`) so two
    servers can each have a tool with the same name.
  - Applies a per-caller allowlist twice: when a caller lists tools (it only
    sees what it may call) and when it calls one (a denied call never reaches
    the server).
  - Appends one JSON audit line per call to workspace/gateway_audit.jsonl,
    allowed or denied.

What it leaves out, on purpose. The caller name is a plain string argument.
A real gateway gets the caller from a verified OAuth token issued for the
gateway, then obtains a separate downstream credential for each server
(token exchange, or a secret it holds). It never forwards the caller's token.
A real gateway is also a network service that speaks MCP on both sides. This
one is a Python class so the policy logic stays readable. There is no rate
limiting, no description screening, and no TLS. README Section 12 covers
those.

Run it (offline, no key):

    python examples/12_gateway.py
"""

import hashlib
import json
import os
import sys
import time
import uuid
from contextlib import AsyncExitStack

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from client.mcp_client import REPO_ROOT, MCPClient, run

WORKSPACE = os.path.join(REPO_ROOT, "workspace")
AUDIT_PATH = os.path.join(WORKSPACE, "gateway_audit.jsonl")
LAUNCH_KEY = "com.example.internal/launch"

# --- the private registry ----------------------------------------------------
# Each entry uses the three fields the official server.json schema requires:
# `name` (reverse-DNS, exactly one slash), `description`, and `version`. A
# public entry would also list `packages` (npm, pypi, oci, ...) or `remotes`
# (a URL). These two servers are local scripts with no package, so the launch
# hint goes in `_meta` under a namespaced key, which the schema allows.
# `prefix` is gateway configuration, not part of server.json.
PRIVATE_REGISTRY = [
    {
        "name": "com.example.internal/calculator",
        "description": "Safe arithmetic.",
        "version": "1.0.0",
        "_meta": {LAUNCH_KEY: {"script": "servers/calculator.py", "prefix": "calc"}},
    },
    {
        "name": "com.example.internal/notes",
        "description": "Nimbus Notes knowledge base: search and save notes.",
        "version": "1.0.0",
        "_meta": {LAUNCH_KEY: {"script": "servers/notes.py", "prefix": "notes"}},
    },
]

# --- the policy --------------------------------------------------------------
# Which caller may use which gateway tool. Anything not listed is denied,
# including callers the gateway has never heard of.
ALLOWLIST = {
    "support-bot": {"calc__calculator", "notes__search_notes"},
    "editor": {"notes__search_notes", "notes__save_note"},
}

SEP = "__"  # some providers' function-name rules reject dots, so no "calc.calculator"


class ToyGateway:
    """One front door for many MCP servers: catalog, allowlist, audit."""

    def __init__(self, registry, allowlist, audit_path):
        self.registry = registry
        self.allowlist = allowlist
        self.audit_path = audit_path
        self.run_id = uuid.uuid4().hex[:8]
        self._stack = AsyncExitStack()
        self._clients = {}  # prefix -> MCPClient
        self._catalog = {}  # gateway tool name -> (prefix, server name, ToolInfo)

    async def __aenter__(self):
        for entry in self.registry:
            launch = entry["_meta"][LAUNCH_KEY]
            client = await self._stack.enter_async_context(MCPClient(launch["script"]))
            self._clients[launch["prefix"]] = client
            for tool in await client.list_tools():
                gateway_name = f"{launch['prefix']}{SEP}{tool.name}"
                self._catalog[gateway_name] = (launch["prefix"], entry["name"], tool)
        return self

    async def __aexit__(self, *exc):
        await self._stack.aclose()

    def all_tools(self):
        return sorted(self._catalog)

    def list_tools(self, caller):
        """The caller's view of the catalog: only tools it may call."""
        allowed = self.allowlist.get(caller, set())
        return [name for name in self.all_tools() if name in allowed]

    async def call_tool(self, caller, name, arguments):
        started = time.perf_counter()
        if name not in self._catalog:
            decision, reason, output = "deny", "unknown tool", None
        elif name not in self.allowlist.get(caller, set()):
            decision, reason, output = "deny", "not on caller's allowlist", None
        else:
            prefix, _, tool = self._catalog[name]
            output = await self._clients[prefix].call_tool(tool.name, arguments)
            decision, reason = "allow", ""
        self._audit(caller, name, arguments, decision, reason, started)
        if decision == "deny":
            return f"[gateway denied] {caller} may not call {name}: {reason}"
        return output

    def _audit(self, caller, name, arguments, decision, reason, started):
        # Raw arguments can hold personal data or secrets, so this log keeps
        # the argument names and a hash of the values. The hash lets you match
        # a log line to a known request later without storing the request.
        # Some teams must log full parameters for compliance; that is a policy
        # choice with a retention and access cost.
        canonical = json.dumps(arguments, sort_keys=True).encode()
        line = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "run": self.run_id,
            "caller": caller,
            "tool": name,
            "server": self._catalog[name][1] if name in self._catalog else None,
            "decision": decision,
            "reason": reason,
            "arg_names": sorted(arguments),
            "args_sha256": hashlib.sha256(canonical).hexdigest()[:12],
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        os.makedirs(os.path.dirname(self.audit_path), exist_ok=True)
        with open(self.audit_path, "a", encoding="utf-8") as f:  # append-only
            f.write(json.dumps(line) + "\n")


def note_path(title):
    # Same file name rule as servers/notes.py save_note.
    return os.path.join(WORKSPACE, title.replace(" ", "_") + ".md")


async def main():
    denied_file = note_path("gateway_demo_denied")
    allowed_file = note_path("gateway_demo_allowed")
    for path in (denied_file, allowed_file):  # start clean so the check below means something
        if os.path.exists(path):
            os.remove(path)

    async with ToyGateway(PRIVATE_REGISTRY, ALLOWLIST, AUDIT_PATH) as gw:
        print("1) registry -> catalog")
        for entry in PRIVATE_REGISTRY:
            print(f"   {entry['name']} v{entry['version']}")
        print(f"   gateway catalog: {gw.all_tools()}")

        print("\n2) each caller's tools/list (filtered by the allowlist)")
        for caller in ("support-bot", "editor", "intruder"):
            print(f"   {caller:12} sees {gw.list_tools(caller)}")

        print("\n3) calls through the gateway")
        calls = [
            ("support-bot", "calc__calculator", {"expression": "12 * 4"}),
            ("support-bot", "notes__search_notes", {"query": "trash"}),
            ("support-bot", "notes__save_note", {"title": "gateway_demo_denied", "body": "x"}),
            ("editor", "notes__save_note", {"title": "gateway_demo_allowed", "body": "ok"}),
            ("editor", "calc__calculator", {"expression": "1 + 1"}),
            ("intruder", "notes__search_notes", {"query": "plans"}),
        ]
        for caller, tool, args in calls:
            out = await gw.call_tool(caller, tool, args)
            print(f"   {caller:12} {tool:20} -> {out}")

        print("\n4) did the denied call reach the notes server?")
        print(f"   gateway_demo_denied.md exists:  {os.path.exists(denied_file)}")
        print(f"   gateway_demo_allowed.md exists: {os.path.exists(allowed_file)}")

        print(f"\n5) audit lines for this run (from {os.path.relpath(AUDIT_PATH, REPO_ROOT)})")
        with open(AUDIT_PATH, encoding="utf-8") as f:
            for raw in f:
                line = json.loads(raw)
                if line["run"] == gw.run_id:
                    print(f"   {line['decision']:5} {line['caller']:12} {line['tool']:20} "
                          f"args={line['arg_names']} sha={line['args_sha256']} {line['reason']}")


if __name__ == "__main__":
    run(main())
