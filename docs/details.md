# Details

What each part does, how we tested it, and what did not work. Every number names its file in [`evidence/`](../evidence/).

## The loop, step by step

1. **Every answer has a check that can be repeated.** For a past code answer: these imports exist in this exact release. For a new code answer: the whole code runs. For an answer without code: these lines are on the page.
2. **A release arrives, or a page changes, and every check runs again.**
3. **Lookup first, model second.** If a missing name has one certain new home, no model is used. Otherwise the agent reads the real source, or the real page, and proposes a repair.
4. **A gate without a model decides.** It names its reasons, and the agent may try again.
5. **A model from another maker may object.** It can stop a repair and never approve one.
6. **Plain rules decide who hears about it.** Each decision comes with its reason in one sentence. Somebody who is still on the old release can say so and is left alone.
7. **A person decides.** They approve, decline, or send it back with a note. They may change the wording, but not the code or the quoted lines. One correction is sent once, to one person.
8. **The proof becomes the new check,** so the next release tests the correction too.

A person can also press "this did not work for me". That starts the same loop for one answer.

## The sealed lab

Code from models and from the internet runs only in a container with no network, no keys, a read-only disk, an unprivileged user, and limits on memory, processors and time. Each release is installed with the dependencies people had on the day it came out.

Calls to a model reach a stand-in inside the container. After a repair passes, its prompts can be sent to a real model and the replies played back, so the code is also seen handling a real reply. A proof shows that code runs and is wired up. It says nothing about how good a real reply would be.

## The gate for code

It refuses invented names and arguments, a faked library, hidden errors, lines that never ran, checks that check nothing, pretend parts, test text left in the code, made-up keys, model calls sent somewhere else, a model that is set up and never called, a tool run by hand so that its lines count, and code riskier than the answer it replaces.

## The gate for pages

It takes an answer apart, clause by clause. Each number needs a line about the same plan, in the same unit, at the same rate, under the same condition. A date must be the date of the same event. A number that holds only from a later day has to say so. "Not" may not turn a line round. The words of a service (its plans, and what its limits count) come from `service.json`, so nothing in the code belongs to one company.

Pages are cut into statements first: a sentence group, a bullet with its heading, or a table row with its column names. A condition above a list belongs to every item of the list.

## Reading the live pages

`service.json` may say where the pages are. The desk has a button that reads them now, and `--look-every 6` does it every six hours and re-tests by itself. A page that is down, or comes back nearly empty, keeps its last copy: an outage never looks like a change. Nothing is sent without approval.

## Past answers from a file

A second model points at the lines an old answer stands on. It decides nothing:

- **The page says it:** the gate finds every number, unit, name and day of the answer in those lines.
- **Wrong from the start:** the gate finds another number, rate or day for the same thing in a line the model named.
- **Not settled:** everything else. A person should read it, and nobody is told anything.

## Who is told

| Release | Broken answers | Would be told | Corrected quietly |
|---|---|---|---|
| LlamaIndex 0.10.1 | 203 | 62 answers, 44 people | 141 |
| LlamaIndex 0.11.0 | 23 | 13 answers, 10 people | 10 |
| Ragas 0.2.0 | 59 | 46 answers, 22 people | 13 |
| LangChain 1.0.0, and LlamaIndex 0.12.52, 0.13.0 and 0.14.26 | 507 | 0 | all |

This assumes that every repair is proven. Most corrections message nobody, and we think that is right: a thread that was closed two years ago does not need a new message. The stored answer is corrected all the same, so the bot does not repeat it. People in the public history are never contacted. Run `scripts/size_contacts.py` to repeat it.

## Experiments, including the ones that failed

| Question | What happened | File |
|---|---|---|
| Can a lookup repair answers without a model? | LlamaIndex 0.10.1: 73 of 78 held-back answers. LangChain 1.0.0: 162 of 171. The libraries' own migration tables, which the code never reads, agree on 80 of 80 and 143 of 143 names | `lookup-locked.json`, `langchain-lookup-locked.json` |
| Does the agent beat its own model? | 13 held-back answers on LlamaIndex 0.13.0: 12 pass the gate, against 10 for the same model with one try, no tools and no gate. **Too few cases to call it a lead.** The difference that matters is that the model alone cannot say which 3 failed | `repairs-0.13.0-locked.json` |
| Is a passed gate enough? | **No.** We read the first 17 repairs the agent made for LangChain, and 6 were not fit to send. They held test text or pretend parts. The gate now refuses those kinds | `live-run-langchain-1.0.0-first.json`, `live-run-langchain-1.0.0.json` |
| Can the second model be trusted? | Shown 16 repairs next to somebody else's question, it refused 14. Shown 16 that match, it refused 2 | `second-model-check.json` |
| Are finished repairs worth sending? | **Often not yet.** An AI reader judged 58: 15 fit, 29 weak, 14 unfit. That is why the second model now writes down what a good answer must do before a repair exists | in this table only, because the texts are from public threads |
| Is it better to go on from a recorded step than to start over? | 9 of 9 proven against 8 of 9. **No difference worth claiming.** We keep it because it also survives a dropped connection | `branching.json` |
| Did anyone go back to these people? | By a generous count the bot corrected 1 of 620 threads, and a person 7 | `went-back.json`, `langchain-went-back.json` |
| Should an AI scanner sit in the gate? | We tried one on 84 real repairs. All of its findings were false alarms, for example `asyncio.run` as a shell command. **Not used** | in this table only |

The held-back runs were made on earlier versions of the code, once each, after freezing it. Seven of the 13 answers share a thread with an answer we had used while building.

## TrajectDB

With `--trajectdb http://127.0.0.1:4318` every agent run is also kept in [TrajectDB](https://github.com/future-agi/trajectdb), step by step. Two things use it. A repair that a person sends back can go on from the step before the code was written, and a run whose connection dropped goes on from its last turn. `uv run putright runs` asks it what all runs say together, for example how many were refused first and proven later. Without it, everything works as before.
