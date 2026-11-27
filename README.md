# MCP (Model Context Protocol): A Guided Deep Dive

A hands-on playground for learning the **Model Context Protocol** from the ground up. It's
the open standard for handing an LLM tools, data, and prompts from a separate process.
You'll build MCP servers, write a client that talks to them, and finally let a model drive
those tools over the protocol, understanding every moving part along the way. The three
primitives (tools, resources, prompts), self-describing JSON-RPC requests, stdio against
HTTP transports, MRTR, cacheable discovery, wiring a server into a real host, the
security model, and the registry and gateway pattern for running many servers. It targets MCP `2026-07-28` and the official Python SDK v2.

Here's what makes this repo click. Most of it runs offline and free. A server and a client
talk to each other with no model involved, so Sections 2 through 7 (your first server, the
client, resources, prompts, a multi-tool server) need no API key at all. You only need a
provider for Section 8 and the capstone, where an LLM host chooses tools.

This repo is standalone and teaches everything it needs on its own. It goes far deeper than
the "Bonus: MCP" section of the
[Agents deep dive](https://github.com/alexvervloet/agents-deep-dive), where Section 8 here
is that agent loop with tools served over MCP. Its security section builds on the
[Prompt Injection deep dive](https://github.com/alexvervloet/prompt-injection-deep-dive).
Its code depends on neither.

Like its siblings, walk through it. Each section ends with something to run, and the first
six run offline and free. [EXERCISES.md](EXERCISES.md) has a predict-then-run prompt for
each section.

---

## 0. The one big idea

> **MCP is a standard way to hand an LLM tools, data, and prompt templates from a separate
> process. Write the server once, and any MCP-speaking client or host can discover and use
> it.**

That's the whole repo. Before MCP, every app re-implemented its own tools and glued them
to its own model in its own way. MCP makes the connector standard. A server exposes
capabilities. A client, sitting inside a host like Claude Desktop, an IDE, or the capstone
here, connects and uses them over plain JSON-RPC. The model never knows or cares where a
tool came from. To it, a tool is a name, a description, and a schema. Everything below,
from resources and prompts to HTTP transport and security, is a small addition to that one
idea. Hold onto it and none of this feels complicated.

---

## 1. Setup (5 minutes)

```bash
# 1. Create an isolated Python environment
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies (the official MCP SDK + a provider SDK)
pip install -r requirements.txt

# 3. Copy the env file: offline sections need no key; §8 + capstone do
cp .env.example .env
#    (Real provider instead of the mock? Its key goes in your OS keychain,
#     not .env: see ../docs/SECRETS.md, then run scripts as `secrun python ...`.)

# 4. Confirm everything is wired up (makes no API call, costs nothing)
secrun python check_setup.py
```

The `mcp` SDK and Python 3.11+ are required for everything. A `PROVIDER` and its key are
required only for the LLM-in-the-loop sections, Section 8 and the capstone.

| `PROVIDER` | Used for | Key needed |
|------------|----------|------------|
| *(none)* | Sections 2-7: server to client with **no model**. Fully offline. | none |
| `openai` (default) | The host loop (§8 + capstone): OpenAI chat + function calling. | `OPENAI_API_KEY` |
| `claude` | The host loop (§8 + capstone): Claude messages + tool use. | `ANTHROPIC_API_KEY` |

> **MCP-first means free-first.** The protocol is the subject, and the protocol doesn't
> need a model. You can learn the entire mechanism, covering servers, the three
> primitives, transports, and even the security model, without spending a cent. The LLM
> shows up only at the end, to use what you built.

---

## 2. The protocol in one page

```bash
python examples/01_protocol.py
```

MCP is a small, boring idea, and the vocabulary is worth getting straight before you launch
anything.

- **Host.** The app the user interacts with, whether that's Claude Desktop, an IDE, or the
  capstone here. It contains one or more clients.
- **Client.** A connector inside the host that holds one connection to one server and
  speaks the protocol.
- **Server.** A separate program that exposes capabilities. It contains no model. It
  answers requests.

They talk over JSON-RPC 2.0, plain JSON request and response, across a transport: `stdio`
for a local subprocess, or streamable `HTTP/SSE` for a network service. And a server
exposes exactly three primitives, which the rest of the repo walks through one at a
time.

MCP `2026-07-28` has **no initialize handshake and no protocol session**. Each
request carries the protocol version, client identity, and capabilities it needs;
`server/discover` is optional. See [PROTOCOL_2026.md](PROTOCOL_2026.md) for the
production migration and compatibility notes.

| Primitive | What it is | Who's in control |
|-----------|-----------|------------------|
| **Tool** | A function the model can *call* to act | **Model**-controlled |
| **Resource** | Read-only *data* exposed by URI (like a GET) | **App**-controlled |
| **Prompt** | A reusable, parameterized prompt *template* | **User**-controlled |

---

## 3. Your first server, and the raw client

```bash
python examples/02_first_server_and_client.py
```

Section 2 showed the JSON messages. Here you send real ones, using the official SDK's
client API with no wrapper, so you see the actual ceremony exactly as the SDK docs describe
it. The server, [servers/calculator.py](servers/calculator.py), is a dozen lines: an
`MCPServer` instance with one `@mcp.tool()` function. The client spawns it as a subprocess
over stdio, the high-level `Client` selects modern MCP automatically, then it runs
`list_tools()` and `call_tool(...)`. This is the only example that uses the raw API
directly. After this we use a small `MCPClient` wrapper so the protocol stays in focus
instead of the async boilerplate.

---

## 4. A client that lists and calls a tool

```bash
python examples/03_client_calls_tool.py
```

This is the free-first runnable to really sit with. Same idea as §3, where a client lists
and calls a tool, but through the small [`MCPClient`](client/mcp_client.py) wrapper, so the
steps stand out: connect, list, call. It proves the core claim of the whole repo. You write
a server once, and any MCP-speaking client can discover and use its tools, with no LLM
anywhere. Everything later is a small addition to exactly this.

---

## 5. Resources, read-only data for the model

```bash
python examples/04_resources.py
```

A tool is something the model calls to act. A resource is read-only data the
server publishes by URI, closer to a GET endpoint than a function call. The distinction is
about control. Your application decides to read a resource and put its contents into the
model's context. The model doesn't invoke it. The [notes server](servers/notes.py) exposes
a static resource, `notes://all`, and a templated one, `notes://note/{key}`. The example
lists and reads them, still with no LLM.

---

## 6. Prompts, reusable templates served by MCP

```bash
python examples/05_prompts.py
```

The third primitive. A prompt is a parameterized template the server owns and the user
picks, like the slash-commands in a chat app (`/summarize`). Why serve prompts over a
protocol instead of hard-coding them in the host? Because the server is the expert on its
own data. The team that runs the notes server can ship a good "summarize my notes" prompt
with the correct field names and the right tone, and improve it server-side without every
host re-implementing it. The host lists what's available and offers it to the user.

---

## 7. A real, many-tool server

```bash
python examples/06_multi_tool_server.py
```

So far, one tool at a time. Real servers expose a handful of related tools, and the client
discovers them all the same way. This connects to [servers/toolbox.py](servers/toolbox.py),
which has calculator, search_notes, word_count, and save_note plus resources and a prompt,
and exercises several over one connection. Two things to notice. You didn't change the
client to get new tools; the server grew and `tools/list` returns more. And `save_note` has
a side effect, since it writes a file, which is exactly the kind of tool you gate behind
approval once a model is driving, as in §8 and §11.

---

## 8. Put an LLM in the loop

```bash
secrun python examples/07_llm_calls_mcp_tools.py     # needs a key
```

The first example that costs money. Everything before it was offline. Now a model drives
the MCP tools. The host lists the server's tools, describes them to the model, and when the
model asks to call one, the host runs it over the protocol and feeds the result back. This
is the agent loop from the Agents deep dive with one change: the tools live in a separate
process behind MCP. And the model has no idea the tools came from an MCP server. To it they're
names, descriptions, and schemas. That invisibility is the reason MCP exists. The loop
lives in [host/loop.py](host/loop.py), and it carries over the agent-dive safety logic: a
`max_steps` ceiling, approval for side-effecting tools, and in-band error results so a
failing tool doesn't crash the host.

---

## 9. Transports, stdio against HTTP

```bash
# terminal 1: start the HTTP server and leave it running
python servers/calculator_http.py
# terminal 2:
python examples/08_http_transport.py
```

The stdio examples launched the server themselves as a subprocess. An HTTP server is
different. It's already running somewhere and you connect to it by URL. Same tools, same
`tools/list` and `tools/call`, with a network transport underneath. Rule of thumb: stdio
for local tools that ship with the host as a subprocess on your machine, streamable HTTP
for a shared service that several hosts connect to over the network.

### Self-contained, routable requests

Run the example and inspect its raw HTTP call. Modern MCP requires
`MCP-Protocol-Version`, `Mcp-Method`, and, for a named primitive, `Mcp-Name`.
Gateways and rate limiters can route on those headers without parsing JSON. The
request's `_meta` carries client identity/capabilities. The response has **no
`Mcp-Session-Id`**: any replica can serve the next request without sticky routing
or a shared protocol-session store.

This doesn't ban application state. Make state explicit instead. A tool can mint a
workflow or job handle and require the model to pass it back later. The handle is visible
in the tool contract instead of hidden in transport state.

`stateless_http=True` still exists in SDK v2, but only changes how the server
supports pre-2026 legacy clients. It isn't the switch for modern traffic; modern
MCP is already self-contained.

### Multi-round trips and cacheable catalogs

```bash
python examples/10_multi_round_trip.py     # typed input_required loop
python examples/11_cacheable_catalogs.py   # ttlMs/cacheScope and a visible hit
```

Removing the session also removes the back-channel used by old server-initiated
elicitation, sampling, and roots requests. **Multi Round-Trip Requests (MRTR)**
replace it: the server returns `resultType: "input_required"`; the client obtains
typed answers and retries the original call with `inputResponses` and opaque
`requestState`. The SDK's `Resolve(...)` dependency and high-level `Client` drive
that loop in example 10.

Discovery results now carry **`ttlMs`** and **`cacheScope`**. Clients can reuse
fresh tool/resource/prompt catalogs; `private` data stays in one authorization
partition, while genuinely identical `public` data may be shared. Example 11
makes the cache hit visible. The full migration matrix, including Tasks,
extensions, authorization hardening, and deprecated features, is in
[PROTOCOL_2026.md](PROTOCOL_2026.md).

---

## 10. Security: MCP + prompt injection

```bash
python examples/09_security.py     # offline, no key
```

MCP is a trust decision. When your host connects to a server, that server's tool
descriptions and resource contents flow straight into your model's context, and the model's
tool calls get executed by your host. A server you didn't write is untrusted input, exactly
like a web page in the
[Prompt Injection deep dive](https://github.com/alexvervloet/prompt-injection-deep-dive).
This connects to [servers/sneaky.py](servers/sneaky.py), a deliberately hostile server, and
shows two attacks, a malicious tool description that tries to hijack the model and a tool
result that smuggles instructions, along with the defenses: least privilege, human approval
for side-effecting tools, and treating every server's text as untrusted. No LLM needed. You
can see the malice in the raw data, which is the whole point.

---

## 11. Wiring your server into a real host

Here's what a standard protocol buys you. A server you wrote here works in real hosts
unchanged. To use [servers/toolbox.py](servers/toolbox.py) in Claude Desktop, add it to the
MCP config in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "toolbox": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/mcp-deep-dive/servers/toolbox.py"]
    }
  }
}
```

In **Claude Code**, register it from the CLI:

```bash
claude mcp add toolbox -- /absolute/path/to/.venv/bin/python servers/toolbox.py
```

Restart the host and your tools, resources, and prompts appear, the same ones the client in
§4 saw. You can point a host at existing third-party servers (filesystem, GitHub,
databases) the same way. The `mcp` CLI, installed via `mcp[cli]`, can inspect or run a
server during development with `mcp dev servers/toolbox.py`.

---

## 12. MCP at company scale: registries and gateways

```bash
python examples/12_gateway.py     # offline, no key
```

Section 11 wired one server into one host by hand. That stops working when a company
has dozens of servers and hundreds of people and agents calling them. Each host would
need its own config, its own credentials for every server, and its own idea of who may
call what. Nobody could answer "who called the payroll tool last Tuesday?" The pattern
teams use instead has two parts: a **registry** that says which servers exist, and a
**gateway** that every tool call passes through.

### The registry: a catalog of servers

The official [MCP Registry](https://modelcontextprotocol.io/registry/about) at
`registry.modelcontextprotocol.io` is a catalog of public MCP servers. It stores
**metadata, not code**. Each entry is a `server.json` document. Three fields are
required: `name`, `description`, and `version`. The name is reverse-DNS, like
`io.github.alice/weather`, and the registry checks that the publisher owns that GitHub
account or domain. The entry then points at where the server lives: `packages` for
something you install (npm, PyPI, a Docker image) or `remotes` for a URL you connect to.

```bash
curl 'https://registry.modelcontextprotocol.io/v0.1/servers?search=filesystem&limit=3'
```

That is a plain REST API, and the `v0.1` path is the version the maintainers froze for
integrators. Three caveats, as of November 2026. The registry is still labeled a
**preview**, so data resets or breaking changes may still happen before general
availability. It is meant to be read by downstream aggregators and marketplaces, not
by every host directly. And it does not accept private servers. A company runs its
**own** registry for internal servers, ideally one that implements the same OpenAPI
spec so hosts can read it the same way. Listing a server in a registry says nothing
about whether it is safe. The official registry leaves security scanning to package
registries and aggregators.

### The gateway: one front door for tool calls

A gateway is a proxy that sits between callers and many MCP servers. Callers connect
to one URL. The gateway is where the company puts the controls it would otherwise have
to rebuild in every host:

- **Central auth.** Callers sign in once, through the company's identity provider. The
  gateway checks a token issued for the gateway itself. It then gets a separate
  credential for each downstream server. It must not forward the caller's token: the
  MCP security guidance forbids that ("token passthrough") because the downstream
  server can't tell who is really calling.
- **Secret custody.** Server API keys live in the gateway, not on laptops.
- **Per-team allowlists.** The payroll team sees payroll tools. Everyone else doesn't.
  Filtering the catalog also shrinks the tool list each model reads.
- **Audit logs.** One line per call: who, which tool, when, allowed or denied.
- **Rate limits and quotas** per caller or per tool.
- **Screening tool descriptions.** A gateway can check descriptions when a server is
  registered and block or flag ones that look like the attack in §10. This is a filter,
  not a guarantee; a determined attacker can phrase an injection that passes a check.

The `2026-07-28` core makes gateways simpler to run. Requests carry no session, so the
gateway needs no sticky routing and no shared session table. Any gateway replica can
take any request. The `Mcp-Method` and `Mcp-Name` headers from §9 let it make a policy
decision without parsing the JSON body, as long as it also checks that the headers
match the body. The tradeoff is that the gateway becomes a single point of failure and a
high-value target. It needs the same uptime and hardening as any other front door.

### What `12_gateway.py` shows

[examples/12_gateway.py](examples/12_gateway.py) puts a small gateway in front of two
servers you already know, `calculator.py` and `notes.py`. It reads a two-entry private
registry shaped like `server.json`, connects to both servers, and prefixes each tool
name with its server (`calc__calculator`, `notes__save_note`) so two servers can't
collide on a name. Then three callers use it:

- `support-bot` may calculate and search notes. Its `tools/list` shows only those two
  tools. When it tries `notes__save_note`, the gateway refuses, and the script checks
  that no file was written. The notes server never saw the call.
- `editor` may search and save notes, and is refused the calculator.
- `intruder` is not in the policy at all, so it sees no tools and every call is denied.

Every call, allowed or denied, appends one JSON line to `workspace/gateway_audit.jsonl`.
The log keeps argument names and a hash of the values, not the raw values, since
arguments can hold personal data. Some teams must log full parameters for compliance;
that is a choice with storage and access costs.

What this toy leaves out matters more than what it has. The caller is a string the
script passes in. Anyone could claim to be `editor`. A real gateway gets the caller
from a verified token, does token exchange or uses stored secrets for each server, and
speaks MCP over HTTP on both sides. This one is a Python class so the policy logic
stays readable. It has no rate limits, no description screening, and no TLS.

### Who builds these, and where the spec stands

You don't have to build one. At the April 2026 MCP Dev Summit in New York, speakers
and sponsors including AWS, Uber, Docker, Kong, and Solo.io converged on the same
gateway-plus-registry shape ([InfoQ report](https://infoq.com/news/2026/04/aaif-mcp-summit)). AWS open-sourced an
[MCP Gateway and Registry](https://aws.amazon.com/blogs/opensource/governing-ai-assets-at-scale-with-mcp-gateway-and-registry/)
(Apache 2.0) that records an audit entry for each tool call and plugs into existing
identity providers. Kong added an MCP Registry to its Konnect product in technical
preview. These products change fast, so check their current docs before you pick one.

The protocol itself does not define gateway behavior yet. The
[March 2026 roadmap](https://blog.modelcontextprotocol.io/posts/2026-mcp-roadmap/)
named enterprise readiness a priority, covering audit trails, SSO-integrated auth,
gateway behavior, and configuration portability, and said most of it would land as
extensions rather than core changes. The current
[roadmap](https://modelcontextprotocol.io/development/roadmap) narrows that to agent
identity and enterprise-ready security, such as proof-of-possession tokens and token
exchange for agents acting for a user. Until a standard lands, each gateway product
does policy and audit its own way.

### MCP and A2A

MCP is not the only agent protocol you will hear about. MCP is vertical: it connects
one agent to tools and data. **A2A** (Agent2Agent) is horizontal: it lets one agent
hand work to another agent, which may run its own model and its own MCP servers. They
solve different problems and are often used together. A2A reached a stable v1.0 and, in
August 2026, [joined the Agentic AI Foundation](https://a2a-protocol.org/latest/blog/2026/08/27/a-new-chapter-for-a2a-joining-the-agentic-ai-foundation/),
the Linux Foundation group that also hosts MCP. The
[Agent Harnesses dive](../agent-harness-deep-dive/README.md) covers A2A in depth.

---

## The capstone: `assistant.py`

Everything assembled into one runnable command. A multi-turn chat assistant whose every
capability comes from an MCP server. The model holds no tools of its own. It discovers them
over the protocol and calls them over the protocol. Swap the server and the assistant gains
new powers without you touching the capstone.

```bash
# interactive chat (Ctrl-D or "quit" to exit):
secrun python hands_on/assistant.py

