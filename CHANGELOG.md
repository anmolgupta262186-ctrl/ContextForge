# Changelog

## v1.1.0 · Prepared for release

- Added locked native setup, a single-process dashboard and API launcher, and CPU-only Docker Compose with persistent memory and Ollama model storage.
- Added API readiness, stricter input validation, structured operational logs, and clearer storage and domain errors.
- Added Python and frontend linting, browser regressions, hosted CI, Dependabot, Gitleaks, dependency audits, and CodeQL configuration.
- Removed the vulnerable transitive `orjson` package by upgrading LangSmith and LangGraph SDK to versions that depend on `meteorjson`.
- Preserved the v1.0 architecture, dashboard, storage format, and archived evaluation evidence.

[Release notes](docs/release-v1.1.0.md)

## v1.0.0

Initial portfolio release for scoped persistent memory, hybrid retrieval, temporal reasoning, and token-bounded prompts.

[Release notes](docs/release-v1.0.0.md) · [Archived evaluation](benchmarks/results/v1.0.0-e8ac496/README.md)
