# ContextForge local operations

Start with the [README](../README.md) for the base installation. Run commands from the repository root.

## API

FastAPI serves the interactive schema at `http://127.0.0.1:8000/docs` and the machine-readable schema at `/openapi.json`. API routes use the `/api/v1` prefix. Send the workspace token in an `Authorization: Bearer` header for CLI requests. Browser clients can exchange it for a cookie using the auth routes.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Unauthenticated storage health, schema version and configured model name |
| `POST /auth/login`, `GET /auth/session`, `POST /auth/logout` | Create, check and revoke a browser session |
| `POST /chat` | Send `message`, optional `conversation_id` and optional memory `budget` (0–4096, default 2048). Returns the answer, IDs, evidence trace and metrics. |
| `POST /context/retrieve` | Send `query` and optional `budget` to inspect candidates and prompt selection without generating an answer |
| `GET, POST /conversations`, `GET, PATCH, DELETE /conversations/{id}` | List, start, read, rename or delete conversations |
| `GET, POST /memories`, `GET, PATCH, DELETE /memories/{id}` | List, create, read with revisions, edit or delete memories |
| `GET, PUT /settings` | Read or set the workspace's installed Ollama model |
| `POST /benchmarks/run`, `GET /benchmarks/results` | Start a `heldout` or `stress-10k` job and read scoped status and results |

```bash
curl -fsS http://127.0.0.1:8000/api/v1/context/retrieve \
  -H "Authorization: Bearer $(cat .local/workspace-token)" \
  -H 'Content-Type: application/json' \
  -d '{"query":"What color is my field notebook cover?","budget":512}'
```

## Optional features

Temporal retrieval is on by default. The default keeps compression, agentic retrieval, corrective generation and GraphRAG off. Export the relevant setting before starting the API.

| Setting | Behavior and trade-off |
| --- | --- |
| `CONTEXTFORGE_COMPRESSION=1` | Removes exact repeated passages during packing if the verified saving meets the threshold. The stored text and indexes are preserved. |
| `CONTEXTFORGE_AGENTIC=1` | Classifies recall, can retry a targeted evidence search and checks answer coverage heuristically. It may abstain or add latency. |
| `CONTEXTFORGE_AGENT_CORRECT=1` | Allows one corrective generation when agentic mode is enabled and limits permit it. |
| `CONTEXTFORGE_GRAPHRAG=1` | Adds one- and two-hop typed relationship evidence from Neo4j with SQLite source checks. |

Agentic defaults are two searches, three provider attempts, 16,384 estimated reserved tokens and a 90-second cooperative deadline. Set `CONTEXTFORGE_AGENT_SEARCHES`, `CONTEXTFORGE_AGENT_CALLS`, `CONTEXTFORGE_AGENT_TOKENS` and `CONTEXTFORGE_AGENT_SECONDS` to adjust them. Use an installed model with structured-output support and a compatible context window when overriding `CONTEXTFORGE_MODEL`. [Configuration and bounds](../ARCHITECTURE.md)

## Optional GraphRAG on Linux

Use a project-local Neo4j Community 5.26.34 tarball and the locked official Python driver. Neo4j 5.26 supports Java 17 and 21. The commands below use the existing OpenJDK 21 on Ubuntu. They assume the base Python environment above and a fresh Neo4j installation directory.

```sh
source scripts/env.sh
uv sync --locked --extra graph
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
cf_neo=.local/neo4j-dist
cf_archive=neo4j-community-5.26.34-unix.tar.gz
mkdir -p "$cf_neo" .local/neo4j-conf
curl --fail --location "https://dist.neo4j.org/$cf_archive" --output "$cf_neo/$cf_archive"
printf '%s  %s\n' a7dff070b505b1df7508df50b13bf15fe523cf7e0d2e344618e88be61b01a9eb \
  "$cf_neo/$cf_archive" | sha256sum --check -
tar -xzf "$cf_neo/$cf_archive" -C "$cf_neo"
export NEO4J_CONF="$PWD/.local/neo4j-conf"
cat > "$NEO4J_CONF/neo4j.conf" <<'EOF'
server.default_listen_address=127.0.0.1
server.bolt.listen_address=127.0.0.1:17687
server.http.enabled=false
server.https.enabled=false
server.memory.heap.initial_size=256m
server.memory.heap.max_size=512m
server.memory.pagecache.size=128m
dbms.usage_report.enabled=false
EOF
cf_neo="$cf_neo/neo4j-community-5.26.34"
(umask 077; python -c 'import secrets; print(secrets.token_urlsafe(36))' > .local/neo4j-password)
"$cf_neo/bin/neo4j-admin" dbms set-initial-password "$(cat .local/neo4j-password)"
"$cf_neo/bin/neo4j" console
```