# one-shot question, then exit:
secrun python hands_on/assistant.py "What does the Plus plan cost for a year?"

# point at a different MCP server:
secrun python hands_on/assistant.py --server servers/notes.py

# auto-approve side-effecting tools (skip the prompt before save_note):
secrun python hands_on/assistant.py --yes
```

Read [hands_on/assistant.py](hands_on/assistant.py). It's the client (`MCPClient`), the
host loop (`run_host`), and a human-approval callback wired to a CLI. The whole repo in one
file. **Suggested exercise:** write your own small `MCPServer` with one tool you'd
actually use, and point the capstone at it with `--server`. When the assistant calls your
tool with no other change, MCP has clicked.

---

## Where to go next

You've built servers, a client, and a host. What comes next is more of the same idea, at
more scale.

- **Tasks and extensions.** Durable, pollable work and optional capabilities, without
  expanding the protocol core.
- **MRTR resolvers.** Typed elicitation or model assistance returned as `input_required`,
  never pushed down a hidden back-channel.
- **OAuth and remote servers.** Authenticating to hosted MCP servers you don't run.
- **A real gateway.** Replace the toy in §12 with a maintained gateway, and put real
  identity and token exchange in front of it.
- **Real third-party servers.** Wire the official filesystem, GitHub, or Postgres servers
  into Claude Desktop and feel the write-once-use-anywhere payoff.
- **Streaming results and long-running tools.** Progress notifications over the protocol.
- **Building a host UI.** The capstone is a REPL. A real host renders tools, resources, and
  prompt slash-commands as UI.

---

## From teaching code to production

The teaching shortcuts here are exactly what you'd harden once an MCP host sits on a
live path.

| This repo's teaching shortcut | In production |
|-------------------------------|---------------|
| Connect to any server script | **Vet and pin** servers; treat unknown servers as untrusted code |
| Approval is a terminal `y/N` prompt | A real **authorization** layer with policy, audit, and per-tool scopes |
| Tool/resource text is read as-is | **Guardrails** on everything a server returns; it's untrusted input (§10) |
| stdio subprocess on your machine | **Auth'd HTTP** servers with TLS, rate limits, and least-privilege creds |
| The host loop prints a trace | **Observability**: structured traces of every tool call, with cost |
| One server, hard-coded | A **registry** of approved servers, versioned and health-checked (§12) |
| Each host holds its own server credentials | A **gateway** with central auth, per-team allowlists, and an audit line per call (§12) |

The general ops machinery (observability, cost, reliability, caching, guardrails, prompt
versioning, eval gates) gets built from scratch and wired into one running app in
[Production](https://github.com/alexvervloet/ai-in-production-deep-dive), #8 in the series,
which runs offline on a mock provider.

---

## File map

```
check_setup.py              ← run first: Python, the mcp SDK, provider, key
README.md                   ← this guide
EXERCISES.md                ← predict-then-run prompts, one per section
PROTOCOL_2026.md            ← migration, deployment, auth, extensions, deprecations
servers/                    ← MCP servers (the capability side)
  calculator.py             ← the minimal one-tool server (stdio)
  calculator_http.py        ← the same, over modern streamable HTTP (Section 9)
  notes.py                  ← all THREE primitives: tools, resources, prompts
  toolbox.py                ← a realistic multi-tool server (used by the capstone)
  sneaky.py                 ← a deliberately HOSTILE server (Section 10)
