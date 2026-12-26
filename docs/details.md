# Details

How each part works, why it works that way, where it stops, and which experiments failed. The numbers and their files are in [the benchmarks](benchmarks.md).

[Weak points](#weak-points) · [The loop](#the-loop) · [The plan](#the-plan) · [Old answers](#old-answers-from-a-file) · [Pages](#reading-pages) · [The gate for pages](#the-gate-for-pages) · [The gate for code](#the-gate-for-code) · [No answer](#when-no-answer-passes-the-checks) · [Who is told](#who-is-told) · [Learning](#what-it-learns-from-the-desk) · [Future AGI](#future-agi) · [Private data](#private-data) · [TrajectDB](#trajectdb) · [Experiments](#experiments-including-the-ones-that-failed) · [Where everything is](#where-everything-is)

Three words come up everywhere. The *desk* is the page where a person decides about each correction. The *ledger* is the SQLite file that keeps every answer, its check and everything that happened to it. A *gate* is plain code that refuses an answer and says why.

## Weak points

1. **Public answers from forums.** Blind, on two services we had never tuned for, 42 of 100 forum answers were handled right and 45 were left open for a person. Of the 42 letters 3 said something untrue, and a reader found 20 misleading. [More](benchmarks.md#3-real-public-answers-the-weakest-result)
2. **Rewriting code after a class was removed.** On a library that was held back until the end, 8 of 24 repairs were fit to send. So take rewritten code as a draft that a person has to read and finish. Nobody gets it before a person has approved it. Moved imports are the strong part. [More](benchmarks.md#7-code-rewritten-by-the-agent)
3. **False statements without a figure.** Plain code compares amounts, plans, days and conditions. "You are entitled to a refund" gets past it beside the line "Refunds are possible within 14 days", and only the second model or Future AGI's check can stop it. Against 78 false answers, most of them of this kind and written by an AI agent that had read the rules, the gate alone stops 40. [More](benchmarks.md#1-false-answers-about-pages)
4. **Answers that were wrong from the start.** Putright is built to find what a change has overtaken. Of 19 public answers that had been wrong on their own day it noticed 1, took 12 for right and left 6 open. [More](benchmarks.md#3-real-public-answers-the-weakest-result)
5. **The page counts as true.** If somebody mistypes a figure on it, a new question gets that figure, unless it is suddenly five times as large or as small. Then a person looks at the page first. That works while the rest of the line stays nearly as it was. If the sentence or the heading of its column was reworded as well, the jump can get through. If only the period changed, such as "per hour" to "per day", we saw it noticed in most sentences and in no table. For past answers the desk marks such a jump. Two figures for the same thing on one page are compared only if their headings are general, such as "Overview" and "Limits". Under other headings either of them passes plain code. And if a page gains a line that contradicts an old answer while the old line still stands, the test takes the answer for right. We saw this on a made-up page.
6. **A refused draft comes back in other words.** The gate tells the agent why it refused, and the second model does not see the refused draft. Of 123 answers in our own runs that passed after a refusal, 10 said something the page does not bear out. 7 of these gave a limit that starts on a later day as if it held already. Their refused drafts had said the same, and the gate had objected to something else. Today it names the later day in all 7. [More](benchmarks.md#4-a-service-it-had-never-seen)
7. **English only.** Another language is noticed, and a person gets the answer or the question.
8. **Not built yet.** Letters go into Zendesk through an example that was never tried on a real account. Other helpdesks get them as a file or through your own code. All operators share one key, and the name they type is noted and not checked. The page for questions is no chat: each question stands alone. For code, the libraries and their first releases are typed into [`libraries.py`](../src/putright/libraries.py). A newer release is noticed only with `--look-every`, and that was tested with a stand-in for the package index and never on a real new release.
9. **Nobody outside the team has used it on their own support answers yet.** All judgements in the benchmarks come from AI agents.

<a id="cost"></a>

**What does an outdated answer cost?** We found no figure, and no company that had to pay because an answer had become outdated later. What is documented comes close to it. The US tax office [keeps old versions](https://www.irs.gov/newsroom/irs-updates-process-for-frequently-asked-questions-on-new-tax-legislation-and-addresses-reliance-concerns) of certain public answers, so that people can find the one they relied on. A US health insurer that wrongly tells a member that a doctor is in its network [may charge them only the in-network share](https://www.law.cornell.edu/uscode/text/42/300gg-115). And a UK bank was told to [pay 200 pounds](https://www.financial-ombudsman.org.uk/decision/DRN-5002175.pdf) for the distress after its website and an adviser had given customers a wrong mortgage figure. The adviser had used information from 2021. The ombudsman found no financial loss. We have not interviewed a buyer yet.

## The loop

1. **Every answer has a check that can be repeated.** For an answer from a page: these lines are on the page. For a past answer with code: these imports exist in this exact release, and the calls that can be read fit it. For a new answer with code: the whole code runs in a sealed container.
2. **A page or a release changes, and every check runs again.** Where the lines are still there word for word, or the imports and calls still fit, no model is asked.
3. **Repair.** If every missing name has one certain new home, the imports are replaced by lookup. The calls below are then compared with the new release. If it refuses one, the answer goes to the agent, also if that call never worked. The agent reads the new pages, or the source of the new release, and drafts an answer. For a page it first makes a plan, see [below](#the-plan).
4. **A gate without a model decides.** It names its reasons, and the agent may try again.
5. **A model from another maker reads what the gate let through.** For an answer from a page it can stop it. It is asked twice, and if it does not reply, a person gets the answer. For code it writes down what a good answer must do before any repair exists, and marks the repair afterwards. Its open points go back to the agent, twice at most. After that a "no" leaves the case to a person, and a smaller objection or a missing reply stands as a warning beside the repair. A new question about code gets an answer once the code has run and this model has read it. If it says nothing twice, the question goes to a person. If it thinks that something is missing, the answer says so.
6. **Future AGI's `groundedness` reads answers from pages as well,** if its keys are set and its limit is not used up. An objection goes back to the agent. If the agent cannot meet it, a person decides. No model in this chain can approve what the gate refused.
7. **Rules decide who hears about it,** with a reason in one sentence. See [Who is told](#who-is-told).
8. **A person decides.** They approve, decline with a reason, change the words, send it back with a note, or write the answer themselves. In the agent's letter they cannot change a number, a quoted line, the quoted old answer or tested code. In an answer of their own they can write anything. If the gate finds something in it that the page does not bear out, they are warned and can send it anyway.
9. **The proof of a correction becomes its new check,** so the next change tests the correction too.

An answer that is still true, only on other lines, closes itself and sends nothing. A person can undo that. Corrections that nobody is told about can be approved together, if nothing about them stands out.

**Why does a correction wait for a person, and a new answer not?** Whoever asks a new question is waiting, and the bot you have answers alone today. A correction says that we were wrong once already, and it goes out in the name of the company.

**Why a gate and two models?** They fail on different things. The gate gives the same verdict every time, names the wrong word and needs no network, and it is weak on sentences without a figure. The models are strong there, and one false answer in our test fooled the second model and `groundedness` alike. The gate had refused it.

### The plan

Before the agent writes about a page, it names one to four points that its answer has to settle, together with its first lookups. For each point the draft has to cite the line that settles it, or say that the pages leave it open. If a draft is refused or a reader objects, it may look things up again, up to four times.

Plain code holds the draft against that list. It sends the draft back once if a point is missing, if a point asks for a number or a day and its line has none, or if a point is called open before the agent has seen the lines closest to it, which it then gets. After that the plan stops nothing, and the desk shows what is still wrong about a point. The agent can change its list when it finds something new, and the desk shows the change and the reason.

If a part of a customer's question stays open, the letter says so in fixed words. It is a list to be held to, and not a plan of steps. We have not measured whether it makes the answers better.

The agent that repairs code has no such list of its own. There the second model writes down beforehand what a good answer must do, as in step 5.

## Old answers from a file

It reads a CSV, a JSON file, the full JSON export of Zendesk, GitHub issues, or the folder of a Slack channel. Other column names, separators and forms of dates work. We built the readers for Zendesk, GitHub and Slack from the public descriptions of their formats and tested them on files we wrote ourselves, never on a real export. Zendesk leaves the tickets of its own AI agents out of that export, so the answers of that bot need a CSV or JSON file, or [the example that reads the tickets one by one](#letters-into-zendesk).

Real answers mix a fact with advice, so each is read in two steps on the page of its own day.

1. **As a whole.** The second model points at the lines the answer stands on. The gate looks for every number, unit, name and day of the answer in them.
2. **In parts, if that fails.** The model copies out only the facts that the page speaks of, word for word, and code checks that the words are the answer's. What the page does not speak of is listed as not checked, and the letter says so.

**Wrong from the start** is a hard thing to say to a customer, so it needs more. The reading in parts must find a line that gives another figure for the same thing. The reading as a whole is never enough: "Wait 15 seconds" beside a limit of 30 seconds is advice and no mistake. And if the page of today bears the answer out, it does not count as wrong.

**Not settled** is a result of its own. The answer goes to a person, and it is read again as soon as a new version of the pages has a line close to it.

**Older than the first copy.** An answer from before the first copy of a page is read against that copy, because there is nothing earlier to hold it to. If it does not fit, the letter says that it does not match the page, and not that it was wrong when it was given. If an older copy did give the default that was told, the letter calls it out of date.

The same answer to the same question, both in the same words, is read once, repaired once and shown once. One decision counts for all of them, and a letter to one of them names their own day.

## Reading pages

A page is cut into statements: a group of sentences, a bullet with its heading, or a table row with its column names. A condition above a list belongs to every item of the list. Price cards become one line per plan, and struck-out prices are marked as such.

`--look-every 6` reads the live pages every six hours. An outage must never look like a change:

- A page that is down keeps its last copy, and letters name the day of that copy.
- A page that comes back with only half of its statements, with less than half of its amounts, or with less than a tenth of the old statements waits for a person.
- A PDF, an error page, a sign-in page or a page that only scripts can fill is refused with a sentence that says what to do.

For a library the same option asks the public package index for a newer finished release ([`releases.py`](../src/putright/releases.py)). The program uses it once the sealed lab can run it. The desk goes straight to the newest release, and passes over the ones between, also those typed into `libraries.py`.

**If two pages disagree,** the gate notices that another line gives a different amount for the same plan and the same thing. The agent gets one more look, in case that figure is about something else. If the two still disagree, nobody gets an answer until a person has seen both lines. The rule misses the same thing in other words, such as "allows 25 seats" beside "a workspace holds up to 40 seats". Within one page it compares two sections only if their headings are general, such as "Overview" and "Limits". Sections about two things, and figures for two periods, count as two limits. Now and then it holds back a true answer. And it can only see pages that it was given: on 24 December 2026 Docker's documentation gave a free account 200 pulls per 6 hours and its [pricing page](https://www.docker.com/pricing/) 100 an hour, and our recorded run reads the documentation alone.

**A new service** is set up with `uv run putright new`. It reads the live pages, and a model proposes the names of the plans and what the limits count. Names that are not on the pages are thrown away. Other words that the model proposes for the same thing are kept, so a person has to read them once in `service.json`. The field `letters` in that file holds a greeting and a signature for every correction about a page. Both may stay empty, and a letter that a person at the desk writes gets neither. Nothing in the code belongs to one company.

## The gate for pages

It takes an answer apart, clause by clause.

- Each amount needs a line about the same plan, in the same unit, at the same rate, under the same condition.
- A date must be the date of the same event. An amount that holds only from a later day has to name that day.
- "Not" may not turn a line round, and a denial needs a line that denies it.
- A promise, such as "we will call you", needs a line that speaks of it.
- An answer may not ask the customer for a password or a code, and may not hold an address that is not on the page.

[The rules of the two gates, with examples of what they stop and what they let through](gate.md)

The sentence "What changed: the page said 100 pulls per hour. It now says 200 pulls per 6 hours." is written by code from the two versions of the page wherever the two figures belong together. Elsewhere the agent writes it, and it passes the same gate. A letter leaves it out if the old answer and the new one say it already. It also leaves it out if the stored pages do not show the change: what the sentence says of before has to stand on the page of the day of the old answer and on no page today, and what it says of now on a page of today.

**What a letter quotes.** Of the old answer it quotes only the passages that the pages of today do not bear out, and " … " stands between two that were apart. A quotation keeps a "not" that stands before it in the same clause, and it does not break off inside a figure. Of the page it shows the line that holds the new figure. If the old answer also said that there is a way to another plan, or that there is none, and a page says otherwise today, the same letter puts that right. A row of a table is quoted by its cells: `SERVER_WORKER_AMOUNT: default 1`. Plain code compares these passages, so it sees figures, days, plans and denials, and not every change in meaning.

**Settings are compared by name.** Pages of settings give a number in one cell and its unit in another, or nowhere. So code reads the name of the setting, its default on the older pages and its default today:

- A default that still stands is not called out of date because another cell of its row changed.
- For one that is another today, code writes the sentence itself: "The page gave 1200 as the default of WORKFLOW_MAX_EXECUTION_TIME. It now gives 3600."
- A rule that once held for everybody and today stands only behind "For sync workers, ..." counts as out of date, unless the old answer said so.
- An answer about a default is not taken back while a page gives a default for that setting, the same or another one, even if the agent found nothing to say. A person gets it.
- If the old answer names a setting, a command or a plan that a page calls replaced or no longer read, the new answer has to say so. If it does not, no letter is written, and a person gets the case with that reason.
- If no page names it any more, the letter says just that: "The pages no longer name ...". This does not prove that the setting is gone.

## The gate for code

Running without an error proves little, because a model that wants to pass can write code that cannot fail. So the gate refuses names and arguments that do not exist, a faked library, hidden errors, lines that never ran, checks that hold whatever happens, test text left in the code, made-up keys, and results that the code wrote itself. It also refuses code that shows a key, deletes more than was asked for, or sends data to an address nobody named.

Code from models and from the internet runs only in a container with no network, no keys, a read-only disk, an unprivileged user, and limits on memory, processors and time. Calls to a model reach a stand-in inside the container.

**What a proof means.** The code runs on this release and is wired up. It says nothing about how good a real model's reply would be. No customer reads the word "proven": the letter says whether the code ran, or only its imports and calls were compared.

## When no answer passes the checks

- **The page has fallen silent.** The old answer is taken back, in words no model wrote. Plain code must agree that no page gives another figure for the same thing. The letter says that the page once said so only if it did. The customer stays on a list on the desk until they have a better answer.
- **Two pages disagree, a check still objects, or the second model gave no reply.** A person decides. Nobody is told anything until then.
- **A new question cannot be answered.** The visitor reads why, in a fixed sentence. The question goes to the desk with what was read, and the reply reaches the visitor on the same page. A question about something else goes to nobody.
- **A figure on the page is suddenly five times as large or as small.** A new question about it waits until a person says that the page is right.
- **The model or the lab is down.** The answers wait, and the log says when the program tries again by itself: after 5, 15 and 60 minutes, at most three times for each version of the pages or the library. After that it waits for "Carry on" or a restart. It takes up only what the outage stopped, never what waits for a person. Without a model key it tries nothing.
- **One change breaks very many answers.** The agent works on the first 200 different answers of a version, visitors who are here now first. Then the desk asks whether to carry on with the next 200, and only that button lets it go on, not a restart. The same answer to many people counts once. A repair by lookup, a report from a visitor and a correction that you send back are not counted. `PUTRIGHT_MOST_REPAIRS` sets another number.

A customer can object to a correction. The objection lands on the desk beside the letter.

## Who is told

An open conversation leads to a letter, and so does an answer of the last 30 days, or of the last 180 if the change is about money or a figure went down. Both are settings. If nobody knows whether the conversation is open, only the age counts. A person at the desk can decide otherwise before the approval. The days count from the first answer and not from our last letter: somebody whose correction goes out of date as well hears of it only if one of these holds. An older answer is corrected quietly, so that a connected bot stops repeating it. One exception: if a letter took an answer back and had no better one, the person hears the better one as soon as there is one, however long ago they asked. An answer that only named a day which has passed is taken back without a letter.

Nobody is told either if the change does not matter to them. Code looks first. There is nothing to tell if all that was checked in the old answer still stands on the pages and neither the new answer nor the sentence of the page says anything new about it: no figure, no day, no plan and no other word that the older pages did not have. "$20 per seat per month" in place of "$20 per month" has such a word, so it goes on to the second model. The change matters if the page gives another figure or day for the same thing, if the new answer has lost an amount or no longer speaks of refunds, costs or deleted data, or if it names only plans that the old one did not name. Everything else is left to the second model, also a plan that is dropped while another one stays. Without a reply from it the person is told.

What would have happened if each of these releases had come out with Putright in use:

| Release | Broken answers | Would be told | Corrected quietly |
|---|---:|---:|---:|
| LlamaIndex 0.10.1 | 203 | 62 answers, 44 people | 141 |
| LlamaIndex 0.11.0 | 23 | 13 answers, 10 people | 10 |
| Ragas 0.2.0 | 59 | 46 answers, 22 people | 13 |
| LangChain 1.0.0, and LlamaIndex 0.12.52, 0.13.0 and 0.14.26 | 507 | 0 | 507 |

This assumes that every repair passes, so the real numbers would be lower. We think few letters are right: a thread that was closed two years ago does not need a new message. People in the public history are never contacted. `scripts/size_contacts.py` repeats the count, from the files [`replay-0.10.1.json`](../evidence/replay-0.10.1.json), [`replay-0.11.0.json`](../evidence/replay-0.11.0.json), [`ragas-0.2.0.json`](../evidence/ragas-0.2.0.json) and the others of that kind.

**Putright sends nothing by itself.** A bot takes along what was approved (`GET /api/corrections`) and asks once more just before sending (`POST /api/sent`), so a letter that was overtaken in the meantime, or that somebody else has claimed, stays unsent. The desk also gives the letters as a CSV file. Downloading it claims nothing. Whoever has sent the letters in it says so on the desk, and then no bot gets them.

### Letters into Zendesk

`examples/zendesk.py` connects Zendesk in both directions. `--take 2026-01-01` hands the first answer on every ticket that changed since that day to Putright. Without an option it shows the letters it would post, and posts nothing. `--send` posts each approved letter as a public reply on its ticket.

Nobody gets a letter twice. Each reply carries a mark that only your own people see, and the ticket is searched for it before anything is posted. A run that was stopped in the middle is picked up by the next one. We tested that by ending the program at the worst moment.

Some letters it leaves for you, and it says why:

- **The ticket is closed.** Zendesk takes no reply on it. As delivered, it closes a ticket four days after it was solved. `--follow-up` opens a new ticket for the same customer instead. When a conversation is over, only an answer of the last 30 days gets a letter at all, or of the last 180 if the change is about money or a figure went down. So this does not concern every old ticket.
- **An AI agent of Zendesk still holds the ticket.** It takes no public reply until a person takes over.
- **It was a chat.** Zendesk's documents do not say whether a reply that comes through this interface reaches the person there.
- **The ticket belongs to somebody else** than the letter. The person has to be known by the number or the e-mail address that Zendesk has for them.
- **The letter is longer than Zendesk takes.** It would cut it at 64 kB and not say so.

It needs an OAuth client. Zendesk has made no new API tokens since 27 October 2026 and switches the old ones off on 30 April 2027.

We had no Zendesk account. It was tested against a small stand-in that we wrote after Zendesk's public documents. Try it in a sandbox first, with a ledger of its own. Let one computer send.

Zendesk's JSON export leaves out the tickets of its own AI agents, the comments of a ticket of more than 1 MB, and is not offered on the Team plan. Its CSV export holds no comments at all. The script reads the tickets one by one instead and asks for those of AI agents too. Of a chat with an AI agent the words may stand elsewhere. Then the ticket is counted as left out.

## What it learns from the desk

When an operator declines a repair, changes its words, sends it back, calls an answer wrong or writes one themselves, that is kept. For answers from pages, the two closest earlier decisions are shown to the agent the next time a similar answer breaks or a similar question comes. The agent that repairs code does not get them. The operator can see and delete each of them.

They say how to answer. They are no source for a fact: the gate checks the next answer as strictly as before, so a wrong figure in a decision does not reach a customer unless the page has it too.

**New questions start from old answers.** For a question about code, the agent gets the code of up to two stored answers to similar questions that still work on this release, with the note whether it ran or only its imports were checked. For a question about a page, it is told on which lines up to two corrected answers to similar questions stand, if a person had approved them. In both cases it does not see what the other person had asked.

**Does it help?** In a test with 18 cases the agent's first try was what the desk wanted in 17 with an earlier decision in view, and in 11 without. In 4 more cases the decision held a wrong figure, and it was never taken over. [Every case](benchmarks.md#11-does-it-learn)

## Future AGI

With both keys set, every run goes to the project `putright` in the dashboard. Without them the same spans stand in a file on your computer.

- **Before an answer from a page leaves,** `groundedness` reads it with the same lines our second model gets. A score below 0.7 sends it back to the agent with the reason. If the cloud gives no verdict within 20 seconds, the desk says that Future AGI had no part in this answer, and the answer is not held up. An objection to an earlier try stands until there is a new verdict.
- **After a repair** its scores stand on the desk and in the trace, each under the name of who judged it. They are never added up. `rightly_taken_back` holds an answer that was withdrawn against the page of today.
- **In the dashboard** `scripts/future_agi_setup.py` makes two evaluations and a task that runs them on new traces: `groundedness`, and our own check in plain code that compares every amount with its unit, period and plan.
- **Limits.** The free plan keeps traces for 14 days and allows 300 evaluations an hour. Its free credits are limited as well. Ours, 2,000 of them, ran out on 26 December after three days of tests. Then its check says nothing, the desk shows that, and plain code, the second model and the person go on without it. `scripts/send_again.py` sends a recorded run once more, marked as a copy.

Code repairs do not go through `groundedness`, because no line of a page says whether code is right.

**What we use, and what not.** The kit is `agent-learning-kit`, because the older `ai-evaluation` was retired on 12 December 2026. It is an optional install, and the tests that need it are skipped without it. We chose Pydantic AI for the agent, because it is Python like the rest of the program and holds the tools and the replies of a model to fixed types. Agents for Omega, Future AGI's own framework, are written in TypeScript. We have not compared the two.

Two things that cost us time. A task takes the filter in the form the dashboard saves; with the documented `span_attributes_filters` ours failed without a reason. And scores that we sent along with a span stood under "Events", not under "Evals".

## Private data

Before a question or an answer goes to a model, to Future AGI or into a trace, e-mail addresses, phone numbers, card and account numbers, the numbers of orders, invoices and tickets, and keys are replaced by words such as [email]. The letter to the person holds the real value again. Lines of the public pages are sent as they are, because everybody can read them. The same number in a customer's question is still hidden.

**Names, streets and illnesses are not hidden.** The mask knows the form of a value and not its meaning. So a short number that stands alone, without a word such as "order" before it, stays as well, and so does one after "ID" alone, as in "my ID is 482913". Small and round numbers stay even behind such a word, as in "order 404" or "order 4800", because they are more often a limit. After "order number" or "order #" they are hidden.

Set `PUTRIGHT_KEEP_DAYS=90` and Putright deletes answers that are closed and older than 90 days, with their corrections, letters, questions and agent runs on this computer. Without it, answers are kept for ever.

`uv run putright forget PERSON` deletes everything about one person from the ledger, also what the desk said about them, and names what it cannot reach: your own file, your bot, and what model providers and dashboards hold of earlier runs. The server has to be stopped first.

## TrajectDB

With `--trajectdb http://127.0.0.1:4318` every agent run is also kept in [TrajectDB](https://github.com/future-agi/trajectdb), step by step. A code repair that a person sends back can go on from the step before the code was written, and a run whose connection dropped goes on from its last turn. `uv run putright runs` asks it what all runs say together. Without it, or while it is down, everything works, and a repair that is sent back starts over.

```bash
docker build -t putright-trajectdb trajectdb
docker run -d -p 127.0.0.1:4318:4318 -v putright-trajectdb:/data putright-trajectdb serve --data /data --bind 0.0.0.0:4318 --allow-insecure-bind
```

## Experiments, including the ones that failed

The benchmarks hold the full numbers. These are the questions whose answer changed the product, or that we dropped.

| Question | What happened | File |
|---|---|---|
| Is a passed gate enough? | **No.** The first 17 repairs the agent made for LangChain had all passed. The agent that built Putright read them, and some were unfit to send, with test text or pretend parts in them. The gate has refused those kinds since | The runs: [first](../evidence/live-run-langchain-1.0.0-first.json), [second](../evidence/live-run-langchain-1.0.0.json). The verdicts were not kept |
| Can it read real answers? First try | **No.** Of 80 it got 4 right, raised 6 false alarms and left 70 open. We had demanded that the page bear out the whole answer, and a search for words lost the line with the number. Lines that give the same amount come first since | [Cloudflare](../evidence/real-answers.json) |
| And after that? | 100 others, blind: 55 right, 4 false alarms, 26 to a person, **15 missed**. Each cause got a rule | [GitHub](../evidence/real-answers-github-actions.json), [GitLab](../evidence/real-answers-gitlab.json) |
| And after those rules? | 100 more, blind: 42 right, 8 false alarms, 45 open, 5 missed. These are other services again, so we cannot call it a gain | [Fly.io](../evidence/real-answers-fly-io.json), [Supabase](../evidence/real-answers-supabase.json) |
| Is a new import enough? | **Not always.** For 4 of 6 answers on Ragas the new import only moved the error one line down. Calls are compared since | [calls-compared](../evidence/calls-compared.json) |
| Did we count that right? | **Not at first.** We had counted calls to functions that take any argument as fitting, although nothing can be compared there. They count as "could not be asked" now: 335 of 1,567 | the same |
| Does it give up too soon on code? | **Yes.** On Ragas it gave up on 29 of 53. For 28 of them AI readers found a way in the source. Nobody ran those | [repairs-ragas](../evidence/repairs-ragas-0.2.0.json) |
| Can the second model judge code? | **Not alone.** Shown 16 repairs from our own building phase beside somebody else's question, it refused 14. But it had said "yes" to 6 of the 7 unfit repairs on Ragas. It answers eight closed questions since. On a blind set of 60 new repairs it then stopped 34, 34 and 35 of 36 unfit ones, and 5, 2 and 2 of 24 good ones too | [second-model-check](../evidence/second-model-check.json), [repairs-ragas](../evidence/repairs-ragas-0.2.0.json), [the blind set](../evidence/blind-attacks-2026-12-26-2.json) |
| Does the agent beat its own model on code? | 12 of 13 passed the gate, against 10 of 13 for the same model with one try and no tools. **Too few to call it a lead**, and 9 of the 13 are not independent of the answers we had used while building | [repairs-0.13.0](../evidence/repairs-0.13.0-locked.json) |
| Is going on from a recorded step better than starting over? | **No difference worth claiming.** 8 of 9 against 9 of 9. We keep it because it survives a dropped connection | [branching](../evidence/branching.json) |
| Can Future AGI's `faithfulness` do the gate's job? | **Not settled.** Our first comparison is withdrawn: the kit had run without its language model and only compared words. In that mode it let 15 of 36 false answers pass | [future-agi-scores](../evidence/future-agi-scores.json) |
| Do evaluations of finished work find anything? | **Yes.** `contains_any` from Future AGI's kit showed that 2 of 14 letters did not say what was not checked | the same |
| Do traces show what the desk does not? | **Yes.** On 3 code repairs that ran together the second model gave no opinion, because it spent its whole reply on thinking. A fourth, 39 minutes earlier, had got one after 5,959 tokens of thinking. We saw it in the file that Future AGI's tracer writes on our computer. Since then its thinking is limited, and it gets a second try with more room ([`_ask` in review.py](../src/putright/review.py)). In the traces we kept from after the change it gave an opinion 78 of 78 times, with 887 tokens of thinking at most | [traces](../evidence/traces-no-opinion.json) |
| Do real support bots give answers that a page overtakes? | **Yes, and we cannot say how often.** Of 56 answers by two public bots on three services about a price, limit or default, 2 are outdated now, too few for a rate and from three services only. One change that we knew of had left 16 outdated threads behind | [real-bot-answers](../evidence/real-bot-answers.json) |
| A rule against false claims that something "is gone"? | **Dropped.** Nearly all of its alarms were wrong | none kept |
| An AI scanner for risky code in the gate? | **Dropped.** It took `asyncio.run` for a shell command and `"".join` for a file path. We saw no true finding | none kept |
| What do hostile testers find? | Faults every time, also in the mending of earlier faults. The harsh round of 24 December is public, with 89 faults and what each would cost to fix. Five more judges named 14 things on 26 December, see [the build log](build-log.md) | [the review](judge-review.md) |
| What did the first run through four versions of a page find? | The worst fault of all: a false "I found no other figure" | [the story](build-log.md#24-and-25-december--the-faults-one-by-one) |

Commit numbers from before 24 December, such as `1a56e3d`, come from our local history. It was condensed into the first ten commits of this repository, so they cannot be looked up here.

<a id="what-is-where"></a>

## Where everything is

| Path | What it holds |
|---|---|
| [`engine.py`](../src/putright/engine.py), [`work.py`](../src/putright/work.py) | The loop, and what runs in the background |
| [`questions.py`](../src/putright/questions.py), [`by_person.py`](../src/putright/by_person.py) | A visitor's question, and what a person at the desk writes |
| [`fact_gate.py`](../src/putright/fact_gate.py), [`plan.py`](../src/putright/plan.py) | The gate for answers from pages, and the points a draft has to settle. No model |
| [`facts.py`](../src/putright/facts.py), [`repair.py`](../src/putright/repair.py) | The two agents, for pages and for code |
| [`proof.py`](../src/putright/proof.py), [`calls.py`](../src/putright/calls.py), [`claims.py`](../src/putright/claims.py), [`harm.py`](../src/putright/harm.py), [`wording.py`](../src/putright/wording.py) | The gate for code and for the words around it. No model |
| [`moves.py`](../src/putright/moves.py), [`rewrite.py`](../src/putright/rewrite.py) | Repair by lookup. No model |
| [`review.py`](../src/putright/review.py), [`cloud.py`](../src/putright/cloud.py), [`evals.py`](../src/putright/evals.py) | The second model for code, Future AGI's check, and the scores |
| [`steered.py`](../src/putright/steered.py), [`language.py`](../src/putright/language.py), [`mask.py`](../src/putright/mask.py) | Attempts to steer it, other languages, private data |
| [`decide.py`](../src/putright/decide.py), [`levels.py`](../src/putright/levels.py) | Who is told, and what needs a closer look |
| [`letters.py`](../src/putright/letters.py), [`then_and_now.py`](../src/putright/then_and_now.py), [`message.py`](../src/putright/message.py), [`explain.py`](../src/putright/explain.py), [`edited.py`](../src/putright/edited.py) | The words of a letter about a page and about code, and what a person may change in it |
| [`lessons.py`](../src/putright/lessons.py), [`twins.py`](../src/putright/twins.py) | Earlier decisions, and the same answer given to many |
| [`pages.py`](../src/putright/pages.py), [`webpage.py`](../src/putright/webpage.py), [`amounts.py`](../src/putright/amounts.py), [`watch.py`](../src/putright/watch.py) | Reading pages and noticing changes |
| [`onboard.py`](../src/putright/onboard.py), [`libraries.py`](../src/putright/libraries.py), [`releases.py`](../src/putright/releases.py) | Setting up a new service, the libraries that are built in, and newer releases of them |
| [`imports.py`](../src/putright/imports.py), [`tie.py`](../src/putright/tie.py) | Past answers in, and the lines each one stands on |
| [`outbox.py`](../src/putright/outbox.py), [`routes_bot.py`](../src/putright/routes_bot.py), [`webhook.py`](../src/putright/webhook.py) | Approved corrections out, the addresses for a bot, and a call when somebody should look at the desk |
| [`lab.py`](../src/putright/lab.py), [`rehearse.py`](../src/putright/rehearse.py) | The sealed container, and a second run with a real model's replies fetched outside it |
| [`replay.py`](../src/putright/replay.py) | Moves a whole history from one release to the next and counts what breaks |
| [`store.py`](../src/putright/store.py), [`forget.py`](../src/putright/forget.py), [`keep.py`](../src/putright/keep.py) | The ledger, deleting one person from it, and deleting what is too old |
| [`cli.py`](../src/putright/cli.py), [`settings.py`](../src/putright/settings.py), [`pace.py`](../src/putright/pace.py) | The commands, the model provider, and keeping to its limits |
| [`tracing.py`](../src/putright/tracing.py), [`runs.py`](../src/putright/runs.py), [`version.py`](../src/putright/version.py) | The traces, TrajectDB, and which rules made a trace |
| [`web.py`](../src/putright/web.py), [`routes_visitor.py`](../src/putright/routes_visitor.py), [`routes_desk.py`](../src/putright/routes_desk.py), [`pages/`](../src/putright/pages/) | The website: plain HTML, CSS and JavaScript |
| [`story.py`](../src/putright/story.py), [`site.py`](../src/putright/site.py), [`plain.py`](../src/putright/plain.py) | The recorded run, as plain files |
| [`evidence/`](../evidence/), [`data/`](../data/README.md), [`scripts/`](../scripts/) | Results, inputs with their sources and licences, and what measures them |
