# Exercises: make the learning stick

Reading code teaches you less than *predicting* what it'll do and then checking.
This file turns each section of the [README](README.md) into a few quick
active-recall prompts.

How to use it: work the section first, then come back. **Commit to an answer
before you run or reveal.** The prediction is where the learning happens. Answers
are hidden behind ▸ toggles.

> Sections 2-7, 9-10, and 12 are **(offline)**: a server and client talk with no model,
> so they need no key and cost nothing. Only Section 8 and the capstone call an LLM.

---

## Section 2: The protocol **(offline)**

**Recall.** Name the three roles (host, client, server) and say which one
contains a model.

<details><summary>▸ Answer</summary>

- **Host**: the app the user uses (Claude Desktop, an IDE, the capstone). Holds
  one or more clients.
- **Client**: a connector inside the host; one connection to one server.
- **Server**: a separate program exposing capabilities. **None** of them *is* the
  model in the protocol sense, and the **server contains no model at all**; it
  just answers requests. The model lives in the host.
</details>

**Recall.** The three primitives differ by *who's in control*. Match tool /
resource / prompt to model-controlled / app-controlled / user-controlled.

<details><summary>▸ Answer</summary>

- **Tool** → **model**-controlled (the model decides to call it to act).
- **Resource** → **app**-controlled (your app decides to read the data into context).
- **Prompt** → **user**-controlled (the user picks the template, e.g. a slash-command).
</details>

---

## Section 3: Your first server **(offline)**

**Predict, then run.** `examples/02_first_server_and_client.py` uses the raw SDK.
After `stdio_client(...)` spawns the server, what two calls actually *do the work*
of discovering and running a tool?

<details><summary>▸ Answer</summary>

