# AI platform: local models sized to the cluster's GPUs

## Shape

```mermaid
flowchart LR
  clients[Apps, agents, Open WebUI,<br/>OpenClaw, scripts] --> gw[LiteLLM gateway<br/>OpenAI-compatible API<br/>keys, budgets, routing, logs]
  gw --> ollama[Ollama<br/>any GPU / CPU, model swapping]
  gw --> vllm[vLLM<br/>NVIDIA, high throughput]
  gw --> llamacpp[llama.cpp server<br/>AMD/Vulkan, unified memory]
  gw --> claude[Claude API<br/>fallback / hard tasks]
  ollama & vllm & llamacpp --> models[(model cache<br/>shared volume / S3)]
```

- **One entry point**: every client talks to the **LiteLLM** gateway (ADR-0007) with its own
  virtual key. The gateway knows which backends are up, routes by model alias
  (`fast`, `code`, `smart`, `vision`, `embed`), enforces per-key budgets and rate limits, and
  logs usage. Clients never hard-code a backend.
- **Fallback**: if no GPU node is awake and the request is interactive, `smart` and `code`
  can fall back to the Claude API (with a budget) or wait while the GPU node wakes
  (~30-60 s). Policy per key.
- **Backends** by hardware: start with **Ollama** (simplest; loads/unloads models on demand,
  works on laptop GPUs and CPU). Add **vLLM** on a big NVIDIA card when many agents need
  throughput. Use **llama.cpp** for AMD / unified-memory machines.
- **UIs**: Open WebUI for chat and RAG over documents; per-user login via SSO.

## Starting point: GTX 1060

The first GPU is a laptop **GTX 1060** (6 GB VRAM, Pascal). Realistic with it:

| Works | Notes |
|-------|-------|
| 3-4B models (fast), 7-8B models at Q4 with short context | general chat, extraction, tool calling at small scale |
| Embeddings, rerankers | RAG over farm documents |
| Whisper (small/medium) | voice notes -> text |
| Small vision models, YOLO-type detectors (inference; small fine-tunes) | wood/animal image experiments |

Not realistic: strong coding models (30B class) or many agents at once - those use the Claude
API through the gateway until a bigger GPU exists. Backend: **Ollama** (vLLM does not support
Pascal). Driver: NVIDIA 580 branch, CUDA 12 images (see [hardware.md](hardware.md#gtx-1060-notes)).

## Model catalogue by available memory

Quantised (Q4-class) sizes; leave ~10-20 % for context/KV cache. Concrete model names change
fast - the catalogue file (phase 6) lists the current picks and is reviewed quarterly.

| Memory (VRAM or unified) | What fits | Typical use |
|--------------------------|-----------|-------------|
| CPU only (laptops) | 1-4B models, embeddings, Whisper small | tests, embeddings, classification, transcription of short clips |
| 8 GB | 7-8B dense | simple chat, extraction, tool calling at small scale |
| 12-16 GB | 12-14B dense, ~20B MoE | good general assistant, RAG, code completion |
| 24 GB | 27-32B dense, ~30B MoE | strong coding/agent model locally, vision-language models |
| 48 GB | 70B dense Q4 | near-frontier open models for reasoning |
| 96-128 GB unified | 100B+ MoE | large models, slower prompt processing; energy-efficient |

Use cases matched to the farm and business:

| Use | Model type | Where |
|-----|-----------|-------|
| Coding agents (bulk work: tests, refactors, docs) | local `code` model; Claude for design/review | GPU node, cheap hours for batch runs |
| Q&A over farm docs, regulations, manuals (RAG) | `embed` + 8-14B chat, pgvector | always available via fallback |
| Wood grading, animal/pasture images | vision-language model or a fine-tuned small CNN/YOLO | GPU node; training in cheap hours |
| Voice notes from the field -> text | Whisper | CPU or GPU, `flexible` |
| Data analysis assistants | `code` model + sandboxed Python | GPU node |

## Scheduling GPUs

- GPU nodes are tainted; only pods that request `nvidia.com/gpu` (or the AMD equivalent) and
  tolerate the taint go there.
- **NVIDIA**: driver + container toolkit via Ansible, NVIDIA device plugin (or GPU Operator
  without driver management). Time-slicing to share one card between small models;
  no MIG on consumer cards.
- Model server pods scale to zero after idle (KEDA HTTP add-on or the gateway's health
  routing); the power manager can then suspend the node.
- Training/fine-tuning/embedding jobs are `flexible` class: queued (Kueue) and released in
  cheap windows.

## Security for AI

- Model files come only from known publishers (Hugging Face orgs we list), verified by hash;
  `safetensors`/GGUF only, never pickle files.
- Model servers have no internet egress at runtime.
- The gateway strips/keeps no secrets in logs; prompt logs retained 30 days (decide in brief).
- Treat every model output as untrusted input (prompt injection) - see [agents.md](agents.md).
