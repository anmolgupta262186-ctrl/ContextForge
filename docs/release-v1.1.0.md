# ContextForge v1.1.0

ContextForge adds reproducible local setup, a loopback dashboard and API, and CPU-only Docker Compose. Existing SQLite workspaces and the Qdrant Local index remain compatible. The new health and readiness endpoints report storage and model availability, and the launcher stops the dashboard and API together. These backward-compatible additions warrant a minor release. [Quick start](../README.md#quick-start)

CI installs locked dependencies and exercises offline Python regressions, TypeScript, linting, the production build, and Playwright. Playwright runs the real app with temporary storage and deterministic test embeddings. The container job uses real MiniLM but does not download an Ollama inference model. Native live recall was verified in Part 1. [Validation log](../PROGRESS.md)

## Security and compatibility

The release uses workspace-scoped authentication, exact-origin CSRF checks for cookie writes, and local-only defaults. Use trusted local clients and a trusted Ollama daemon. The demo's authentication is designed for a trusted local machine. [Local security model](local-operations.md#security-and-data-retention)

The Python audit of the Part 1 lock found PYSEC-2026-4403, PYSEC-2026-4404, PYSEC-2026-4405 and PYSEC-2026-4406 in `orjson` 3.13.0. LangSmith 0.16.12 and LangGraph SDK 0.4.16 replace that dependency with `meteorjson` 3.13.0. The v1.1.0 lock removes `orjson` entirely, with no import shim or advisory suppression. The fork's announced maintenance window ends May 31, 2027. Monitor the two upstream dependencies for their longer-term migration. [CERT/CC vulnerability note](https://kb.cert.org/vuls/id/691395) · [Trail of Bits disclosure](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)

Package audits are point-in-time checks. Hosted CodeQL and container runtime results are pending a run on GitHub or a Docker-enabled host. CodeQL runs on public repositories with code scanning enabled. Private repositories require GitHub Code Security and the `ENABLE_PRIVATE_CODEQL` repository variable set to `true`. [GitHub CodeQL availability](https://docs.github.com/en/code-security/code-scanning/introduction-to-code-scanning/about-code-scanning)

The v1.0 benchmark results remain the measured evidence for this project. [Archived evaluation](../benchmarks/results/v1.0.0-e8ac496/README.md)
