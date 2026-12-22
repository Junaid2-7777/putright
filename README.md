# Putright

**Your support bot was right in June. Then you shipped a release. Which of its answers stopped working, and who is telling the people who have them?**

Putright goes back over what a support bot already told people. When a new release breaks an old answer, it finds that answer, repairs it, proves the repair by running it, and tells the right person. A human approves every message.

Built for Future AGI Hacks, Track 04 (Support).

## The problem, measured on a real bot

We took the public answers a real support bot gave on two GitHub repositories, and re-tested them against the releases that followed.

| | LlamaIndex | LangChain |
|---|---|---|
| Answers given | August 2023 to August 2026 | July 2023 to January 2025 |
| Answers with code imports we could check | 1,179 | 598 |
| Broken by a later release | **271**, by five releases | **462**, by one release (1.0.0) |
| People who had received those answers | 174 | 315 |
| Threads they sit in | 228 | 392 |
| Threads where the bot later mentioned the fix | at most 1 | 0 |
| Threads where a person did | at most 3 | at most 4 |

Run the app and open `/record` to step through the releases and see each answer. The code for these counts is in [`scripts/`](scripts/), and the results are in [`evidence/`](evidence/). "Broken" means a name the answer imports was removed, or was kept only to raise an error. It does not mean the person was still using that code.

## How it works

```mermaid
flowchart LR
  A[Past answers] --> B[Ledger: answer, person, release, check]
  Q[New question] --> C[Answer agent] --> G
  R[New release] --> D[Re-test every answer]
  B --> D
  D -- still works --> N[Do nothing]
  D -- broken --> L[Look up where the import went]
  L -- one certain home --> G{Proof gate}
  L -- not certain --> E[Repair agent] --> G
  G -- refused, with the reason --> E
  G -- proven --> S[Second opinion]
  S --> W[Rules: tell, correct quietly, or ask a person]
  W --> H[Operator decides]
  H -- sent back with a note --> E
  H --> M[The person sees the correction]
  G -. the proof is kept as a test .-> B
```

1. **Every answer has a check we can repeat.** For old answers it is "these imports exist in this exact release". For new answers it is a full run of the code.
2. **A release arrives and every check runs again**, in a sealed container that holds that release and nothing else.
3. **Lookup first, AI second.** If the missing name has one certain new home, no model is used. Otherwise an agent reads the real source of both releases and submits a repair.
4. **A gate that is not a model decides.** It runs the repair and refuses it unless every line really ran.
5. **A second model from another maker** says whether the repair still does the job. If it objects, the agent hears why and gets one more try. If it still objects, a person takes over. It can never approve anything.
6. **Plain rules decide who hears about it**, and give the reason in one sentence.
7. **A person decides.** They approve it, decline it, or send it back with a note, and the agent tries again through the same gate. They may change the wording, but not the code that was proven. One correction is sent once, to one person.
8. **The correction becomes the new check**, so the next release tests it too. A person can also say "this did not work for me", which starts the same loop for one answer.

## How it avoids hallucination

The model never decides what is true. It may only propose code, and the code is run against the real release before anyone sees it. The gate refuses invented classes, invented arguments, a faked library, hidden errors, lines that never ran, checks that check nothing, pretend parts and test text left in the code, made-up keys, model calls sent somewhere else, a model that is set up and never called, a tool run by hand so its lines count, and code riskier than the answer it corrects. We planted ten bad repairs against the real library, and all ten were refused ([`tests/test_lab.py`](tests/test_lab.py)). If nothing can be proven, Putright says so and passes the case to a person. The message to the person is filled in from checked facts, not written by a model, and it states what was not checked.

## Results

Each score below comes from answers we set aside. We froze the code, then ran it on them once.

### Repair by lookup, no AI

| Release | Answers fully repaired | Checked against the library's own migration table |
|---|---|---|
| LlamaIndex 0.10.1 | 73 of 78 | 80 of 80 names lead to the same object |
| LangChain 1.0.0 | 162 of 171 | 143 of 143 names lead to the same object |

The repair code never reads those tables. Names they do not cover were only checked by importing them. Names with no certain home were handed over, not guessed.

### Repair by the agent

LlamaIndex 0.13.0 removed whole features, so most answers had to be rewritten. We gave the same 13 answers to Putright and to the same model on its own (one try, no tools, no gate).

| | Putright | Same model alone |
|---|---|---|
| Code that passes the gate | **12 of 13** | 10 of 13 |
| A second model says it does the job | 10 yes, 1 partly, 1 not asked (lookup) | 6 yes, 1 partly, 2 no, 1 no reply |
| Knows which of its repairs failed | Yes, 1 went to a person | No |

