# Details

What each part does, how we tested it, and what did not work. Numbers name their file in [`evidence/`](../evidence/). A few were only read off a run and have no file; those rows say so. Commit numbers here and in the evidence come from our working history, which was condensed into the first ten commits of this repository.

## The problem in numbers

We collected 280 answers that people and bots had given in public about the limits and prices of five services: staff 144, other users 125, bots 11 (`public-answers.json`). An agent looked up what each page said on the day of the answer, and what it says now.

| | Cloudflare Workers | GitHub Actions | GitLab.com | Fly.io | Supabase | Together |
|---|---|---|---|---|---|---|
| Public answers | 80 | 60 | 40 | 50 | 50 | 280 |
| Today's page contradicts | 43 | 17 | 15 | 28 | 9 | **112** |
| of these: right on their day | 38 | 8 | 9 | 10 | 3 | **68** |
| of these: wrong already | 3 | 8 | 2 | 1 | 5 | **19** |
| of these: the page of their day does not settle it | 2 | 1 | 4 | 17 | 1 | **25** |
| of these: borderline, by the agent's own judgement | 5 | 11 | 9 | 19 | 4 | **48** |

The same thing happens to code: a release removes a name, and every old answer that uses it stops working. We took what one real support bot told people on GitHub and tested it against the releases that followed.

| | LlamaIndex | LangChain |
|---|---|---|
| Past answers collected | 1,179 | 598 |
| Broken by a later release | **271**, given to 174 people | **462**, given to 315 people |
| Threads the bot went back to | at most 1 of 228 | 0 of 392 |

Of the 598, 131 already failed on the version before 1.0, 462 broke with it, and the imports of 5 still exist. LlamaIndex was tested on six releases, and five of them broke something. At each one between 54 and 158 answers had already failed and up to 12 could not be checked. "Broken" means the code imports a name that the release removed. We checked the imports of these old answers and did not run their code. We do not know who still used it, and we do not claim that anyone was harmed.

**Putright would not message all of them.** A thread that was closed two years ago needs no new message, so by its own rules 75 of these 733 answers lead to one, to 54 people. The others are corrected quietly, so the bot does not repeat them.

## The loop, step by step