After the first setup, start Neo4j with the same `JAVA_HOME` and `NEO4J_CONF` and run only its `console` command. In the API terminal, enable GraphRAG with the local password and then start ContextForge.

```sh
export CONTEXTFORGE_GRAPHRAG=1
export CONTEXTFORGE_NEO4J_PASSWORD="$(cat .local/neo4j-password)"
./scripts/serve.sh
```

Create memories such as “Team Solstice builds Project Firecrest.” and “Team Solstice is based in City Delft.” Ask “Where is the team that builds Project Firecrest based?” or run that question in **Developer Tools → Context Inspector**. Expand a candidate to follow its source path. Use explicit types such as `Team`, `Project`, `Person` or `City`, and distinguish same-type names with qualifiers.

For a backfill or to repair the graph after downtime, run `source scripts/env.sh` and `python -m scripts.graph_rebuild <workspace-id>` with the same graph settings and `CONTEXTFORGE_DATA`. Workspace IDs are the SHA-256 digests of the configured workspace tokens. For the default token use `python -c 'from pathlib import Path; from backend.auth import digest; print(digest(Path(".local/workspace-token").read_text().strip()))'`. Run large rebuilds while the API is idle. Neo4j Community is GPLv3 and the Python driver is distributed under the Apache 2.0 and Python 2.0 license terms. [Neo4j release and checksums](https://neo4j.com/deployment-center/) · [Python driver](https://pypi.org/project/neo4j/6.4.0/) · [Development evaluation and reproduction](../benchmarks/results/graph-dev.md)

## Sessions and conversation history

- The browser keeps a host-only `HttpOnly`, `SameSite=Strict` cookie for seven days by default. SQLite stores only the session credential's hash and absolute expiry. The session survives browser and backend restarts with the same browser profile, host, and SQLite data. Use **Settings → Sign out** to revoke the current session. Removing a token from the server configuration and restarting revokes that workspace's sessions. The token still determines the workspace ID, so changing it selects a different workspace.
- Both development servers bind to loopback. Use the dashboard and API on one origin through the Vite proxy, and use one hostname consistently. Optionally set `CONTEXTFORGE_ORIGIN` to pin the exact dashboard origin, including a non-default port. For HTTPS, serve the dashboard and proxy `/api` on the same HTTPS origin, set `CONTEXTFORGE_ORIGIN` to that origin, and have the proxy preserve the browser's `Origin` header while sending a loopback `Host` to the backend. This enables a `Secure`, `__Host-` cookie. Cookie-authenticated writes require the matching `Origin` and `X-ContextForge-CSRF: 1`. The demo assumes a trusted local machine and browser profile.
- Chat opens to a welcome screen. **New chat** starts a draft that is saved when you send the first message. The sidebar groups saved chats by their last activity date and lets you reopen, rename, or delete them. Titles come from the first user message unless renamed.
- **View context** under a reply shows selected memories, scores, token usage, and response latency in the tab where it was generated. Refreshing the tab preserves the conversation and clears these details. **Developer Tools** contains the Context Inspector and Benchmarks.
- Deleting a conversation removes its title and messages from the active database and detaches live source-message links on retained memories. Saved memories, their revisions, their searchable copies, and existing backups remain. Other conversations may contain the same facts. Delete independently saved memories through Memory Explorer.

## Security and data retention

ContextForge is a trusted-local demo. Keep FastAPI, Vite, Ollama and Neo4j bound to loopback. Use high-entropy workspace tokens and a trusted browser profile. Cookie ports share the same browser host, so treat other services on that host as part of the local trust boundary. Pin `CONTEXTFORGE_ORIGIN` when using a proxy. The bearer token grants full workspace access, and rotating it selects a different workspace ID. Login has no per-client rate limit.

- Session expiry is absolute. Login rotates the presented session and logout revokes it in SQLite. A request that was already authorized can finish after expiry or revocation. Startup removes expired sessions and sessions for unconfigured tokens. API responses request no-store caching.
- The server derives workspace scope from the authenticated credential. SQL values and Cypher inputs use parameter binding. Qdrant and Neo4j hits must match the scoped SQLite record, including its version and applicable validity. Keep the Qdrant Local store private and only restore it from trusted storage because the client deserializes persisted points.
- Memory deletion removes the authoritative record and its revisions. The response reports pending Qdrant or Neo4j cleanup when a projection is unavailable. Committed outbox jobs survive restart. Startup and workspace writes replay bounded batches, and chat can retry pending jobs. Re-enable GraphRAG with the original Neo4j store or rebuild that workspace to finish graph cleanup. Deleted evidence is excluded from retrieval while projection cleanup is pending. Source messages, generated replies, other open tabs, database journals, archived reports and backups can retain copies. This is application-level deletion and provides no physical-erasure guarantee.
- Ollama chat and model lookup default to loopback and use a server-managed HTTP origin in Compose. Both bypass environment proxies and reject redirects. Chat strips any inherited Ollama API key before sending a request. API chat and benchmark execution disable LangSmith tracing. The Ollama daemon and its model configuration remain trusted. A loopback request alone cannot establish that the daemon operates in local-only mode. Verify cloud disablement before sending private data.
- Assistant Markdown escapes raw HTML, omits remote images and allows only HTTP, HTTPS and mail links. Clicking a link still opens untrusted content. Other workspace content is rendered as text.
- Recognized model-directed text is screened before memory extraction, evidence packing, history replay and graph path use. Screening relies on surface patterns. An independent synthetic catalogue record with an indirect response cue passed the release admission check. The archived evaluation also packed an indirect cue in an offline case, which produced no evaluated answer. Paraphrased and multilingual directives can pass, and benign quoted text can be dropped. Blocked text can remain visible to its workspace in inspection and can still use retrieval slots. The current user request reaches the model. Agentic verification is heuristic and may miss unsupported answers. Use synthetic or trusted inputs for the demo and review generated answers before reuse.
- Agentic calls, search rounds and reserved tokens are bounded. The deadline is checked between synchronous storage and retrieval operations and cancels the client wait for inference. It cannot guarantee that Ollama stops processing immediately. One worker owns Qdrant Local and serializes retrieval with memory mutations. Concurrent calls can receive a retryable response when that lock is busy. Workspace storage and aggregate local compute have no per-user quotas.

Public or untrusted multi-user release would require a stronger authentication and isolation model. The Python and npm advisory scans cover locked packages. Keep the separately installed Ollama daemon, Neo4j and Java on supported patches. [Neo4j security advisories](https://neo4j.com/security/advisories/) · [Ollama security advisories](https://github.com/ollama/ollama/security/advisories)

### Verify Ollama cloud disablement

For interactive startup, pass `OLLAMA_NO_CLOUD=1` to `ollama serve`. For a JSON-based setup, merge `"disable_ollama_cloud": true` into the daemon user's `~/.ollama/server.json` and restart Ollama. For a systemd service, add the environment variable to an approved service override with `sudo systemctl edit ollama.service`:

```ini
[Service]
Environment="OLLAMA_NO_CLOUD=1"
```

Reload systemd and restart Ollama after approving the service change. Setting the variable in the ContextForge terminal does not change an existing daemon. Verify the startup log contains `Ollama cloud disabled: true` and, on versions exposing the status endpoint, verify `cloud.disabled` is `true` using `curl -fsS http://127.0.0.1:11434/api/status`. Both configuration methods were verified on disposable Ollama 0.40.6 instances. The system daemon used for the synthetic validation reported `false`. [Official Ollama cloud-disable and Linux service instructions](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)
