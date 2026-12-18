# 0007. One LLM gateway (LiteLLM) in front of all model backends

Status: Proposed
Date: 2026-12-18

## Context
Several clients (apps, agents, chat UI, OpenClaw) will use several backends (Ollama, vLLM,
llama.cpp, Claude API) whose availability changes as GPU nodes sleep and hardware is added.

## Decision
Run **LiteLLM proxy** as the single OpenAI-compatible endpoint. Clients use model *aliases*
(`fast`, `code`, `smart`, `vision`, `embed`) and their own virtual key with a budget. The
gateway does routing, fallback (e.g. to Claude when no GPU is awake), rate limits and usage
metrics. Image pinned by digest; upgrades reviewed.

## Alternatives considered
- Clients talk to backends directly - every client must know about every backend and budgets.
- Ollama only - no budgets/keys per client, no cloud fallback.
- Other gateways (e.g. Envoy AI Gateway, OpenRouter for cloud) - less mature for self-hosted
  mixed local/cloud use, or cloud-only.

## Consequences
One more critical service (runs as `critical` class, needs PostgreSQL for keys/spend).
Swapping backends or adding GPUs needs no client changes.
