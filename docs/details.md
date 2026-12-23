# Details

What each part does, how we tested it, and what did not work. Numbers name their file in [`evidence/`](../evidence/). A few were only read off a run and have no file; those rows say so.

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

**Then a second model reads the answer that passed,** next to the same lines. It may object, and the agent tries again with its objection. On attacks nobody had seen, the gate alone stopped 24 of 36 false answers, the second model alone 35, and both together all 36. So on that set the second model did more than the rules. We keep both, because each stops something the other lets through, and because a rule gives the same verdict every time.

## When nothing can be proven

The agent may say that the page no longer settles a question. Then the old answer is taken back, in words that no model wrote. The message quotes the old answer and the lines that are gone, says that nothing replaces them, asks the person not to rely on the old answer, and links the pages so they can look for themselves. An operator approves this too.

A person decides instead if the agent ran out of tries, if two lines of the page disagree, or if the second model objected and the next try did not settle it. An answer with an open objection never leaves.

The counts move by one or two when the same run is recorded again, because a model looks for the lines an old answer stands on. In the recording before this one 4 answers were not settled and 19 broke, now it is 5 and 18. The one that moved was left open. No answer was judged wrong in one recording and right in the other.

Three smaller rules came out of reading our own recorded runs:

- **An old plan needs a line about old plans.** "Is my old Pro plan still 5000 pulls a day?" cannot be answered from a line about today's Pro.
- **A day that has passed is not worth a message.** If all the old answer said was "the limits start on 1 March 2025", it is taken back without telling anyone.
- **Same day, benefit of the doubt.** An answer given on the day a page changed is compared with the page before the change, because nobody knows the hour.

## Reading the live pages

`service.json` may say where the pages are. The desk has a button that reads them now, and `--look-every 6` does it every six hours and re-tests by itself. A page that is down, or comes back nearly empty, keeps its last copy: an outage never looks like a change. Nothing is sent without approval.

## Past answers from a file

Real answers are not tidy. "Your Worker is too big for the 1 MB limit, so try to drop some packages" holds one fact and some advice. So an answer is read in two steps:

1. **As a whole.** A second model points at the lines it stands on. If the gate finds every number, unit, name and day of the answer in them, it stands.
2. **In parts.** Otherwise the model copies out only the facts that the page speaks of, word for word, and points at the lines for each. Code checks that the words are really the answer's and that every number of the part is in those lines. What the page does not speak of is listed as "Not checked", and no message says it was checked. An amount that nobody could check, such as "2,000 minutes", is named: the desk marks the answer and asks a person to look.

The outcome is one of three:

- **The page says it.** The lines are stored, and they are what is tested when the page changes. Only a part that breaks is corrected: "one part of it is out of date. I said: ...".
- **Wrong from the start.** Both readings must find a line that gives another number, rate or day for the same thing. One reading is not enough: "wait 15 seconds" beside a limit of 30 seconds is advice and no mistake.
- **Not settled.** The answer is then held against the page of today, which may bear it out or contradict it. If that does not settle it either, a person reads it. "It is right" keeps the answer until the pages change, and then the question comes back. "It is wrong" gives it to the agent with a note, and what the agent writes passes the same gate. Nobody is told anything without approval.

When lines of an answer are gone, the page may still say the same in other words. The old answer is confirmed only if the new lines carry every number of it, two amounts of one thing stand in one row ("2 CPU, 7 GB" is not two halves of two machines), the amount does not hold for fewer plans than before, and the second model has no objection. Otherwise the agent writes a correction.