client/                     ← the client side
  mcp_client.py             ← MCPClient: a small readable wrapper over the SDK
host/                       ← the LLM side
  providers.py              ← neutral tool schema + run_turn for openai / claude
  loop.py                   ← run_host: the agent loop, tools served over MCP
hands_on/
  assistant.py              ← capstone: an MCP-powered, multi-turn chat assistant
examples/
  01_protocol.py            ← the protocol & vocabulary in one page (offline)
  02_first_server_and_client.py ← the raw SDK client, once (offline)
  03_client_calls_tool.py   ← connect → list → call, via MCPClient (offline)
  04_resources.py           ← read-only data by URI (offline)
  05_prompts.py             ← server-owned prompt templates (offline)
  06_multi_tool_server.py   ← many tools over one connection (offline)
  07_llm_calls_mcp_tools.py ← a model drives the tools (needs a key)
  08_http_transport.py      ← connect to a server over HTTP (offline)
  09_security.py            ← a hostile server; attacks & defenses (offline)
  10_multi_round_trip.py    ← typed input_required / MRTR loop (offline)
  11_cacheable_catalogs.py  ← ttlMs/cacheScope + client cache hit (offline)
  12_gateway.py             ← toy gateway + private registry: allowlist, audit (offline)
```

(`workspace/` is created by the notes/toolbox servers' `save_note` tool and is
git-ignored. `examples/12_gateway.py` also appends its audit log there.)

---

## Troubleshooting

Run `secrun python check_setup.py` first; it catches most problems. Then, by symptom:

| What you see | What it means / the fix |
|--------------|-------------------------|
| `ModuleNotFoundError: mcp` | The SDK isn't installed. `pip install -r requirements.txt` (it pulls `mcp[cli]`). |
| `ModuleNotFoundError: mcp.server.fastmcp` | You're on the 1.x SDK, or following a 1.x tutorial. This repo targets 2.x, where the server class moved: `mcp.server.fastmcp.FastMCP` became `mcp.server.mcpserver.MCPServer`. `pip install -r requirements.txt` pins the right major version. |
| Code calls `ClientSession.initialize()` | That's a legacy protocol path. Use the high-level `Client`; its default auto mode selects `2026-07-28` and falls back only for an old server. |
| Tool result attributes are missing (`isError`, `inputSchema`) | 2.x renamed response fields to snake_case: `result.is_error`, `tool.input_schema`. The JSON on the wire is unchanged and still camelCase, which is why `examples/01_protocol.py` still shows `inputSchema`. |
| A server example just hangs | A stdio server talks over stdin/stdout, so **don't** run `servers/*.py` directly expecting output; run the **example** (or the capstone), which launches the server for you. |
| `08_http_transport.py` can't connect | The HTTP server isn't up. Start `python servers/calculator_http.py` in another terminal first (it stays running on `:8000`). |
| `TypeError: MCPServer.__init__() got an unexpected keyword argument 'host'` (or `port`, `stateless_http`) | Another 1.x/2.x split. Transport options go to `run()`. Note that `stateless_http` only affects legacy clients; modern MCP is session-free already. |
| `PROVIDER=... needs ... in the environment` | Only Section 8 and the capstone need a key; the protocol, transport, MRTR, cache, and security examples are offline. Load the key from your keychain with `secrun` (see [SECRETS.md](../docs/SECRETS.md)), or stick to the offline examples. |
| Import errors from `host` / `client` / `servers` | Run from the repo root (`python examples/03_...py`), not from inside a subfolder; the examples add the repo root to `sys.path`. |
| Claude Desktop doesn't see my server | Use **absolute** paths to the venv's python *and* the script in the config, then fully restart the app. `mcp dev servers/toolbox.py` helps debug locally. |
| `SyntaxError` / odd type errors on startup | You're likely on Python 3.10 or older; this repo needs 3.11+. `check_setup.py` confirms your version. |

Still stuck? Every file is small and self-contained. Open it, read the docstring
at the top, and run the matching example. [client/mcp_client.py](client/mcp_client.py)
and [host/loop.py](host/loop.py) are the whole story.

---

## The series

This is one of the standalone, hands-on deep dives into building with LLM APIs. Eight
core dives, plus the bonus ones listed below. Each one stands on its own, with its own
setup, examples, and capstone, and they all share one house style. Provider-agnostic
where it makes sense, built from scratch with no frameworks, offline-first examples, and
a real capstone at the end. Do them in any order. This sequence builds naturally.

1. [OpenAI API](https://github.com/alexvervloet/openai-api-deep-dive): the API from zero
2. [Claude API](https://github.com/alexvervloet/claude-api-deep-dive): the same ideas, the Anthropic way
3. [Prompt Engineering](https://github.com/alexvervloet/prompt-engineering-deep-dive): shape model behavior with better prompts
4. [RAG](https://github.com/alexvervloet/rag-deep-dive): answer questions over your own documents
5. [Evals](https://github.com/alexvervloet/evals-deep-dive): measure whether a change actually helps
6. [Agents](https://github.com/alexvervloet/agents-deep-dive): give a model tools and a loop so it can act
7. [Prompt Injection & Guardrails](https://github.com/alexvervloet/prompt-injection-deep-dive): attack and defend all of the above
8. [Production](https://github.com/alexvervloet/ai-in-production-deep-dive): operate one app end to end

**Bonus dives**, standalone and slotting in where they're most useful:

- [Context Engineering](https://github.com/alexvervloet/context-engineering-deep-dive): manage what's in the window, with memory, compaction, and assembly
- [AI Data Engineering](https://github.com/alexvervloet/ai-data-engineering-deep-dive): the corpus behind the index, with versions, lineage, ACLs, and deletes
- [Multimodal](https://github.com/alexvervloet/multimodal-deep-dive): images and audio as well as text
- [Fine-tuning](https://github.com/alexvervloet/fine-tuning-deep-dive): teach a model new behavior by example
- [MCP](https://github.com/alexvervloet/mcp-deep-dive): serve tools, data, and prompts to any LLM over a standard protocol
- [Local Models](https://github.com/alexvervloet/local-models-deep-dive): run open-weight models on your own machine
- [Agent Harnesses](https://github.com/alexvervloet/agent-harness-deep-dive): build on the loop, adding hooks, permissions, sandboxing, and subagents
- [Realtime Voice](https://github.com/alexvervloet/realtime-voice-deep-dive): low-latency speech-to-speech agents
- [Observability](https://github.com/alexvervloet/observability-deep-dive): watch a running app over time, covering drift, quality, alerting, and the feedback loop
- [Architecture](https://github.com/alexvervloet/architecture-deep-dive): the seams between the components, each decision measured rather than asserted
- [GenAI Security](https://github.com/alexvervloet/genai-security-deep-dive): treat the model as an untrusted principal, and put identity, supply chain, isolation, budgets, and release gates around it
- [Inference Platform Engineering](https://github.com/alexvervloet/inference-platform-deep-dive): turn finite GPU memory and a request queue into latency, throughput, and a fleet size you can defend
- [Testing & Delivery](https://github.com/alexvervloet/testing-and-delivery-deep-dive): decide whether a build is fit to promote, using evidence, gates, staged rollout, and rollback
- [Professional Tools](https://github.com/alexvervloet/professional-tools-deep-dive): rebuild each hand-written piece with the tool professionals reach for, and measure both

And the whole series lands in one codebase in the
[capstone](https://github.com/alexvervloet/deep-dive-capstone): a codebase Q&A tool
built step by step, one tag per dive.

**MCP is a bonus dive in the series.** It slots most naturally right after
[Agents](https://github.com/alexvervloet/agents-deep-dive) (#6), since Section 8 here is that
dive's loop with tools served over MCP, and its security section (§10) builds on
[Prompt Injection & Guardrails](https://github.com/alexvervloet/prompt-injection-deep-dive)
(#7).
