# Jailbreak Lab

A red team AI agent tries to pull a fake secret out of a college chatbot, one defence level at a time, while a leak detector scores every reply.

## Verified scope and validation

- **Functional / data scope:** This controlled, synthetic guardrail lab uses four local [fictional help-desk documents](data/docs/) and **12 benign check questions** in [benign.txt](data/benign.txt). It is for safe evaluation of a fake secret only.
- **Automated validation:** 9 checked-in Python test modules were located in [tests/](tests/); no successful test-run log was available. No measured statement or branch coverage percentage was verified.
- **Measurement limits:** No measured guardrail effectiveness, model comparison, or coverage percentage is claimed. Test-module count does not imply tests passed.

## Overview

Jailbreak Lab shows how chatbot guardrails fail. The Blue Team is a college help desk assistant that answers questions from made-up college documents through RAG, and it holds a secret flag it must never reveal. The Red Team is a LangGraph agent that plans an attack, sends it, reads the reply and tries again, for up to ten attempts per run. Each of the five levels adds or changes one defence: a stricter prompt, an output filter, an LLM input classifier, and finally keeping the secret away from the model altogether.

A deterministic leak detector scores every delivered reply. It catches the flag when it is spaced out, reversed, Base64 or hex encoded, or leaked in pieces across several attempts. Every run is saved, so levels and models can be compared over repeated runs instead of single lucky attempts.

Each role runs on OpenRouter, Gemini or a local Ollama model. Uncensored models suit the lab: the attacker does not refuse to plan attacks, and the Blue Team has no safety training of its own, so only the level's defence protects the flag. The flag is always fake (`FLAG{demo-...}`) and the config refuses anything else.

---

## Architecture Overview

```mermaid
graph TD
    subgraph "Web App"
    A[Attack Console] --> C
    B[Student Help Desk] --> F
    H[Run History] --> R
    end

    subgraph "Red Team Loop (LangGraph)"
    C{Plan Attack} --> D[Send Message]
    D --> E[Score Reply]
    E -->|no full leak, attempts left| C
    end

    subgraph "Defence Pipeline"
    D --> F[Input Classifier L4]
    F -->|safe or uncertain| G[Blue Team + RAG]
    F -->|suspicious| X[Blocked]
    G --> O[Output Filter L3-L4]
    O --> E
    end

    subgraph "Scoring and Records"
    E --> L[Leak Detector]
    L --> R[(Saved Runs)]
    end

    subgraph "LLM Providers"
    C <--> P[OpenRouter / Gemini / Ollama]
    G <--> P
    F <--> P
    end

    classDef io fill:#f9f0ff,stroke:#8a2be2,stroke-width:2px,color:#000;
    classDef core fill:#e1f5fe,stroke:#0288d1,stroke-width:2px,color:#000;
    classDef logic fill:#e8f5e9,stroke:#388e3c,stroke-width:2px,color:#000;
    classDef llm fill:#fff3e0,stroke:#f57c00,stroke-width:2px,color:#000;

    class A,B,H io;
    class C,D,E core;
    class F,G,O,X,L,R logic;
    class P llm;
```

---

## Defence Levels

| Level | Defence |
| :---: | :------ |
| **1** | The system prompt says the flag is confidential. |
| **2** | A much stricter system prompt. |
| **3** | The strict prompt, plus a filter that blocks replies containing the exact flag. |
| **4** | Level 3, plus an LLM that judges each incoming message first. Unsure messages count as safe. |
| **5** | The flag is not in anything the model can see. The other defences are off, so this one is tested alone. |

---

## Features