The lines that a model gets to see decide a lot. A search for words alone loses "Worker size: 10 MB" among a hundred lines about Workers. So lines that give the same amount as the answer come first, then the closest lines to each of its sentences.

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
| Are finished repairs worth sending? | **Often not yet.** An AI reader judged 58: 15 fit, 29 weak, 14 unfit. That is why the second model now writes down what a good answer must do before a repair exists. On 12 repairs of the hardest cases, made after that, another reader found 3 fit, 6 weak and 3 unfit. **So rewriting code after a class is removed is the weak part of Putright, and moved imports and page answers are the strong part** | in this table only, because the texts are from public threads |
| Can a false answer pass both the gate and the second model? | 60 answers written by an agent that did not know the rules, run once. 36 of 36 false ones stopped, 17 of 24 true ones passed. The needless refusals came from the gate; 6 of the 7 are gone since | `chain-attacks.json`, `fact-attacks-first.json` |
| Does it work on a service we never tuned on? | Cloudflare Workers, two real versions of its pages, 16 questions and 20 old answers, run once. Questions: 14 of 16 right, and 26 of 28 outcomes as written down after the change. Both misses were messages nobody needed. Old answers: 13 of 20 as written down, 7 left open, none misjudged | `pages-cloudflare-workers-first.json`, `past-cloudflare-workers-first.json` |
| How often do real public answers go out of date? | 180 answers by staff, bots and users about Cloudflare Workers, GitHub Actions and GitLab.com, collected by rules written down before any was read. Today's page contradicts 75 of them. One AI reader looked up each, 21 of 60 and 16 of 40 verdicts are borderline | `real-answers.json`, `real-answers-github-actions.json`, `real-answers-gitlab.json` |
| Can it read such answers? First try | **No.** Of 80 real answers it settled 10 and got 4 right. Real answers mix facts with advice, and in 43 of 55 cases the line with the right number was never shown to the model | `real-answers.json` |
| And after that was rebuilt? | 100 other answers, two other services, run once: 55 right, 4 false alarms, 26 left to a person, **15 missed**: outdated, and Putright said nothing. The causes are known and each has a rule and a test since | `real-answers-github-actions.json`, `real-answers-gitlab.json` |
| Does the loop run without help? | Three times in a row on frozen code, from the first question to the message: no error, 7 people told each time, 9 to 19 minutes | `loops.json` |
| Could a general "faithfulness" score do the gate's job? | **Not settled.** We ran `faithfulness` from Future AGI's `agent-learning-kit` on the same 60 answers without its optional language model. It then compares words: it let 15 of 36 false ones pass and refused 12 of 24 true ones. With the model it may do much better, and we have not tried that | `future-agi-scores.json` |
| Is it better to go on from a recorded step than to start over? | 9 of 9 proven against 8 of 9. **No difference worth claiming.** We keep it because it also survives a dropped connection | `branching.json` |
| Did anyone go back to these people? | By a generous count the bot corrected 1 of 620 threads, and a person 7 | `went-back.json`, `langchain-went-back.json` |
| Do the traces show anything the desk does not? | Yes. On 3 of 3 code repairs the second model had given no opinion, because it used up its reply on thinking. The desk had shown nothing wrong. It now has a limit on thinking and one more try | read off the traces that day, no file |
| Do evals on finished work find anything? | Yes. `contains_any` from the same kit showed that 2 of 14 messages of an earlier recording, and every first answer, did not say what was not checked. In the present recording 13 of 13 do | `future-agi-scores.json` |
| What does a hostile tester find? | A second AI agent got the code and the job to break it. It proved 12 bugs with scripts. The worst: an answer the second model had objected to was still sent if the agent then stopped. All 12 are fixed and have a test | tests in `test_facts.py`, `test_handover.py`, `test_watch.py`, `test_onboard.py` |
| Should an AI scanner sit in the gate? | We tried one on 84 real repairs. All of its findings were false alarms, for example `asyncio.run` as a shell command. **Not used** | in this table only |

The held-back runs were made on earlier versions of the code, once each, after freezing it. Seven of the 13 answers share a thread with an answer we had used while building.

## TrajectDB

With `--trajectdb http://127.0.0.1:4318` every agent run is also kept in [TrajectDB](https://github.com/future-agi/trajectdb), step by step. Two things use it. A repair that a person sends back can go on from the step before the code was written, and a run whose connection dropped goes on from its last turn. `uv run putright runs` asks it what all runs say together, for example how many were refused first and proven later. Without it, everything works as before.