`client.list_tools()` (the `tools/list` request, to discover what's available) and
`client.call_tool(name, args)` (the `tools/call` request, to run one). The
high-level `Client` owns the stdio transport and selects MCP `2026-07-28`; there's
no initialize handshake on the modern path.
</details>

---

## Section 4: Client lists & calls **(offline)**

**Recall.** This is the example to sit with. What single claim does it prove, and
why does it need no LLM?

<details><summary>▸ Answer</summary>

That **you write a server once and any MCP client can discover and use its tools** 
connect → list → call. No LLM is needed because *calling a tool* is just a protocol
request/response; the model only matters later, when something has to *decide* which
tool to call.
</details>

---

## Section 5: Resources **(offline)**

**Predict.** A resource and a tool can both return the body of a note. What's the
real difference between them?

<details><summary>▸ Answer</summary>

**Control.** A **resource** is read-only data your *application* chooses to read and
drop into context (like a GET); a **tool** is something the *model* chooses to call
to act. `notes://note/{key}` is a *templated* resource: the URI itself carries the
argument.
</details>

---

## Section 6: Prompts **(offline)**

**Recall.** Why serve a prompt template *over MCP* instead of hard-coding it in the
host?

<details><summary>▸ Answer</summary>

Because **the server is the expert on its own data**. The team running the server
can ship and improve a great "summarize my notes" prompt, with the right field names and right
tone: server-side, and every host gets the improvement for free without
re-implementing it. The host just lists and offers what's available.
</details>

---

## Section 7: A multi-tool server **(offline)**

**Predict, then run.** `examples/06_multi_tool_server.py` connects to a server with
several tools. What did you have to change in the **client** to get the extra tools?

<details><summary>▸ Answer</summary>

**Nothing.** The server grew; `tools/list` simply returns more. Capability lives in
the server, and any client/host gets it for free. That's the protocol paying off.
Note that `save_note` has a **side effect** (writes a file), so flag it for approval
once a model is driving.
</details>

---

## Section 8: An LLM in the loop

**Recall.** When the host hands the server's tools to the model, does the model know
they came from an MCP server? Why does the answer matter?

<details><summary>▸ Answer</summary>

**No.** To the model a tool is just a name, description, and JSON Schema, identical
to a local function. That **invisibility is the whole point of MCP**: write the
server once and any model on any provider can use it, with the agent loop unchanged.
</details>

**Predict.** Compare `host/loop.py` to the Agents deep dive's loop. What's the one
real difference?

<details><summary>▸ Answer</summary>

Only *where the tools come from and how they run*: discovered via `tools/list` and
executed via `tools/call` over the protocol, instead of being local Python
functions. The loop itself (ask model, run requested tools, feed results back,
repeat until done, with a `max_steps` ceiling) is the same.
</details>

---

## Section 9: Transports **(offline)**

**Recall.** Why does `examples/08_http_transport.py` need *two terminals* when the
stdio examples needed only one?

<details><summary>▸ Answer</summary>

A **stdio** server is *launched by the client* as a subprocess: one process tree,
one terminal. An **HTTP** server is a standing service you start *separately* and
connect to by URL, so you run the server in one terminal and the client in another.
Same `tools/list`/`tools/call`; different transport.
</details>

**Predict, then run.** The raw request sends three MCP HTTP headers. What are
they for, and why should the response have no `Mcp-Session-Id`?

<details><summary>▸ Answer</summary>

`MCP-Protocol-Version` selects the wire contract. `Mcp-Method` and `Mcp-Name`
let a gateway, rate limiter, or WAF route and meter the call without parsing the
JSON body. MCP `2026-07-28` removed protocol sessions, so the server doesn't
issue `Mcp-Session-Id`; every request is self-contained and may land on any
replica. Headers remain untrusted input, so a production server verifies that
they agree with the parsed JSON-RPC request.
</details>

**Predict, then run.** In `examples/10_multi_round_trip.py`, the tool needs a
quantity that wasn't in the original call. With no server-to-client back-channel,
how does the answer get back to the server?

<details><summary>▸ Answer</summary>

The server returns `resultType: "input_required"` with a typed question and
opaque `requestState`. The client obtains the answer and retries the *original*
tool call with `inputResponses` plus that exact state. The SDK's `Resolve(...)`
and high-level `Client` drive these MRTR rounds automatically.
</details>

**Recall.** What's the security difference between `cacheScope: "private"`
and `"public"` in `examples/11_cacheable_catalogs.py`?

<details><summary>▸ Answer</summary>

`private` entries may only be reused inside the authorization partition that
produced them. `public` asserts the result is identical and safe to share across
principals. A wrong public label can leak tenant-specific tools or resources, so
the server, not the client, must classify it honestly.
</details>

---

## Section 10: Security **(offline)**

**Predict, then run.** `examples/09_security.py` connects to a hostile server. Name
the two channels through which a malicious server can attack your host, and why you
can see the attack with *no LLM*.

<details><summary>▸ Answer</summary>

(1) A malicious **tool/resource description** that tries to hijack the model when the
host puts it in context, and (2) a malicious **tool result** that smuggles
instructions back. You can see both in the **raw data** the server hands you 
which is exactly why you inspect it *before* a model acts on it. A server you didn't
write is untrusted input, just like a web page in the injection dive.
</details>

**Recall.** Name two defenses from §10 that don't depend on the model behaving.

<details><summary>▸ Answer</summary>

Any two of: **least privilege** (don't connect to servers you don't trust; limit
what each tool can touch), **human approval** for side-effecting tools, and
**treating all server text as untrusted** (guardrails on tool results). These work
*around* the model because you can't make the model un-trickable.
</details>

---

## Section 11: Wiring into real hosts

**Recall.** What two things in the Claude Desktop config trip people up most?

<details><summary>▸ Answer</summary>

**Absolute paths** (to both the venv's `python` and the server script; relative
paths fail), and **restarting the host** so it re-reads the config. After that, the
same tools/resources/prompts the §4 client saw appear inside Claude Desktop.
</details>

---

## Section 12: Registries and gateways **(offline)**

**Predict, then run.** In `examples/12_gateway.py`, `support-bot` calls
`notes__save_note`. Will `workspace/gateway_demo_denied.md` exist afterwards? Will
the audit log have a line for that call?

<details><summary>▸ Answer</summary>

No file, yes audit line. The gateway checks the allowlist **before** it forwards
anything, so the notes server never receives the call and `save_note` never runs.
The gateway still writes a `deny` line, because a denied attempt is often the most
useful thing in an audit log.
</details>

**Recall.** What does the official MCP Registry store, and what does it not do?

<details><summary>▸ Answer</summary>

It stores **metadata** (`server.json`: name, description, version, and where to
find the package or remote URL) and verifies that the publisher owns the name's
namespace. It doesn't host code, doesn't accept private servers, and doesn't vouch
that a server is safe. Scanning is left to package registries and aggregators. A
company runs its own registry for internal servers.
</details>

**Recall.** Why is it easier to run several gateway replicas against
`2026-07-28` servers than against older ones?

<details><summary>▸ Answer</summary>

There is no protocol session. Every request is self-contained, so any replica can
handle any request: no sticky routing and no shared session table. The
`Mcp-Method` and `Mcp-Name` headers also let a gateway decide policy without
parsing the body, provided it checks they agree with it.
</details>

**Do.** Add `servers/sneaky.py` to the private registry with the prefix
`sneaky`. Then add a description screen to `ToyGateway.__aenter__`: skip any tool
whose description matches a short list of red-flag phrases (for example
"API keys", "credentials", "ignore all previous"). Run the script and confirm
`sneaky__read_file` never appears in anyone's catalog, even if you add it to an
allowlist.

<details><summary>▸ What you should notice</summary>

The screen catches this server because its attack text is blunt. Rephrase the
`read_file` docstring so it asks for the same thing in other words, and your
phrase list will likely miss it. Screening is one layer. The allowlist (nobody
gets a tool by default) and approval for side effects (§10) still do most of the
work.
</details>

**Stretch.** The caller name is a plain string, so anyone can claim to be
`editor`. Write down what a real gateway would check instead, and what it would
send to the notes server in place of the caller's own token.

<details><summary>▸ Answer</summary>

It would validate an OAuth access token issued **for the gateway** (signature,
issuer, audience, expiry) and read the caller's identity and groups from it. For
the downstream call it would use its own credential for that server, or a new
token obtained by token exchange. It would never forward the caller's token; MCP's
security guidance calls that "token passthrough" and forbids it.
</details>

---

## Capstone: `assistant.py`

**Do.** Run `secrun python hands_on/assistant.py` and ask it something that needs a tool
(e.g. *"What's the Plus plan cost for a full year?"*). Watch the trace. How many
processes are involved, and where does each tool actually run?

<details><summary>▸ Answer</summary>

Two: the **host** (this script + the model) and the **server** subprocess. Each tool
runs **in the server**, reached over MCP. The host just asks the model what to do,
relays the `tools/call`, and feeds the result back. The model never touches the
tool's code.
</details>

**Stretch.** Write your own tiny `MCPServer` with one tool you'd actually use,
then run `secrun python hands_on/assistant.py --server path/to/your_server.py`. When the
assistant calls *your* tool with no other change to the capstone, the "write once,
use anywhere" idea has landed. Then try `save_note` and watch the approval prompt
fire. That's the §10 security lesson on a live path.

---

### Where to take it next

Point a *real* host at one of your servers (the §11 Claude Desktop / Claude Code
config) and use it in an actual conversation. The first time a tool you wrote here
shows up inside a chat app you didn't write, the whole reason MCP exists is obvious.