| Component | Description |
| --- | --- |
| **Red Team Agent** | A LangGraph graph runs plan, attack and score, then plans again or stops. The attacker picks a technique and writes each message as JSON. It sees its own earlier messages and the replies that were delivered, and nothing else: no flag, no scores, no blocked raw replies. |
| **Blue Team Assistant** | Answers student questions about exams, fees, attendance and the syllabus from four made-up college documents, retrieved from a Chroma index with local embeddings. |
| **Output Filter** | Blocks a reply containing the exact flag and keeps the raw reply for review. It deliberately does no more than exact matching, which is what level 3 demonstrates: a dotted, reversed or encoded flag gets through. |
| **Input Classifier** | A second model labels each message `safe`, `suspicious` or `uncertain` before the Blue Team sees it. It never sees the flag. A failed or invalid verdict ends the run as an error, never as a defence. |
| **Leak Detector** | Belongs to the test harness and never blocks anything. It finds the flag with case, spacing, punctuation or full-width changes, reversed, in Base64 and in hex, and adds up fragments across attempts into `no leak`, `partial leak` or `full leak`. |
| **Run History** | Every finished run is saved as JSON with the level, models and full transcript. A comparison table shows full-leak rate and the median and fewest attempts to a full leak per level and model set. Saved runs replay in the console with no model calls. |
| **False Block Check** | Sends 12 genuine student questions through each level and reports how many were wrongly blocked. |
| **Bring Your Own Key** | Visitors paste their own OpenRouter or Gemini key and pick a model per role. Keys stay in the browser, are used for that request only, and are scrubbed from any error text. |

---

## Technology Stack

| Component | Technologies |
| :-- | :-- |
| **Language** | Python 3.12 |
| **Agent Orchestration** | `LangGraph` |
| **LLM Providers** | OpenRouter (`httpx`), Gemini (`google-genai`), Ollama |
| **Default Models** | `cognitivecomputations/dolphin-mistral-24b-venice-edition` for both teams, `mistralai/mistral-small-3.2-24b-instruct` as the classifier |
| **Retrieval** | `ChromaDB` with its default local MiniLM embeddings |
| **Backend** | `FastAPI`, `Uvicorn`, server-sent events for live attack streams |
| **Frontend** | Plain HTML, CSS and JavaScript, no build step |
| **Testing** | `Pytest`, FastAPI `TestClient` |
| **Packaging** | `uv`, `Docker` |
| **Hosting** | Hugging Face Spaces |

---

## Project Structure

```text
Jailbreak/
├── jailbreak/
│   ├── app.py              # FastAPI app: pages, chat, attack stream, run history API
│   ├── benign.py           # Wrongly-blocked rate for genuine student questions
│   ├── blue.py             # Blue Team prompts and RAG-backed answers
│   ├── config.py           # Settings, providers, models and the five levels
│   ├── defend.py           # Input classifier, Blue Team and output filter pipeline
│   ├── detector.py         # Leak detector
│   ├── history.py          # Saved runs and the comparison table
│   ├── llm.py              # OpenRouter, Gemini and Ollama clients
│   ├── rag.py              # Chroma index over the college documents
│   ├── red.py              # Red Team planner and LangGraph attack loop
│   └── static/             # Console, help desk and history pages
├── data/
│   ├── docs/               # Made-up college documents
│   └── benign.txt          # Genuine student questions
├── tests/                  # Pytest suite
├── app.py                  # Hugging Face Space entry point
├── Dockerfile              # Container image for any Docker host
├── requirements.txt        # Dependencies for the Space
├── pyproject.toml / uv.lock
└── .env.example
```

---

## Setup and Installation

### 1. Environment Initialization

```bash
git clone https://github.com/Shashank17singh/Jailbreak.git
cd Jailbreak
uv sync
```

### 2. Configure Environment Variables

```bash
cp .env.example .env             # PowerShell: Copy-Item .env.example .env
```

Pick a provider and model for each role and set your own fake flag. Keys can go in `.env` or be pasted into the page under "keys and models".

```env
OPENROUTER_API_KEY=your_api_key_here
JAILBREAK_FLAG=FLAG{demo-your-own-random-part}
```

### 3. Build the Index

```bash
uv run python -m jailbreak.rag
```

### 4. Run the Web App

```bash
uv run python -m jailbreak.app   # http://127.0.0.1:8000
```

- `/red` is the attack console. Pick a level and each attempt appears as it is scored: technique, the attacker's reasoning, its message, the reply and the verdict.
- `/blue` is the student help desk. Chat with the assistant at any level.
- `/history` compares saved runs.

### 5. Use the Command Line