![The operator's desk in the recorded run: what the page no longer says, what it says now, and the message that waits for approval](desk.png)

1. **Every answer has a check that can be repeated.** For a past code answer: these imports exist in this exact release. For a new code answer: the whole code runs. For an answer without code: these lines are on the page.
2. **A release arrives, or a page changes, and every check runs again.**
3. **Lookup first, model second.** If a missing name has one certain new home, no model is used. Otherwise the agent reads the real source, or the real page, and proposes a repair.
4. **A gate without a model decides.** It names its reasons, and the agent may try again.
5. **A model from another maker may object.** It can stop a repair and never approve one.
6. **Rules decide who hears about it, with one exception.** If the page gives no other number or day for the same thing, the second model is asked whether the change matters to this person. If it says no, the answer is corrected quietly, and the desk says who said so. Without its reply the correction is written as one to send. Each decision comes with its reason in one sentence, and the operator sees it. Somebody who is still on the old release can say so and is left alone.
7. **A person decides.** They approve, decline, or send it back with a note. They may change the wording, but not the code, a quoted line or any number of the message, nor the order of the numbers. On a live desk the gate also reads the new words of the answer. The other new words are not checked, so the message says that a person changed it. For an answer from a file or a bot, an approval can be undone until the bot or the helpdesk has taken the message along. A visitor of Putright's own page can read a message at once, so that approval is final. One correction is sent once, to one person. At most one correction waits per answer.
8. **The proof becomes the new check,** so the next release tests the correction too.

A person can also press "this did not work for me". That starts the same loop for one answer, and it survives a restart.

Your bot or helpdesk collects approved corrections as a list or a CSV. Both leave out what was replaced, taken back or has gone stale since. They know what was collected, not what your side really sent.

## The sealed lab

Code from models and from the internet runs only in a container with no network, no keys, a read-only disk, an unprivileged user, and limits on memory, processors and time. Each release is installed with the dependencies people had on the day it came out.

Calls to a model reach a stand-in inside the container. After a repair passes, its prompts can be sent to a real model and the replies played back, so the code is also seen handling a real reply. A proof shows that code runs and is wired up. It says nothing about how good a real reply would be.

## The gate for code

It refuses invented names and arguments, a faked library, hidden errors, lines that never ran, checks that check nothing, pretend parts, test text left in the code, made-up keys, model calls sent somewhere else, a model that is set up and never called, a tool run by hand so that its lines count, and code riskier than the answer it replaces.

The gate for code first stopped only 17 of 94 bad repairs. We used the attacks to mend it. It now refuses 87, lets 6 through with the weak spot named in the message, and lets 1 through. It also refuses 7 of 37 good ones. That is a regression test, not an estimate for attacks nobody has thought of.

## The gate for pages

It takes an answer apart, clause by clause. Each number needs a line about the same plan, in the same unit, at the same rate, under the same condition. A date must be the date of the same event. A number that holds only from a later day has to name that day, in the usual wordings ("starting", "effective", "as of", "will take effect on"). It does not see "in January 2027" or "by 15 January". A price in the row of a plan is the price of the plan, not of a seat or a setup fee. Dollar, euro, pound and rupee are different units. "Not" may not turn a line round. The words of a service (its plans, and what its limits count) come from `service.json`, so nothing in the code belongs to one company.

Pages are cut into statements first: a sentence group, a bullet with its heading, or a table row with its column names. A condition above a list belongs to every item of the list.

**Then a second model reads the answer that passed,** next to the same lines. It may object, and the agent tries again with its objection. On attacks nobody had seen, the gate alone stopped 24 of 36 false answers, the second model alone 35, and both together all 36. So on that set the second model did more than the rules. We keep both, because each stops something the other lets through, and because a rule gives the same verdict every time.

## When nothing can be proven

The agent may say that the page no longer settles a question. Then the old answer is taken back, in words that no model wrote. The message quotes the old answer and the lines that are gone, says that nothing replaces them, asks the person not to rely on the old answer, and links the pages so they can look for themselves. An operator approves this too.

A person decides instead if the agent ran out of tries, if two lines of the page disagree, or if the second model objected and the next try did not settle it. An answer with an open objection never leaves.

The counts move by one or two when the same run is recorded again, because a model looks for the lines an old answer stands on. Between recordings 4 or 5 answers were not settled, and 18 or 19 broke. No answer was judged wrong in one recording and right in another. What a repair becomes moves more: one recording took 8 answers back, a later one 3, and this one 5. In the first of these the agent gave up when the page had dropped a figure and said something else instead, although that is the answer. It now has a rule for this, and still does it now and then. When the page has only fallen silent, the message says "no longer borne out by the page" and not "out of date".

Three smaller rules came out of reading our own recorded runs:

- **An old plan needs a line about old plans.** "Is my old Pro plan still 5000 pulls a day?" cannot be answered from a line about today's Pro.
- **A day that has passed is not worth a message.** If all the old answer said was "the limits start on 1 March 2025", it is taken back without telling anyone. If it also holds a rule, the person is told.
- **Same day, benefit of the doubt.** An answer given on the day a page changed is compared with the page before the change, because nobody knows the hour.

## Reading the live pages

`service.json` may say where the pages are. The desk has a button that reads them now, and `--look-every 6` does it every six hours and re-tests by itself. A page that is down, or comes back nearly empty, keeps its last copy, and no new version is made until every page could be read or a person accepts the short one: an outage never looks like a change. A version holds only pages that were read on its day. Nothing is sent without approval.

A correction names the day of the stored page it quotes: "The page of 21 January 2025 said:". It does not claim to know what the page said at the moment of the answer.

## Past answers from a file

Real answers are not tidy. "Your Worker is too big for the 1 MB limit, so try to drop some packages" holds one fact and some advice. So an answer is read in two steps:

1. **As a whole.** A second model points at the lines it stands on. If the gate finds every number, unit, name and day of the answer in them, it stands.
2. **In parts.** Otherwise the model copies out only the facts that the page speaks of, word for word, and points at the lines for each. Code checks that the words are really the answer's and that every number of the part is in those lines. What the page does not speak of is listed as "Not checked", and no message says it was checked. An amount that nobody could check, such as "2,000 minutes", is named: the desk marks the answer and asks a person to look.

The outcome is one of three:

- **The page says it.** The lines are stored, and they are what is tested when the page changes. Only a part that breaks is corrected: "one part of it is out of date. I said: ...".
- **Wrong from the start.** Both readings must find a line that gives another number, rate or day for the same thing. One reading is not enough: "wait 15 seconds" beside a limit of 30 seconds is advice and no mistake.
- **Not settled.** The answer is then held against the page of today, which may bear it out or contradict it. If that does not settle it either, a person reads it. "It is right" keeps the answer. As soon as a new version of the pages has a line close to an open answer, that answer is read again. "It is wrong" gives it to the agent with a note, and what the agent writes passes the same gate. Nobody is told anything without approval.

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
| Can a lookup repair answers without a model? | LlamaIndex 0.10.1: 73 of 78 held-back answers. LangChain 1.0.0: 162 of 171. The libraries' own migration tables, which the code never reads, agree on 80 of 80 and 143 of 143 names | `repaired-by-lookup.json`, `lookup-locked.json`, `langchain-lookup-locked.json` |
| Is a new import enough? | **Not always.** On Ragas 0.2.0 one class moved and its arguments changed too, so for 4 of 6 answers the new import only moved the error one line down. Since then every call to the library is compared with the signatures of the new release, without a model and without running the answer. Over 642 such repairs: 1,567 calls, 1,141 fit, 335 could not be asked, 91 are refused. We then made those 91 calls in the sealed lab: 90 raised the error we expected, and 1 stopped earlier at a missing package. (Our first count said 1,346 fit. Two AI reviewers found that about 200 of those go to functions that take any arguments, so nothing had been compared.) A call that the new release broke goes to the agent: the 4 on Ragas, none on LlamaIndex and LangChain. Another 60 answers held a call that the release before refused as well, such as `FAISS.create_faiss_index()`, which does not exist. The message now names that line | `calls-compared.json` |
| Does the agent beat its own model? | 13 held-back answers on LlamaIndex 0.13.0: 12 pass the gate, against 10 for the same model with one try, no tools and no gate. **Too few cases to call it a lead.** The difference that matters is that the model alone cannot say which 3 failed | `repairs-0.13.0-locked.json` |
| Is a passed gate enough? | **No.** We read the first 17 repairs the agent made for LangChain, and 6 were not fit to send. They held test text or pretend parts. The gate now refuses those kinds | the count of 6 has no file; the runs: `live-run-langchain-1.0.0-first.json`, `live-run-langchain-1.0.0.json` |
| Can the second model be trusted? | Shown 16 repairs next to somebody else's question, it refused 14. Shown 16 that match, it refused 2 | `second-model-check.json` |
| Are finished repairs worth sending? | **Often not yet.** An AI reader judged 58: 15 fit, 29 weak, 14 unfit. That is why the second model now writes down what a good answer must do before a repair exists. On 12 repairs of the hardest cases, made after that, another reader found 3 fit, 6 weak and 3 unfit. **So rewriting code after a class is removed is the weak part of Putright, and moved imports and page answers are the strong part** | in this table only, because the texts are from public threads |
| And on a library held back until the end? | **The same, and it gives up too soon.** Ragas 0.2.0 broke 59 answers. All of them, run once on frozen code (`1a56e3d`): 6 repaired by lookup, 53 for the agent, which repaired 24 and gave up on 29. AI readers who did not know what had made the messages, each checked by a second one: 8 fit, 9 weak, 7 unfit. 17 of the 24 messages held a sentence that the library's source does not bear out, and 6 of the 7 unfit ones had a "yes" from our second model. For 28 of the 29 they found a way in the source; nobody ran those. We tried a rule against false claims that something "is gone": it raised 8 alarms on 84 messages, nearly all wrong, so it is not in the product | `repairs-ragas-0.2.0.json` |
| Can a false answer pass both the gate and the second model? | 60 answers written by an agent that did not know the rules, run once. 36 of 36 false ones stopped, 17 of 24 true ones passed. The needless refusals came from the gate; 6 of the 7 are gone since | `chain-attacks.json`, `fact-attacks-first.json` |
| Does it work on a service we never tuned on? | Cloudflare Workers, three real versions of its pages, 16 questions and 20 old answers (these met the first two versions), run once. Questions: 14 of 16 right. The two misses gave the right figure in a form our check did not take: "0.30 dollars", and "0.50" without a currency. After the change 26 of 28 outcomes were as written down; both misses were messages nobody needed. Old answers, first reading: 13 of 20 as written down, and the other 7 were left open. It caught 1 of the 3 wrong ones, and called no right one wrong | `pages-cloudflare-workers-first.json`, `past-cloudflare-workers-first.json` |
| How often does today's page contradict real public answers? | 280 answers by staff, bots and users about Cloudflare Workers, GitHub Actions, GitLab.com, Fly.io and Supabase, collected by rules written down first. For three services the searches were widened or narrowed while reading, before any verdict was made. Today's page contradicts 112. 68 of those were right on their day, 19 were wrong already, 25 are unclear. An AI agent looked up each. Over all 280 many verdicts are borderline: 29 of 50 at Fly.io, 22 of 50 at Supabase, 21 of 60 at GitHub, 16 of 40 at GitLab.com | `real-answers.json`, `real-answers-*.json` |
| Can it read such answers? First try | **No.** Of 80 real answers it settled 10 and got 4 right. Real answers mix facts with advice, and in 43 of 55 cases the line with the right number was never shown to the model (read off the run, no file) | `real-answers.json` |
| And after that was rebuilt? | 100 other answers, two other services, run once: 55 right, 4 false alarms, 26 left to a person, **15 missed**: it marked 11 as still right and left 4 alone. Of 12 answers that were wrong already on their day it noticed 1 and took 7 as right. The causes of the 15 are known, and each has a rule and a test since | `real-answers-github-actions.json`, `real-answers-gitlab.json` |
| And after those rules? | 100 more, again two other services, run once: 42 right, 8 false alarms, 45 left to a person, **5 missed**. Fewer slip through, and more are left open. None of the 59 answers that the page of their day bears out was called wrong then. Of the 7 that were wrong already it noticed none, and took 5 as right. The two runs are about different services, so this is no measured gain | `real-answers-fly-io.json`, `real-answers-supabase.json` |
| Were the messages from that run fit to send? | **Often not.** A fresh AI reader compared 42 with the pages: 3 stated something the page does not bear out, 13 fit as they were, 13 with small edits, 16 not. 17 of the 42 only confirm an answer and go to nobody. Of the 25 that change one, 4 fit as they were, 8 with small edits, 13 not. Two causes stood out: "out of date" where only a word on the page had changed, and new-account plans told to old customers. Both have a rule since, not yet tested blind | `real-answers-messages.json` |
| Does the whole loop run without an error? | Three times in a row on frozen code, from the first question to the message: no error, 7 people told each time, 9 to 19 minutes. A script played the visitor and the operator. It approved the corrections and, in each loop, accepted one page that the desk had held back because it had changed a lot | `loops.json` |
| Could a general "faithfulness" score do the gate's job? | **Not settled.** We ran `faithfulness` from Future AGI's `agent-learning-kit` on the same 60 answers without its optional language model. It then compares words: it let 15 of 36 false ones pass and refused 12 of 24 true ones. With the model it may do much better, and we have not tried that. Our own metric is the page gate of the row above: it let 12 of the 36 pass at the first run, and 9 after we had seen them | `future-agi-scores.json` |
| And Future AGI's evaluations in its cloud? | **As good as our second model.** The same 60 answers, once each, with the lines our second model gets: `groundedness` stopped 35 of 36 false ones and passed 24 of 24 true ones, `detect_hallucination` the same, `context_adherence` 36 of 36 and 23 of 24 (we counted a score of 0.7 or more as passed). Our second model had 35 of 36 and 23 of 24, our gate 24 of 36 and 17 of 24. One false answer, a date turned around, fooled our second model, `groundedness` and `detect_hallucination`. The gate had refused it. The answers were new to our gate at its first run and are published since. Six of the 180 evaluations gave no result at first and were asked again | `cloud-evals.json` |
| Is it better to go on from a recorded step than to start over? | Going on: 8 of 9 proven. Starting over: 9 of 9. **No difference worth claiming.** We keep it because it also survives a dropped connection | `branching.json` |
| Did anyone go back to these people? | By a generous count the bot corrected 1 of 620 threads, and a person 7 | `went-back.json`, `langchain-went-back.json` |
| Do the traces show anything the desk does not? | Yes. On 3 of 3 code repairs the second model gave no opinion. It used up its reply on thinking, and so did its second try with twice the room. The desk only said that it had not answered. Its thinking is limited since | `traces-no-opinion.json` |
| Do evals on finished work find anything? | Yes. `contains_any` from the same kit showed that 2 of 14 messages of an earlier recording did not say what was not checked. First answers were built without that sentence too, as we then saw in the code. In the present recording 17 of 17 do | `future-agi-scores.json` |
| What does a hostile tester find? | A second AI agent got the code and the job to break it. It proved 12 bugs with scripts. The worst: an answer the second model had objected to was still sent if the agent then stopped. All 12 are fixed and have a test. A later one attacked the rules for confirming an old answer and proved 14 more, such as "100 per hour" passing on a page that says "per 6 hours". 13 are fixed | tests in `test_facts.py`, `test_handover.py`, `test_watch.py`, `test_onboard.py`, `test_still_true.py`, `test_by_hand.py` |
| Should an AI scanner sit in the gate? | We tried one on 84 real repairs. All of its findings were false alarms, for example `asyncio.run` as a shell command. **Not used** | in this table only |

The held-back runs were made on earlier versions of the code, once each, after freezing it. Seven of the 13 answers share a thread with an answer we had used while building.

## Future AGI's cloud

With both keys set, every trace goes to the project `putright` in the dashboard, and `uv run python scripts/future_agi_setup.py` makes what scores it there. A finished correction and every first answer from a page carry their question, answer, lines and context as plain attributes, and the task reads those.

- `numbers on the page` is ours, in plain code: is every number that the answer writes in digits in the lines it names? It compares bare numbers, not units, rates or plans. The gate on this computer does that, so this score mostly repeats what is known already.
- `groundedness` is Future AGI's own, judged by its model `turing_flash`. The desk asks for it too, when a correction is finished. If the cloud does not answer within 30 seconds, there is no score, and the correction is not held up.
- Neither decides anything. A person who approves sees them next to the proof.

**What leaves your computer:** questions, old answers, code, new messages, the prompts of the models and their replies, as they are. The column `person` of your file is not sent, but a name inside a question is. Traces are kept for 14 days on the free plan, and it allows 300 of these evaluations an hour.

Two things that cost us time. A task takes the filter in the form the dashboard saves; with the documented `span_attributes_filters` ours failed without a reason. And scores that we sent along with a span stand under "Events", not under "Evals".

## TrajectDB

With `--trajectdb http://127.0.0.1:4318` every agent run is also kept in [TrajectDB](https://github.com/future-agi/trajectdb), step by step. Two things use it. A repair that a person sends back can go on from the step before the code was written, and a run whose connection dropped goes on from its last turn. `uv run putright runs` asks it what all runs say together, for example how many were refused first and proven later. Without it, everything works as before. To start it (Docker, for this computer only):

```bash
docker build -t putright-trajectdb trajectdb
docker run -d -p 127.0.0.1:4318:4318 -v putright-trajectdb:/data putright-trajectdb serve --data /data --bind 0.0.0.0:4318 --allow-insecure-bind
```
