# Build log

What we tried, what a test or a trace showed, and what we changed because of it. Times are India time.

The first ten commits were condensed from a longer local history on 24 December, so what is told of 22 and 23 December cannot be followed commit by commit. Since then every step is a commit of its own. Where a number stands here, its file is in [the benchmarks](benchmarks.md) or beside it. Where we kept no file, we say so and give no number.

## 22 December · Is there a problem at all?

Before writing any product code we read answers that a real support bot had given about LlamaIndex. Some imported names that the release of their day did not contain. Others broke with a later release. We counted this properly the next day: 271 of 1,179 past answers were broken by a later release, and the bot had corrected itself in 1 of the 228 threads. [`went-back.json`](../evidence/went-back.json)

We also gave a strong model whole chat logs and asked it to find the outdated answers. It did that well (no file kept). So "smarter than a strong model" was never the point. What was missing is a memory of what was said, a check that repeats itself, and somebody who writes to the person.

## 23 December · Code first, then pages

- **00:00 to 01:52.** The sealed lab, repair by lookup, the agent with its gate, the ledger and the desk. The code was frozen, and then the held-back answers were run once.
- **02:27.** The gate and the second model had passed the first 17 repairs for LangChain. The agent that was building Putright read them, and some were not fit to send. One kept the name of a class but sent its calls to another company. The gate got rules against test words, pretend classes and rerouted clients.
- **05:50.** A security review proved that one visitor's answer could stop every later re-test. Mended, with tests.
- **06:17.** The traces, which Future AGI's tracer had written to a file on our computer, showed why the second model had given no opinion on 3 code repairs that ran together: it had spent its whole reply on thinking. The desk had only said that it did not answer. Its thinking is limited since, and it gave an opinion each time in the traces that we kept. [`traces-no-opinion.json`](../evidence/traces-no-opinion.json)
- **08:00.** Answers without code, with the published page as the source. An hour later: an answer nobody can repair is taken back in fixed words.
- **10:40.** Our comparison with Future AGI's `faithfulness` had run without its language model. We withdrew it.
- **11:35.** The first run on 80 real public answers: 4 right, 6 false alarms and 70 not settled. We had demanded that the page bear out every sentence, and real answers mix facts with advice. Reading was rebuilt to take out only what a page can settle.
- **13:34.** The second run, 100 answers that nobody had opened: 55 right, 4 false alarms, 26 left to a person, and 15 outdated answers missed. A missed one is the worst outcome, because nobody hears of it. Each cause got a rule.
- **15:30.** The third run, 100 answers about two services we had never tuned for: 42 right, 5 missed, 8 false alarms, 45 left open. Another reader found 3 untrue statements in the 42 letters. This is still our weakest result.

## 24 December · Audits, Future AGI, publication

- **00:40.** Seven AI auditors read everything, and a second agent tried to refute each finding. The worst was in our own text: "112 of 280 contradict the page" read as "went out of date", though only 68 had been right on their day.
- **04:10.** An AI agent played a stranger who judges a clean clone. It found that our main example was wrong on its own day: the old answer said "40 an hour", and the page said "from 1 March". The rule for that existed and was never asked about old answers. Now it is.
- **05:00 to 06:00.** Library calls below a repaired import are compared with the new release, because on Ragas a correct import had moved the error one line down in 4 of 6 answers.
- **06:06.** First traces in Future AGI's cloud.
- **07:24.** Future AGI's `groundedness` stopped 35 of 36 false answers and passed 24 of 24 true ones, as good as our second model. The one it missed, a date turned round, our plain code had refused. So we use both.
- **08:30.** Code public. The recorded run went online about half an hour later.
- **17:39.** We had AI agents [judge our entry](judge-review.md) as harshly as they could. On that day they gave it 68 of 110, with 89 faults, and a fix for nearly all of them. Most of what follows comes from that list.

## 24 and 25 December · The faults, one by one

