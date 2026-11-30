## ContextForge v1.0.0

The first ContextForge release brings persistent memory to local LLM chat. Save facts across conversations, retrieve them with hybrid and time-aware search, and inspect the evidence and token budget behind each reply. The dashboard includes chat history, Memory Explorer, Context Inspector and benchmark comparisons. Exact-repeat compression, agentic retrieval and Neo4j GraphRAG are opt-in.

On the frozen synthetic `final-v1` fixture, the default configuration used **58.2% fewer Ollama input tokens** than screened full history (3,014 versus 7,215) and scored **8/9 versus 7/9** on strict answer correctness. It achieved **94% macro Recall@10** across 25 labeled cases. The full matrix covered **243 retrieval comparisons and 81 live turns** across nine configurations. The paired results describe pre-seeded recall with local `llama3.2:3b` on one CPU host. The separate 10,000-record retrieval test was measured at an earlier checkpoint.

Start with the repository README for installation, screenshots, reproducible reports and local security boundaries.
