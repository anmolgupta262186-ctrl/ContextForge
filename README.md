# ContextForge

ContextForge retrieves prior facts from a local workspace and selects evidence for a bounded Ollama chat request. SQLite stores the authoritative records and revision history. A single FastAPI worker owns Qdrant Local. React accesses the engine through a loopback development proxy.

## Launch from the repository root

With the project environment provisioned and Ollama serving llama3.2:3b, run:

```sh
./scripts/serve.sh
```

In a second terminal:

```sh
source scripts/env.sh
npm --prefix frontend run dev
```

Open the loopback address printed by Vite and sign in with the token from the ignored file `.local/workspace-token`. Treat this token as a secret. API scripts can continue sending `Authorization: Bearer <token>`. For separate trusted workspaces, set `CONTEXTFORGE_TOKEN` to distinct comma-separated tokens before startup. Keep one backend worker per storage directory. Set `CONTEXTFORGE_MODEL` to another locally installed Ollama chat model only after verifying context and structured-output support.

## Sessions and conversation history

- The browser keeps a host-only `HttpOnly`, `SameSite=Strict` cookie for seven days by default. SQLite stores only the session credential's hash and absolute expiry. The session survives browser and backend restarts with the same browser profile, host, and SQLite data. Use **Settings → Sign out** to revoke the current session. Removing a token from the server configuration and restarting revokes that workspace's sessions. The token still determines the workspace ID, so changing it selects a different workspace.
- Both development servers bind to loopback. Use the dashboard and API on one origin through the Vite proxy, and use one hostname consistently. Optionally set `CONTEXTFORGE_ORIGIN` to pin the exact dashboard origin, including a non-default port. For HTTPS, serve the dashboard and proxy `/api` on the same HTTPS origin, set `CONTEXTFORGE_ORIGIN` to that origin, and have the proxy preserve the browser's `Origin` header while sending a loopback `Host` to the backend. This enables a `Secure`, `__Host-` cookie. Cookie-authenticated writes require the matching `Origin` and `X-ContextForge-CSRF: 1`. The demo assumes a trusted local machine and browser profile.
- Chat opens to a welcome screen. **New chat** starts a draft that is saved when you send the first message. The sidebar groups saved chats by their last activity date and lets you reopen, rename, or delete them. Titles come from the first user message unless renamed.
- **View context** under a reply shows selected memories, scores, token usage, and response latency in the tab where it was generated. Refreshing the tab preserves the conversation and clears these details. **Developer Tools** contains the Context Inspector and Benchmarks.
- Deleting a conversation removes its title and messages from the active database and detaches live source-message links on retained memories. Saved memories, their revisions, their searchable copies, and existing backups remain. Other conversations may contain the same facts. Delete independently saved memories through Memory Explorer.

## Provision on Linux x86_64

Run from the repository root using the existing system Python with pip and Node/npm. These commands install into the project:

```sh
source scripts/env.sh
python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --target .local/bootstrap uv==0.13.10
uv python install 3.12.16
uv sync --locked
python -m scripts.model
npm --prefix frontend ci
```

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

For a backfill or to repair the graph after downtime, run `source scripts/env.sh` and `python -m scripts.graph_rebuild <workspace-id>` with the same graph settings and `CONTEXTFORGE_DATA`. Workspace IDs are the SHA-256 digests of the configured workspace tokens. For the default token use `python -c 'from pathlib import Path; from backend.auth import digest; print(digest(Path(".local/workspace-token").read_text().strip()))'`. Run large rebuilds while the API is idle. Neo4j Community is GPLv3 and the Python driver is distributed under the Apache 2.0 and Python 2.0 license terms. [Neo4j release and checksums](https://neo4j.com/deployment-center/) · [Python driver](https://pypi.org/project/neo4j/6.4.0/) · [Development evaluation and reproduction](benchmarks/results/graph-dev.md)

## Checks and evaluation

```sh
source scripts/env.sh
python -m pytest -q
python -m scripts.foundation
npm --prefix frontend run build
python -m benchmarks.run --suite heldout
python -m benchmarks.run --suite stress-10k
```

The foundation probe requires the downloaded MiniLM files and a running Ollama daemon. The held-out suite uses a small original labeled dataset and a substring answer rubric. Inspect individual answers when interpreting correctness and faithfulness. The stress suite indexes 10,000 synthetic records in its own temporary directory. Dashboard runs persist configuration and results in SQLite. Token estimates use UTF-8 byte lengths plus template allowances. Provider usage is reported separately. Deleting a memory removes its indexed vector and revision records. Original messages, previous answers and pre-existing backups can retain the same text.

The expanded evaluation compares all five strategies on 56 independent retrieval scenarios, with a fixed eight-case Ollama subset and a strict short-answer rubric. [Commands, methodology and results](benchmarks/results/expanded-v1.md)

Architecture, evaluation targets and implementation evidence are in ARCHITECTURE.md, SPEC.md and PROGRESS.md. Model artifacts stay outside Git. MiniLM uses Apache-2.0. The local Llama 3.2 model is subject to Meta’s Llama 3.2 Community License. Built with Llama. The scenario dataset is original and dedicated under CC0-1.0. [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [Llama license](https://ollama.com/library/llama3.2:3b/blobs/fcc5a6bec9da) · [Project inspiration](https://github.com/samarth1412/LLM-Context-Optimization-Engine)