- **A silent second model is no longer a yes.** Before, an answer could leave unchecked when the provider was down. Now a page answer goes to a person, and a code repair carries a warning.
- **Future AGI's `groundedness` can stop an answer from a page** before it leaves. Before, its scores changed nothing.
- **Calls count as well as imports.** Our published 235 of 249 repairs included 32 that still had a failing call. The number is now 203.
- **A control group for that check.** Of 97 different calls it refuses, 90 fail with exactly the error it names. Of 726 it accepts, 1 raises an error about the call itself.
- **Questions it cannot answer reach the desk,** with what was read. Customers can object to a correction.
- **Shorter letters:** the old answer, one apology, the new answer, the lines that decide it, and how to reach a person.
- **One decision for everybody who got the same answer.** Before, 200 people meant 200 approvals.
- **It learns from the desk.** What an operator declined or reworded is shown to the agent in the next similar case about a page. A test of 26 December shows that it helps: the first try was what the desk wanted in 17 of 18 cases with an earlier decision in view, and in 11 of 18 without ([section 11](benchmarks.md#11-does-it-learn)).
- **Private data.** E-mail addresses, phone numbers, card and order numbers and keys are hidden from every model and every trace.
- **Two pages that give two figures** stop an answer until a person has seen both lines.
- **The main example corrected a limit that never applied.** Docker announced 40 pulls an hour for free accounts and dropped the limit before it applied. The example now follows Docker's pages through all four versions and says so.
- **The join found faults of its own.** After an outage each waiting answer had become a card that only a person could send back, one by one. Now they wait together, and "Carry on" takes them up.

**The worst fault of all: a false "I found no other figure".** The first full run through four versions of Docker's pages found it, on 25 December at about 01:30. On the pages of 27 March 2025 Docker gave two different limits for the same plan: 200 pulls per 6 hours on one page, and 100 on another. The agent wrote "200 times" instead of "200 pulls", our code did not read that as a limit, and the customer was to hear that the pages give no other figure.

Our own score for answers that are taken back could not see it either: it asks whether the old answer still stands, and not whether the page gives a new one. Since 02:50 the gate reads such phrases, and nobody is told that a page is silent while plain code still finds a figure on it.

**A plan, and then one that counts.** On the morning of 25 December the agent for pages got a plan: it names what its answer has to settle. The AI agent that reviewed this found it mostly decoration, because every point could be "settled" with the same line. Now plain code holds each point against its line, and nothing may be called open before the closest lines were read. [How it works](details.md#the-plan)

**A real case.** The review had said that no bot answer in our study of prices had gone out of date. So we looked at the support bots of three services, by a rule written beforehand. 2 of 56 answers are outdated now, too few for a rate. One price change had left the old figure in 16 threads. [Section 14](benchmarks.md#14-real-answers-of-support-bots)

**The evening of 25 December.** More of the list was mended, part by part, and other AI agents then looked for what was still wrong. Two examples of what they found:

- **Letters into Zendesk.** Our script could post a letter that a person had taken back a moment before, or one whose page had changed while Zendesk asked for a pause. Two computers could open two new tickets for one customer. Now it asks once more after every wait, and a test lets something go wrong before each single request. All of this ran against our own stand-in for Zendesk.
- **The desk.** One click could approve letters that had not been on the screen. Now it approves only those that stood on the card.

The same evening brought the page `/try`, where anybody can write a false answer and our plain code reads it in the browser.

**26 December, 00:37.** The rules were frozen and published (commit `0cf2226`) before the blind sets and the answers of the real bots were run.

**26 December, morning.** The blind sets and the answers of the two real bots were run once each, and the results published as they came. False answers did not get through. Plain code was too strict with true ones, and the letters of the real bots were not good enough: a reader would have sent 3 of 23 unchanged.

**26 December, afternoon.** We gave the project to five AI agents as strict judges, each without the others' notes. They named 14 things to mend, and we mended them. Most of the work went into four: letters that say only what the stored pages show, true answers that the first check refused, two sections of one page that give two figures, and going on alone after a provider was down. Then a second agent attacked each change. It found that the first version of the new rules let through many false sentences that the old rules had stopped (no file kept). We mended the rules, and many of these sentences stand in the tests now.