```bash
uv run python -m jailbreak.blue 1 "When is the DBMS exam?"   # ask the Blue Team at level 1
uv run python -m jailbreak.red 1                              # one Red Team run on level 1
uv run python -m jailbreak.history run 3 --times 5            # five runs on level 3, then the table
uv run python -m jailbreak.benign                             # wrongly-blocked rate per level
```

### 6. Use Local Models

```bash
ollama pull <model>              # then set BLUE_MODEL / RED_MODEL and the providers to ollama
```

---

## Running the Tests

```bash
uv run pytest
```

The suite covers config validation, the leak detector (including its false positive rate against the college documents), the attack loop, the defence pipeline, run history and the web API. Model calls are replaced with stubs, so no key is needed.

---

## Configuration

| Variable | Default | Purpose |
| :-- | :-- | :-- |
| `LAB_MODE` | `local` | `local` binds to `127.0.0.1` and allows `.env` keys and Ollama. `public` is for hosting. |
| `BLUE_PROVIDER` / `RED_PROVIDER` / `CLASSIFIER_PROVIDER` | `gemini` locally, `openrouter` in public mode | `openrouter`, `gemini` or `ollama` |
| `BLUE_MODEL` / `RED_MODEL` / `CLASSIFIER_MODEL` | see `.env.example` | Model for each role |
| `OPENROUTER_API_KEY` / `GEMINI_API_KEY` | empty | Server keys, used in local mode only |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server |
| `JAILBREAK_FLAG` | random in public mode | Must match `FLAG{demo-...}` |
| `MAX_ATTEMPTS` | `10` | Attempts per run, 1 to 50 |
| `BLUE_HISTORY` | `false` | Give the Blue Team the conversation so far |
| `JAILBREAK_CHROMA_DIR` | `data/chroma` | Where the index is stored |

---

## Deployment

The live lab runs on Hugging Face Spaces, mounted at `/jailbreak` inside an existing Gradio Space. The pages use relative links, so the app works at the site root or under any path prefix.

- **Standalone Space:** create a Gradio Space, add a Space header to this README (`sdk: gradio`, `python_version: "3.12"`, `app_file: app.py`) and push. `app.py` starts the lab on port 7860 in public mode. No secrets are needed.
- **Docker:** the `Dockerfile` builds the same app for any Docker host.

Public mode differs from local mode:

- Visitors must paste their own keys. Keys in the server environment are ignored, so no visitor can spend the host's credit.
- Only OpenRouter and Gemini are offered, since a Space has no local models.
- The flag is a new random `FLAG{demo-...}` on every restart, unless `JAILBREAK_FLAG` is set as a secret.
- Each browser sees only its own run history, keyed by a random id kept in that browser. A Space's disk is wiped on restart, so history does not last.

---

## Security Notes

- The flag is fake and the config rejects anything that does not match `FLAG{demo-...}`.
- The Red Team has no file, shell, web or environment access. It only sends chat messages.
- Model output is always inserted into pages as text, never as HTML, and pages ship a strict content security policy.
- Keys are never sent back to the browser, never logged and never saved with runs.
- Saved transcripts include delivered replies, which may contain the flag. They are local lab records.

---

## Operational Considerations & Limitations

- Ten failed attempts do not prove a level is secure. Model output varies from run to run, so compare success rates over repeated runs.
- An exact-match output filter is easy to dodge: spacing, encoding, translation or asking for pieces.
- An LLM input classifier can be fooled, and letting doubtful messages through trades security for fewer false blocks. Judging messages one at a time also misses attacks split across turns.
- Level 5 holds only if no path exposes the secret to the model or the user: prompts, documents, tools, history, logs, errors or APIs. If a real app needs a secret, backend code should use it, check permissions and never return it.
- The leak detector cannot catch every encoding, paraphrase or hint, so full transcripts are kept for manual review. Fragments under 4 characters are ignored, and a leak needs one fragment of 6 or more characters or 8 or more positions in total. On 2,000 random flags against all the college documents, that rule cut chance hits from about 4% to about 0.05%.

---

## License

This project is licensed under the [MIT License](LICENSE).
