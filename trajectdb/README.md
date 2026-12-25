# TrajectDB, if you want it

An optional part. Putright works without it, and also while it is down. [TrajectDB](https://github.com/future-agi/trajectdb) is Future AGI's database for the runs of agents. The `Dockerfile` here takes version 1.12.0 from their release page and checks its SHA-256.

```bash
docker build -t putright-trajectdb trajectdb
docker run -d -p 127.0.0.1:4318:4318 -v putright-trajectdb:/data putright-trajectdb serve --data /data --bind 0.0.0.0:4318 --allow-insecure-bind
uv run putright serve --trajectdb http://127.0.0.1:4318
```

Started like this it asks for no password. So keep `127.0.0.1` in the second line: then only programs on the same computer reach it. If yours does want a key, put it into `TRAJECTDB_API_KEY`.

**What it is used for.** Every step of every agent run is stored there: what the model was asked and replied, each lookup, each refusal of a gate. Two things need it:

- A code repair that a person sends back goes on from the step before the code was written. The agent keeps what it has read.
- If the model provider drops the connection, the run goes on from its last turn.

In our one trial, going on from a recorded step was not better than starting over. [`branching.json`](../evidence/branching.json) holds that trial.

**What all runs say together,** for example how often a refused repair passed later:

```bash
TRAJECTDB_URL=http://127.0.0.1:4318 uv run putright runs
TRAJECTDB_URL=http://127.0.0.1:4318 uv run putright runs --load .cache/traces.jsonl    # adds earlier runs first
```

On Windows, put `TRAJECTDB_URL` into `.env` instead.

**Good to know**

- E-mail addresses, phone numbers, card and account numbers, order numbers and keys are hidden before a step is stored. Names are not. `putright forget` does not reach this database.
- Version 1.12.0 keeps the text of a message and drops its tool calls. So Putright stores such a message whole, as text, and turns it back when it reads it.
- The steps are sent from a thread of their own, so the agent never waits for the database. A step that could not be sent is lost here, and still stands in `.cache/traces.jsonl`.
- The last runs we recorded in a real TrajectDB are of 23 December, from before the changes of 24 and 25 December. The tests that need one run with `TRAJECTDB_TEST_URL=http://127.0.0.1:4318 uv run pytest tests/test_runs.py`, and are skipped without it.