Read this with care. Thirteen answers is a small set. Seven of them share a thread with an answer we used while building, and we had read two more threads before. The second model also takes part in Putright's own loop, which favours Putright in that row. The model alone was allowed 24,000 tokens for its reply, because with Putright's own limit of 7,000 it gave no reply 11 times out of 13. Every case is in [`evidence/repairs-0.13.0-locked.json`](evidence/repairs-0.13.0-locked.json).

### What a passed gate does not tell you

We then ran the whole app on LangChain 1.0.0, a library the agent had never worked on. The lookup repaired 445 of the 462 broken answers in about 25 seconds, and all 17 repairs the agent made passed the gate and the second model. We read those 17, and **6 were not fit to send**. They held test text, pretend embeddings, or an Azure model whose calls had been sent to OpenAI. The code ran, so the gate was satisfied.

The gate now refuses all of that. On the next run the agent repaired 16 of 17 and passed one to a person. One of the 16 still had a step only the test needed, so we taught the stand-in model to answer in the shape a prompt asks for, which removes the reason for that step. The 12 held-back repairs above contain nothing of the kind.

We also measured the second model. Shown 16 repairs paired with somebody else's question, it refused 14. That is useful, and it is not proof. This is why a person approves every repair the agent makes. The runs are in [`evidence/live-run-langchain-1.0.0-first.json`](evidence/live-run-langchain-1.0.0-first.json), [`evidence/live-run-langchain-1.0.0.json`](evidence/live-run-langchain-1.0.0.json) and [`evidence/second-model-check.json`](evidence/second-model-check.json).

### The same proofs, run again

Future AGI's evaluation kit ran all 12 Putright proofs again in fresh containers, and all 12 passed.

## Run it

You need [uv](https://docs.astral.sh/uv/), Docker, and a key for an OpenAI-compatible model provider.

```bash
uv sync
cp .env.example .env        # add ADAPTION_API_KEY
uv run putright serve
```

| Page | For |
|---|---|
| http://localhost:8017 | People who ask, and receive corrections |
| http://localhost:8017/desk | The operator who loads a release and approves corrections |
| http://localhost:8017/record | What real releases did to a real bot's answers |

To load the public history as well, sign in with `gh` and run these first. They only read public threads.

```bash
uv run python scripts/import_history.py run-llama/llama_index dosubot llama_index.core 2024-02-12 2024-12-31 year-2024
uv run python scripts/import_history.py run-llama/llama_index dosubot llama_index.core 2025-01-01 2026-12-22 answers
uv run python scripts/import_history.py langchain-ai/langchain dosubot langchain 2023-07-01 2024-12-31 langchain
```

Then serve LangChain on its own port and ledger:

```bash
uv run putright serve --library langchain --port 8018 --db langchain.db
```

To put it on a server, see [`deploy/`](deploy/README.md).

**Check our main number yourself, with no key.** This needs only Docker. It builds two sealed images and re-tests the 598 LangChain answers:

```bash
uv run putright replay --package langchain --before 0.3.27 --after 1.0.0 --answers data/langchain.jsonl --given-before 2025-10-17
```

Tests:

```bash
uv run pytest tests/test_rules.py tests/test_loop.py tests/test_web.py tests/test_agent.py    # three seconds, no Docker or network
uv run pytest tests/test_lab.py tests/test_lab_langchain.py   # two minutes, runs the real libraries in the sealed lab
```

## Future AGI

Every model call, tool call, gate decision and contact decision is traced with `traceai-openai` and `fi-instrumentation-otel`. The gate's verdict is attached to its span as an evaluation. [`scripts/score_with_future_agi.py`](scripts/score_with_future_agi.py) scores finished repairs with three custom metrics in `agent-learning-kit`, and each one checks by running or comparing, not by asking a model. With `FI_API_KEY` and `FI_SECRET_KEY` set, traces go to Future AGI. Without them, the same spans go to `.cache/traces.jsonl`.

## The sealed lab

Code from models and from the internet only ever runs in a container with no network, no keys, a read-only disk, an unprivileged user, and limits on memory, processors and time. Each release is installed with the dependencies people had on the day it came out. Calls to OpenAI reach a stand-in inside the container, so a proof shows that code runs and is wired up. It says nothing about how good a real model's reply would be.

## Limits

- An import check does not notice a function that kept its name and changed its behaviour. New answers get a full run, which does.
- "It ran" is not "it is what you needed". That is why there is a second opinion and a human approval.
- Two libraries are set up: LlamaIndex and LangChain. A new Python library needs one entry in [`libraries.py`](src/putright/libraries.py). Anything that is not a Python library needs its own kind of check, which is not built.
- People in the imported public history are never contacted. Nothing is ever posted to GitHub.

## Data

[`data/`](data/) holds links, dates and import names. It holds no user names and no answer text. The import script fetches the public text to your own machine.
