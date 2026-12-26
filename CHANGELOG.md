# What changed

The newest version stands first. Results are in [docs/benchmarks.md](docs/benchmarks.md), the way there in [docs/build-log.md](docs/build-log.md).

## 0.2.0, December 2026

**Answers from pages**

- The checks in plain code know many more ways to be wrong: a figure with the wrong plan, unit, period, condition or day, a "no" that the page does not say, a promise nobody made, an answer in another language. [docs/gate.md](docs/gate.md) lists the rules, most of them with an example.
- The agent first writes down what the question asks for. A point that the pages leave open is named in the answer.
- When a draft is refused or a reader objects, the agent may look things up again, up to four times.
- Plain code now sees if two pages, or two sections of one page, give two figures for the same thing. The agent looks once more, and if the answer still needs one of them, a person gets both lines.
- Future AGI's `groundedness` can read every answer from a page before it leaves (optional). It can stop one and never approves one.
- Text in a question, an old answer or a page that wants to steer the agent is refused.
- Anybody can try to fool the first check on the page `/try`. It runs the program's own files in the browser, without a server.
- The reader of pages keeps the names of plans with their figures in more kinds of price tables, and refuses error pages and sign-in pages.

**Old answers**

- If the old figure is gone and the new answer brings nothing in its place, plain code takes the old answer back. Before, a letter could say only that a number is no longer given.
- A letter says that something changed only if the stored pages show it. It quotes the outdated passage by itself, shows the line with the new figure, and does not leave if all that was said still holds and the new answer says nothing new about it.
- What an old answer says of a setting is compared with the row of that name. A default that still stands is not called out of date, and a setting that nothing reads any more is named in the letter, or a person gets the case.
- The same answer given to several people is mended once. Each of them gets a letter of their own.
- Somebody who gets a correction can object to it. A disputed correction is marked, and it is not approved together with others.

**Code**

- The comparison of calls with the new release follows more names through an answer, and says which calls it could not read.
- More tricks that only make a test pass are refused, such as hidden errors, stand-ins for the library and made-up results. So is code that is riskier than the answer it corrects.

**The desk**

- Laid out anew: the days on top, a pile for each kind of card, and one card with all that a decision needs. A decision can carry the name of who made it.
- A sentence of the old answer is struck out only if neither the page nor the new answer says it any more. A card for code names the arguments that the new code has dropped.
- A letter that a person changes is held against more words that would turn its meaning round, such as "so-called" and "used to".
- It says when the model provider asked for a pause, and takes up again what stood still.
- The two closest earlier decisions go to the page agent.

**Running it**

- `uv run putright forget` deletes a person from this computer. `PUTRIGHT_KEEP_DAYS` deletes closed answers after a number of days.
- E-mail addresses, phone numbers, card and order numbers and keys are hidden before anything goes to a model, a trace or Future AGI.
- [`examples/zendesk.py`](examples/zendesk.py) takes over the past answers of Zendesk tickets and posts approved letters on them. It was tested against a stand-in, never on a real account.
- `PUTRIGHT_WEBHOOK` names an address that hears when somebody should look at the desk, and `/health` answers a monitor.
- The container serves a service of your own from its volume.
- `uv run putright serve` starts with Docker's pages if no library is named, and `--short` shows the whole loop with three old answers.
- At the start it asks both models one tiny question, and says why one of them does not answer: a wrong key, no credit, an unknown model or no connection. The desk names the same reason.
- Models of OpenAI are asked in the form they need. These requests are tested, but nobody has made a live run with them yet.
- After an outage it tries again by itself, up to three times for each version. If one change leaves the agent more than 200 different answers to correct, it asks before it goes on (`PUTRIGHT_MOST_REPAIRS`).
- Every trace says which version, which rules and which commit made it.

**Measuring**

- `evidence/summary.json` holds every number that a public text may quote, and a test fails if the README or a page quotes another one.
- New: blind sets, a comparison with one plain request to a model, the cost of an answer, and every version of the gate against the same attacks.

A ledger made by 0.1.0 opens in 0.2.0 and is brought up to date at the first start. It does not go back, so keep a copy of the file.

## 0.1.0, 24 December 2026

The first public version: answers from the pages of Docker and Cloudflare, answers with code about LlamaIndex, LangChain and Ragas with a sealed lab, the desk, the letters, and a recorded run (`uv run putright demo`).
