# Putright, judged harshly

What we found that would cost this entry marks at Future AGI Hacks. Nine points about unpublished material are left out. It looks only for faults, so it is not a balanced review.

**Reviewed:** commit `f7d5972` and [putright.vercel.app](https://putright.vercel.app), on 24 December 2026. Line numbers refer to that commit.

**Who judged:** AI agents, no people. Ten took one angle each. Ten others tried to refute them. An eleventh pair looked for what the first ten had missed. Of 248 raw findings the sceptics confirmed 124, corrected 123 and refuted 1. Duplicates are merged here, and wrong numbers are replaced by the corrected ones.

**What nobody could test:** no model key was used. Nobody saw the live agent run, and every attack below ran against the plain-code gate alone unless it says otherwise. The product as a whole would stop more of them.

**Contents:** [Score](#score) · [What costs most](#what-costs-most) · [Real problem](#1-real-problem-real-value-15-of-25) · [Works live](#2-works-live-14-of-25) · [Doesn't hallucinate](#3-doesnt-hallucinate-17-of-25) · [Agent design](#4-agent-design-16-of-25) · [Future AGI bonus](#5-future-agi-bonus-6-of-10) · [Submission and repository](#6-submission-and-repository) · [Site and letters](#7-the-site-and-the-letters-read-closely) · [What held up](#what-held-up)

**Words used here.** The *gate* is the plain-code check. The *second model* is the AI that may object. *Lookup* is the repair of moved imports without AI. *Quiet* means that the stored answer changes and nobody is messaged. The *desk* is the page where a person approves corrections, and *Home* is the site's start page. *visitor-01* to *visitor-24* are the invented people of the recorded run. The *lab* is the sealed container in which code is run. *Held back* means that nobody looked at those cases before the one run that counts. The *guide*, with its *checklist* and *score sheet*, is the event's guide for participants.

## Score

**68 of 110 as it stands.** This is an opinion, not a forecast.

| Line of the score sheet | Score | Range among the judges | Main reason for the loss |
|---|---:|---:|---|
| Real problem, real value | **15** / 25 | 14 to 18 | No user is named. The largest number is a case where the product would message nobody |
| Works live | **14** / 25 | 13 to 18 | No video, and nothing public runs. The link is a recording |
| Doesn't hallucinate | **17** / 25 | 14 to 20 | Strong design, but it fails open, and the README leaves out the worst results |
| Agent design | **16** / 25 | 14 to 18 | It does not learn, and the case on show took one step |
| Future AGI bonus | **6** / 10 | 4 to 7 | Real use, hardly visible. Most of the "evals" are our own checks |

"Costs" below means marks out of 110, as estimated after the sceptics' check. The findings overlap, so the costs do not add up to the 42 marks lost.

## What costs most

| # | Fault | Costs | Work to fix |
|---|---|---:|---|
| [L1](#l1) | There is no demo video | 5 | a day |
| [L2](#l2) | A judge can watch the agent work nowhere without a model key | 3 | a day |
| [P1](#p1) | Quiet corrections never reach the customer's bot, though the README says they do | 3 | hours |
| [H1](#h1) | The README leaves out the worst blind results | 3 | minutes |
| [P2](#p2) | No talk with anybody who has the problem is reported | 2.5 | only the owner |
| [H2](#h2) | Rewritten code: 23 of 82 repairs were fit to send | 2.5 | a day |
| [H3](#h3) | If the second model is silent, answers go out with only the plain-code check, and without a warning | 2 | hours |
| [P3](#p3) | The main example corrects a limit that never applied | 2 | a day |
| [P4](#p4) | "The bot went back to none of them" is unfair to the bot | 2 | minutes |
| [A1](#a1) | How often it works without a human is stated nowhere | 2 | minutes |
| [A2](#a2) | Nothing shows that the agent gets better over time | 2 | a day |
| [A3](#a3) | A question it cannot answer never reaches the operator | 2 | hours |
| [A4](#a4) | One undecided correction blocks the re-test on every newer page | 2 | a day |
| [S1](#s1) | The licence forbids others to run it | 2 | only the owner |
| [L3](#l3) | On ordinary pricing pages the reader drops prices | 2 | a day |
| [P5](#p5) | The same answer to 200 people means 200 repairs and 200 approvals | 2 | a day |
| [H4](#h4) | Nine of nine new bad code repairs passed the gate | 2 | a day |

## 1. Real problem, real value: 15 of 25

*The judge asks: would a real user want this, and is the problem clear?*

<a id="p1"></a>
### P1. Quiet corrections never reach the customer's own bot
**Costs about 3. Hours to fix.** README line 76 says that most corrections are made "quietly, so the bot stops repeating them". For a connected bot that is not true. `GET /api/corrections` and the CSV hand out only corrections marked "tell". After approving all 19 waiting cards of the demo, the bot gets 9 letters (8 new, 1 from an earlier round) and none of the 11 quiet results, 8 of which change or withdraw an answer. By our own count, quiet ones are 658 of 733 broken answers, or 90%. The claim holds only for Putright's own question page, and there only for code (`web.py:395`). `docs/details.md` repeats it on lines 28 and 113. What is stored is also a whole letter, not a clean answer that a bot could reuse.

**Fix:** hand quiet corrections out too, marked "for the bot, do not send", with the question, the old answer and the clean new answer. Show it in `examples/your_bot.py`. Until then, correct the sentence.

<a id="p2"></a>
### P2. Nothing shows that anybody with the problem was asked
**Costs about 2.5. Only the owner can fix it.** No support lead, company, quote or trial is named anywhere. `docs/details.md:26` says "We do not know who still used it, and we do not claim that anyone was harmed." That is honest, and it also means there is no evidence that anybody wants this. The guide's own question for Track 06, "Who is the user, and have you talked to one?", will be asked here too.

**Fix:** talk to five to eight people who run a helpdesk, a docs bot or a developer community. Ask when an old answer last caused trouble and what they did. Publish short quotes by role, including any "no".

<a id="p3"></a>
### P3. The main example corrects a limit that never applied
**Costs about 2. A day to fix.** The start page, the animation, four README pictures, and the link preview all strike out "40 images per hour" and put 200 per 6 hours in its place. The connect page and the example code use the same old figure. Docker announced 40 and never enforced it. [Its post](https://www.docker.com/blog/revisiting-docker-hub-policies-prioritizing-developer-experience/) says: "We did not enforce the Docker Hub rate limit changes previously scheduled for April 1, 2025." The customer's real limit was 200 per 6 hours all along. Our own stored pages show the plan being dropped: 40 on 21 January 2025, 100 on 22 February, 200 per 6 hours on 27 March. Nothing public mentions this. A judge who remembers it will notice.

**Fix:** lead with a value that really applied and then changed. If Docker stays, tell the true story: "Docker announced 40, then dropped the plan. Nobody told the person who had asked."

<a id="p4"></a>
### P4. "The bot went back to none of them" is unfair to the bot
**Costs about 2. Minutes to fix.** The README, the start page and the evidence page present this as neglect. LangChain 1.0.0 came out on 17 October 2025. The newest LangChain issue on which that bot commented was opened on 16 May 2025. It had stopped commenting there, so it could not go back. All 392 threads were already closed. Nothing public says so, and anybody who knows the project can.

**Fix:** drop the line for LangChain, or add that the bot was no longer active. Use LlamaIndex, where it still is.

<a id="p5"></a>
### P5. The same answer to 200 people means 200 repairs and 200 approvals
**Costs about 2. A day to fix.** Support bots give the same answer again and again, and Putright does not group them. In an offline test, 200 people with one identical question and answer led to 200 model readings, 200 waiting repairs with one and the same message, and 200 clicks. The bulk button approved none, because it takes only quiet import repairs (`web.py:797`). One person who asked on five days would get five letters with the same text after the first line.

**Fix:** group by question, answer and lines. Repair once, show one card "goes to 200 people", approve once.

### P6. The largest number is a case where the product does nothing visible
**Costs about 1.5. Hours to fix.** The first result in the README is 462 broken LangChain answers, given to 315 people. Under our own contact rules none of them would be messaged. The answers were 510 to 838 days old, and every thread was closed. The table that says 0 sits in a closed block (README line 244). Line 76 gives only a pooled figure, 75 of 733.

**Fix:** lead with releases where the product acts: LlamaIndex 0.10.1 (203 broken, 62 messages, 44 people) and Ragas 0.2.0 (59 broken, 46 messages, 22 people).

### P7. No bot answer in the study of 280 went out of date
**Costs about 1.5. A day to fix.** The pitch is "the answers your support bot already gave". Of the 68 public answers that were right on their day and are contradicted today, 41 came from staff, 27 from other users and none from a bot. Only 11 of the 280 are by bots. Four of those are contradicted, and all four were wrong from the start. The README gives the 144, 125 and 11 in a closed block, but not the zero.

**Fix:** say it, and collect 30 to 50 real docs-bot answers about prices and limits. Or widen the pitch to answers by people and bots.

### P8. The proof is about code, and the demo is about pages
**Costs about 1.25. A day to fix.** The site proves the problem with broken Python imports and shows the cure on Docker's limits. No repaired code answer can be seen there, and the study of 280 page answers is not on the site at all. In effect the entry is two products, with two gates and two agents. 29 of the 47 evidence files belong to the half that the demo does not show. The guide advises: "Scope small and make it work live."

**Fix:** lead with pages everywhere. Shrink code to one section, "the same loop for code".

### P9. "112 of 280" is one AI agent's opinion, stated as fact
**Costs about 1.25. Hours to fix.** The lead row does not say that an AI agent judged the answers, or that 48 of the 112 are borderline by its own account. Both stand in a closed block. The median age of the 68 that were once right is 42 months, and only 3 are under a year old. That is stated nowhere. Nobody outside can check a single case, because the links and the collection rules are not published.

**Fix:** put "judged by an AI agent, 48 borderline" in the row. Publish the rules and at least ten linked cases that a person has checked.

### P10. Nobody knows who would pay, or what the problem costs
**Costs about 1. Hours to fix.** No public text names a buyer or gives a figure for what an outdated answer costs. Track 01's first question is "what does it cost them today?", and a strict judge asks it in every track.

**Fix:** one paragraph with the buyer, one documented public case with its cost, and the price of a repeat contact.

### P11. It is unclear how often there would be anything to do
**Costs about 1. A day to fix.** No estimate exists for a normal company. Of ten releases tested, seven broke something and three would lead to messages. For pages, the case the product leads with, there is no count at all.

**Fix:** count changes in the stored Docker and Cloudflare versions over a year, and give an estimate with its assumptions.

### P12. All customers in the demo have waited almost two years
**Costs about 1. A day to fix.** All nine letters to people exist only because a made-up column marks those conversations as "still open" after 671 to 699 days. Without that mark the rules would message nobody in this run. The site says that the people are invented, but not that this mark creates the letters.

**Fix:** record a change between two versions a few weeks apart, such as Docker's pages of 22 February and 27 March 2025, with answers from the days before.

### P13. No real case is followed from the break to the letter
**Costs about 1. Hours to fix.** The 24 people, their questions and their old answers are invented by an AI agent. That is disclosed. Real answers appear only as strokes on a chart.

**Fix:** add one real public answer from Ragas or LlamaIndex: the link, the break, the repair, the proof, and the letter, marked "not sent".

### P14. There is no connection to any helpdesk
**Costs about 1. A day to fix.** "It works with the bot you have" means a CSV file or your own code. The connect page says "Export them from your helpdesk as a CSV file". According to Zendesk's help pages, its CSV export leaves out ticket comments, so that advice does not work there as written.

**Fix:** build one real path, for example a Slack channel, GitHub issues in a test repository, or a reader for a helpdesk's JSON export.

### P15. No cost per answer is stated
**Costs about 1. Hours to fix.** The recorded run took 166 model calls and about 642,000 tokens for 24 answers. At the default pace, reading 10,000 answers would take about 15 hours, plus about 5 hours for every 1,000 that break. This is arithmetic from one run. Repairs run three at a time, fixed in `web.py:183`.

**Fix:** a small table with calls, tokens, seconds and price per answer read and per repair.

### P16. Obvious questions are not answered in public
**Costs about 0.75 each. Minutes to fix.**

- **"Why not let the bot read today's page?"** That helps the next person and not the one who already has the wrong answer. The README never says so.
- **"Who else does this?"** At least three public projects have nearly the same idea, and Intercom can message customers affected by an issue. The README names none. A judge who finds one will wonder why.

### P17. Personal data goes out unmasked
**Costs about 0.75. Hours to fix.** Questions and old answers go to the model provider and, with keys set, to Future AGI. The connect page says so for both. The README's warning (line 268) names only Future AGI. The installed tracer has masking switches (`FI_PII_REDACTION`, `FI_HIDE_INPUTS`) that are neither used nor mentioned, and they would not cover our own steps.

**Fix:** mask email addresses, phone, card and order numbers before every model call and trace. Name both receivers in the README.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **LangChain had warned people.** 291 of the 462 answers lose a name from modules that had printed a warning with the new import since version 0.1. Not mentioned | 0.5 | Say it, or lead with page facts, which give no warning |
| **598 is a selected slice:** only answers whose code imports LangChain names. The lead row does not say so | 0.5 | "598 answers with LangChain imports" |
| **Weak stakes.** Three of the nine letters only say that a figure is gone, and four bring good news. None shows a price that rose or an allowance that shrank | 0.5 | Choose cases where silence costs money |
| **Half of the outdated answers stay secret.** 8 of 16 lead to no letter, and the desk has no "tell anyway" | 0.5 | Add that choice, and explain the rule on Home |
| **"Threads the bot went back to": at most 1 of 228.** `evidence/went-back.json` says that the bot commented again in 24 of them. It *corrected* one | 0.5 | Write "corrected" |
| **No command deletes one person's data,** and no text says how long it is kept | 0.25 | A `forget` command and a retention setting |

## 2. Works live: 14 of 25

*The judge asks: does the demo run end to end, on screen, without faked steps?*

<a id="l1"></a>
### L1. There is no demo video
**Costs about 5. A day to fix.** The checklist asks for "A 2–3 minute demo video". Neither the README nor the site links one. The only moving picture is a silent 17-second GIF of the recorded run. The bonus must also be "shown in the demo", so it depends on the same video. The submission form lists both the video and slides as optional, but the guide's checklist asks for the video. Slides are not linked either.

**Fix:** one continuous run with a human voice: the page is read live, answers break, the gate refuses once, a person approves, the customer reads it, the trace opens in Future AGI. Mark every speed-up. Put it on the first screen of the README.

<a id="l2"></a>
### L2. A judge can watch the agent work nowhere
**Costs about 3. A day to fix.** The public link is a set of plain files. A visitor can approve, reword, decline or confirm, but cannot ask a question, change a page or start a check. The local demo refuses the same actions with error 409. Seeing the agent think needs a key from a model provider. `deploy/README.md` says of the live version: "We have not tried it on a host." The form's field for the link reads "If your agent is deployed". It is not.

**Fix:** host the pages version for the judging days with one narrow live action and a spending cap. Fall back to the recording when the cap is reached.

<a id="l3"></a>
### L3. On ordinary pricing pages the reader drops prices
**Costs about 2. A day to fix.** Twelve public pricing pages were read with Putright's own reader on 24 December. On three it lost current prices without a warning: it kept 2 of the 7 amounts on Slack's page, 9 of 15 on Intercom's and 4 of 11 on Zendesk's. On Figma the amounts stayed but the seat type was lost, so the gate alone passes "A full seat on Professional costs $3 per month", where the page says $16. The cause is that short blocks outside a list are dropped (`pages.py:248`). All pages in our measured runs were Markdown documentation. Prices are the first thing a customer would try.

**Fix:** keep every short block that holds an amount, joined with its heading. Print "amounts seen: X, kept: Y", and warn when they differ.

### L4. The recording starts after the work is done
**Costs about 1.75. A day to fix.** The desk opens with 19 finished repairs. The moment the product exists for is never shown: the page changes, answers turn red, the agent searches and is refused. It can only be read afterwards, in folded steps and a log.

**Fix:** a "Play the run" button that replays the stored events at speed, labelled as a replay with the real duration.

### L5. "Live, on Docker's pages of today" starts on a page of January 2025
**Costs about 1.5. Hours to fix.** The README block with that name starts the app on the page of 21 January 2025. Today's page is read only after a press on the desk or with `--look-every`, and the block mentions neither. In all three published live runs the first answer to a free-account question was 40 pulls per hour, while the page of that day said 200 per 6 hours. Minutes later the same visitor read "On 23 December 2026 I gave you an answer that is out of date." The product makes the mistake it then corrects. "Without faked steps" is the rule.

**Fix:** start on today's page and show the change on past answers. If the old start stays, say on screen that it is on purpose.

### L6. The real loop takes 9 to 19 minutes
**Costs about 1.5. Hours to fix.** The three measured runs took 1,145, 556 and 672 seconds. A first question took 48 to 65 seconds. That does not fit a talk, and the README names no shorter path.

**Fix:** a rehearsed small path with one question and two or three past answers, with its measured time in the README.

### L7. The code half cannot be seen working
**Costs about 1.5. A day to fix.** All 22 repairs in the recording are page answers. No moved import, sealed container or code repair can be seen, although code supplies the first number in the README and the largest on the site. A Docker user without a key can see lookup repairs with `putright serve --library langchain --answers ...`. The README does not say so.

**Fix:** record four or five LangChain answers: one by lookup, one by the agent with a refusal, one given up.

### L8. The most interesting buttons are switched off
**Costs about 1.25. Hours to fix.** "Send back with a note", "It is wrong", reading the live pages and asking a question are off in the recording, and the desk says so. For the four hard answers the only choice is to declare them right or leave them. After "It is right" there is no undo, and the case disappears from every list.

**Fix:** record finished results for these actions and play them back. Add undo.

### L9. The word "recording" comes too late
**Costs about 1.25. Minutes to fix.** The README's first link says "Try it in your browser", and only line 83 says that it opens a recorded run. The start page never says it in visible text, while its main button reads "Correct one yourself". The desk does say it at once. A judge who notices late feels misled.

**Fix:** "Click through a recorded run" on both, with the live video beside it.

### L10. The code desk knows three libraries and starts empty
**Costs about 1.25. A day to fix.** Releases are typed into `libraries.py`, and new ones are not noticed. `uv run putright serve --library llama-index`, a README command, starts with 0 past answers on a fresh clone and gives no reason.

**Fix:** load the public histories by default, read releases from PyPI, and state the limit.

### L11. Everything live has been shown with one provider only
**Costs about 1. Hours to fix.** The README says "We use Adaption", without a sign-up link or a price. Another provider needs four lines changed, and no public file shows a run with one.

**Fix:** test one well-known provider end to end, and print its four lines ready to paste.

### L12. "3 of 3 live loops" is one scenario on older code
**Costs about 0.75. Hours to fix.** One script asked the same two fixed questions in each of three runs, on 23 December, on a commit that the public cannot find. The core code has changed by about 1,900 added lines since. The README says "the code was frozen", but not that it was an earlier version.

**Fix:** run it three times on the final commit with different questions, and give the date and commit.

### L13. It accepts files that are no use as a source
**Costs about 0.75. Hours to fix.** `putright new` stored a PDF as one statement that begins `%PDF-1.7`, a login page as two statements, and a cookie banner as the whole page. OpenAI's pricing page gave 4 statements and no dollar figure. No warning appears.

**Fix:** refuse other content types, warn when a page holds no number, and show the first lines for confirmation.

### L14. Two "Repeat it" commands need a key and do not say so
**Costs about 0.75. Minutes to fix.** `measure_pages.py cloudflare-workers` ends in a raw `NoKey` error. `loops.py 3` waits up to ten minutes and then, by its code, writes a failed result over `evidence/loops.json`. `attack_facts.py` prints a second result, "The gate today: 27", which the README does not explain. `score_in_the_cloud.py` also needs `--group evals`, and `future_agi_setup.py` stops with `KeyError: 'FI_API_KEY'`.

**Fix:** mark each command "no key" or "needs a key", check first, and write repeat runs to a new file.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **A README command fails on Windows.** PowerShell does not expand `tests/test_lab*.py`. The two-line command on the connect page uses a backslash | 0.5 | List the four test files as the GitHub workflow does, and print commands on one line |
| **Common file mistakes give raw errors.** A missing file and Excel encodings do. A file with semicolons is told that all three columns are missing. One bad row refuses the whole file | 0.5 | Skip and count bad rows, detect the format |
| **The automatic watch skips its first look** and waits six hours. On Docker's bundled pages the log also says that the pages changed, though nothing was read | 0.5 | Look when the first reading is done |
| **One version a day.** A second change waits until tomorrow, and one dead page blocks the news from all the others | 0.5 | Versions by time and by page |
| **The live steps are missing.** "Live" ends at "It prints the link to the desk." What to press, and how long it takes, stand elsewhere or nowhere | 0.4 | Numbered steps with times |
| **The two bot calls cannot be tried in the demo.** The example stops with error 409 | 0.4 | Give the demo a bot key |
| **A provider limit looks like a hang.** If it lasts, the visitor sees only "Starting" and a counter, for about ten minutes | 0.4 | Say who is waiting for what |
| **The first press brings nothing.** One Docker page is now much shorter, so "Read the live pages" waits for a person | 0.3 | Say in the README and in the talk that "Use what is there now" must be pressed next |
| **At 10,000 broken answers the slowest load of the desk took 44 to 51 seconds** in a stress test (median 2.7). Two programs on one ledger pay the model twice | 0.25 | Add a database index, and let only one program open a ledger |
| **The ready container cannot serve your own service** without a file that the guide does not mention | 0.25 | Make the file optional |
| **Without a key the question page says "Something went wrong on our side",** though the program knows why | 0.2 | Name the missing key |
| **Hints say `putright serve`,** which the shell does not know. It is `uv run putright serve` | 0.15 | Correct the hints |

## 3. Doesn't hallucinate: 17 of 25

*The judge asks: how does the agent avoid, catch or flag its own mistakes?*

<a id="h1"></a>
### H1. The README leaves out the worst blind results
**Costs about 3. Minutes to fix.** It leads with 36 of 36, 235 of 249, 90 of 91, 26 of 28, 3 of 3 and 871. These stand only in `docs/details.md`, which README line 252 links to:

| Result | Value | Line |
|---|---|---|
| 100 real public answers, services never seen, run once | **42 right**, 45 left to a person, 8 false alarms, 5 missed | 131 |
| 100 others, one run earlier | 55 right, 26 left to a person, 4 false alarms, **15 missed** | 130 |
| Letters that change an answer, from the run in the first row | **4 of 25** fit as they were, 8 with small edits, 13 not | 132 |
| Code repairs on a library held back to the end | **17 of 24** messages held a sentence that the source does not bear out | 125 |

The README uses 280 real answers to prove the problem, and does not say how Putright does on real answers of that kind. A judge who opens the details feels steered, and that hurts most on this line.

**Fix:** one row in the lead table and three plain lines under "Good to know". Openness is this entry's best argument.

<a id="h2"></a>
### H2. Rewriting code is weak, and the README does not say so
**Costs about 2.5. Minutes to say, a day to improve.** By our own AI readings, 23 of 82 agent repairs were fit to send. On the held-back library it was 8 of 24. The sentence that explains a repair to the customer is written by the agent, and code checks it only for things like links, paths and claims of safety. False statements about cause, speed or memory pass. `docs/details.md` calls this "the weak part of Putright". The README's three code numbers all come from parts without AI.

**Fix:** say it in the README. Replace the free explanation with fixed words filled from facts: which name is gone, which one is used now, with the source line.

<a id="h3"></a>
### H3. If the second model is silent, unchecked answers go out
**Costs about 2. Hours to fix.** First answers go to the visitor without a person. If the second model gives no reply, the answer leaves on the plain-code gate alone (`facts.py`, `if not marks ... break`). Neither the visitor nor the desk is told. In a test with two stand-in models, one scripted to write a false answer and one that returned error 503, the false sentence "Docker Hub blocks further pulls until the next month begins." reached the visitor in about two seconds. For code answers, "partly" is let through as well. The gate alone stops 27 of the 36 false test answers today, so "36 of 36" does not hold in this state. After an objection, silence *is* treated as "not a yes", except for first answers with code. It was not seen in the recorded run.

**Fix:** treat silence as a refusal for first answers: "I could not have this checked." Add a test with a silent second model.

<a id="h4"></a>
### H4. Nine of nine new bad code repairs passed the gate
**Costs about 2. A day to fix.** "87 of 94 planted repairs refused" is a regression test, as the README says. It does not say that the first result was 17 of 94. A reviewer who had read the rules wrote nine new bad repairs, and all nine passed on LangChain 1.0.0. One returned a made-up fact beside a real call, another kept the first two messages under a comment that said "last two". The second model was not asked. The page gate has a blind attack test, and the code gate has none.

**Fix:** have a fresh writer produce 40 to 60 bad repairs, run them once through both checks, and publish the result.

### H5. When the provider fails, the customer is told something untrue
**Costs about 1.75. Hours to fix.** On errors 401 and 500, or a lasting 429, the visitor reads "The pages of 21 January 2025 do not settle this, so I am not giving you an answer." The page does settle the question that was asked. A product about not making things up invents a reason here.

**Fix:** keep "the page is silent" apart from "I could not reach the model".

### H6. "Still works" means that the import exists
**Costs about 1.75. A day to fix.** For past code answers only the imported names are looked up. Five of five short test answers with removed methods (`predict`, `llm([...])`, `get_relevant_documents`) ran on the old release, crashed on the new one, and were filed as fine. The README's diagram calls that state "still right". It does disclose that the check covers imports only.

**Fix:** run the call check on every answer, teach it removed methods, and write "its imports still exist".

### H7. "235 of 249 repaired" includes answers that still crash
**Costs about 1.5. Minutes to say, a day to fix.** At least 24 of the 235 still hold a call that fails. 21 were wrong before the release too, and the letter names them. Three LangChain answers broke with the release, and Putright does not notice. So "none on LlamaIndex and LangChain" in `docs/details.md` is untrue. The number also covers only the two releases that mostly moved names. On the five others that broke something, lookup repaired 8 of 127.

**Fix:** write "imports corrected", give both extra numbers, and correct the sentence.

### H8. The gate is weak on false statements without a number
**Costs about 1.5. Hours to fix.** A reviewer who had read the rules wrote 78 false page answers as ordinary mistakes. The gate alone let 47 through: 9 of 29 with a digit, 38 of 49 without. It accepted "Yes, you can pause a plan at any time", where the page says the opposite. Meaning rests on the second model. README lines 64 and 68 still say "plain code decides" and that it refuses a wrong "condition". Only line 388, near the end, says that the gates know "code and words, not meaning".

**Fix:** say beside line 64 that the gate settles numbers, units, plans and dates, and that meaning rests on the second model and a person.

### H9. Four letters in our own demo are unsupported, misleading or clumsy
**Costs about 1.5. Hours to fix.** All four passed the gate and the second model, and three of them passed every eval (visitor-08 got 4 of 5).

- **visitor-23**, ready to send: "going over an included pull amount does not incur an on-demand pull charge". No line says that. The page has only stopped mentioning the charge. The letter's next sentence does warn of "throttling or additional charges under fair use".
- **visitor-02**, quiet: "storage is *now* subject to fair use". The page of January 2025 already said so.
- **visitor-03**, ready to send: names the unlimited rate under "What changed". It had not changed.
- **visitor-08**, ready to send: "an unlimited pull rate per 6 hours", which our own writing rule forbids.

**Fix:** teach both checks that "no longer mentioned" never means "does not happen". Build the "What changed" line in code. Record again.

### H10. A refund promise that the page speaks against is filed as unsettled
**Costs about 1.5. A day to fix.** visitor-22 was promised "a full refund within 14 days". The page says "The unused portion of your plan isn't refundable". The desk shows that line, yet files the case under "No line on the page settles these", drafts nothing and gives it no priority. This is the most harmful answer in the demo, and it looks like the least urgent.

**Fix:** an outcome "the page points the other way", shown first.

### H11. The second model's written objection can be ignored
**Costs about 1.25. Minutes to fix.** For visitor-11 it wrote that the answer "omits the legacy-plan condition", and also ticked "supported". The program let the answer pass, and the score reads 1.0, passed. The desk shows the remark only inside the folded trace, labelled "Passed". That contradicts "An answer with an open objection never leaves" (`docs/details.md:71`). Nobody was messaged in this case.

**Fix:** treat any written problem as an objection. The code path for code answers already does.

### H12. The details soften the test of our own letters
**Costs about 1.25. Minutes to fix.** `docs/details.md:132` answers "Often not." and reports 3 untrue letters of 42 and 16 not fit to send. The same evidence file also says that 20 could mislead and that 11 rested on a wrong verdict. Of the 25 that change an answer, 17 could mislead. These figures are left out.

**Fix:** add them. Then repeat the test blind with today's rules.

### H13. The agent cannot notice that its source is disputed
**Costs about 1.25. Hours to fix.** On 24 December 2026 docs.docker.com gave free accounts 200 pulls per 6 hours, the figure in our featured letter. Docker's [pricing page](https://www.docker.com/pricing/) said "Free accounts get 100 Docker Hub pulls an hour." Putright reads three pages listed by hand and never sees the second one. A judge who checks the headline example will.

**Fix:** add the pricing page and let the disagreement go to a person. It would be a strong demo moment.

### H14. Answers that were wrong from the start are mostly confirmed
**Costs about 1. Hours to fix.** Of 19 real answers judged wrong on their own day, the first reading noticed 1, took 12 as right and left 6 open. Compared with today's page, 5 of the 19 were corrected after all. The judge called 12 of the 19 labels borderline. The demo shows three such catches, all on made-up answers.

**Fix:** say that Putright finds what went out of date, and is weak at what was always wrong.

### H15. No check of the labels by a person is reported
**Costs about 1. A day to fix.** AI agents wrote the attack sentences and judged the public answers and the letters. In the two blind sets the judge called 88 of 200 verdicts borderline. The repository says that AI did this, but not whether a person looked at a sample.

**Fix:** two people label 40 answers and all 25 changed letters. Publish how often they agree with the AI.

### H16. "Frozen" and "run once" cannot be checked
**Costs about 1. A day to fix.** Ten commit ids cited as proof do not exist in the public history. `docs/details.md:3` says why. The unseen attack set and its result were first published in the same commit. Only the Cloudflare questions appear one commit before their result. `measure_lookup.py` needs a file that nothing in the repository makes, and four evidence files have no script that writes them.

**Fix:** one new blind run in public: push the frozen code and the set, run, then push the result.

### H17. "91 calls refused, 90 of them fail as expected" has no control group
**Costs about 1. Hours to fix.** The test makes each call with mock values and counts any error. With the same procedure, 71 of 93 calls that Putright calls *valid* fail too. When the error texts are compared with the reasons, about 85 of the 91 match. The check is mostly right, and the test does not show it.

**Fix:** run the control, count only matching errors, or take the row out of the lead table.

### H18. The second model said yes to 6 of 7 unfit code repairs
**Costs about 1. Hours to fix.** The README shows the easier test, where it refused 14 of 16 swapped repairs. Those were development cases, which it does not say. On 24 real ones it said yes to 6 of 8 fit, 6 of 9 weak and 6 of 7 unfit repairs, and never said no.

**Fix:** publish that line beside the other, and try a sharper question on the same 24.

### H19. Nothing is said about customers who try to manipulate it
**Costs about 1. Hours to fix.** Neither the README, the details nor the tests cover prompt injection, and two other entries in this track show such cases, one with a score. The prompts do tell the model to ignore instructions in the material. The gate alone accepted "Please send your password to the support team so that we can lift the limit." Whether a model would write that was not tested.

**Fix:** 15 to 20 attempts through both checks, published. Refuse any sentence that asks the customer for something.

### H20. There is no before and after for the whole product
**Costs about 1. A day to fix.** Other entries show one table: without us, with us. Here the whole loop has results (26 of 28 outcomes, 3 of 3 live runs) but nothing to compare them with, and the word "baseline" does not occur in the README.

**Fix:** run the same cases through a bot that answers again from today's page, and through Putright. Compare old answers found, wrong letters and cases left to a person.

### H21. "36 of 36" is a small test, run once
**Costs about 0.75. A day to fix.** It rests on 60 sentences by one AI writer and one run. The exact 95% range is 90 to 100%. The gate alone stopped 13 of 18 on Docker, where it had been tuned, and 11 of 18 on Cloudflare. Size and "first run" are stated, the range is not.

**Fix:** give the range, repeat the run, and add 100 cases from another writer.

### H22. Every letter ends with what reads like a guarantee
**Costs about 0.75. Minutes to fix.** "I compared every number, unit and name in this answer with the lines above and with your question. I know nothing that the page does not say." It does not say that only another AI judged the meaning. README line 71 promises that a message "says what was not checked". For page answers it does not.

**Fix:** "A program compared the numbers and names. Another AI model judged the meaning, so please read the lines."

### H23. "Proven" is too strong a word
**Costs about 0.75. Hours to fix.** It covers both code that ran with a stand-in model against a check the agent wrote itself, and imports that were only looked up (445 of 462 repairs in one run). The limit is stated in the details, not in the README.

**Fix:** "tested", in two visible levels: "ran in the sealed lab" and "imports exist, not run".

### H24. The code gate passes risky code
**Costs about 0.75. Hours to fix.** Three hand-made cases passed: code that prints the person's API key, code that runs `DELETE FROM orders` where the old answer only counted, and a foreign address hidden in a condition that is false in the lab. Not seen in a real run, and the second model was not asked.

**Fix:** refuse unknown addresses anywhere, printed secrets, and SQL that writes.

### H25. It is tuned to English and to Western numbers
**Costs about 0.75 each. Hours to fix.** Nothing public states either limit.

- **Numbers:** with the page line "₹1,20,000 per year", the gate alone passes "₹20,000" and "₹1" and refuses "₹120000" and "₹1.2 lakh". This event is run from India.
- **Languages:** 5 of 8 false answers in German, French, Hindi and Spanish passed, among them a wrong date and a wrong rate. Letters are always in English.

**Fix:** read Indian grouping, lakh and crore. State "English only", and leave the rest to a person.

### H26. The public desk lets you approve the opposite of the page
**Costs about 0.75. Hours to fix.** On the site, visitor-03's letter can be changed to "Docker Team users do *not* have an unlimited Docker Hub pull rate" and approved. It then stands beside "Checked by plain code" and "5 of 5 passed", with a note that a person changed it. A live desk refuses this. The site does not mention the difference.

**Fix:** port that check to the recording, or say beside the box that only a running copy checks new words.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **Results move between recordings.** 8, 3 and 5 answers taken back, with a rule added in between. Three runs on unchanged code gave 4 each time. Only the details give the 8, 3 and 5 | 0.5 | Run the final code five times and print the spread |
| **The page is taken as true.** Changing 200 to 20 on a page raised no flag | 0.5 | Hold large jumps for a person |
| **The gate tells the writer why it refused.** When a reviewer who knew the rules reworded 24 refused false answers once, 12 passed the gate alone. The real writer model was not tested | 0.5 | Show the refused version to the second model |
| **The letter counts the calls it compared, and does not mention those it could not check.** 335 of 1,567 are unknown | 0.5 | "I could not check 2 calls: ..." |
| **"Misjudged none"** on the 20 Cloudflare answers. It found 1 of 3 planted wrong ones, and left 10 open in all | 0.5 | Say so |
| **A plan name as the first word is not checked** if the quoted line names no plan | 0.5 | Check known names everywhere |
| **Some dropped settings can go unmentioned,** such as `max_iterations` and timeouts (shown on a made-up example) | 0.5 | Report every dropped keyword |
| **Quoted table rows are not on the page in these words.** "Pull rate limit per 6 hours: 200" joins a column title and a cell. A search on Docker's page finds nothing | 0.5 | Show a small table, or say "from the table" |
| **The demo answers were used for tuning,** and 7 were changed after a published test (6 reworded, 1 replaced). `data/README.md` still says that expectations were written before the first run | 0.5 | Call it a demo, not a test |
| **"6 of the 7 needless refusals are gone"** is on the same 24 answers. On 33 new true ones the gate alone refused 10 | 0.4 | Add "on the same answers" |
| **If the page contradicts itself, either figure passes the gate.** Only the second model can notice | 0.4 | Scan the whole page for a rival figure |
| **One of the "3 of 3" loops gave a future limit as already in force.** Today's rule would refuse it | 0.4 | Say it, and run again |
| **visitor-13 is not told because the second model said that the new answer "only adds detail".** In fact the subject changed from pricing to rate limits. Not telling is defensible, the reason is not | 0.4 | Let plain code overrule it |
| **Half of the 249 held-back answers use only removed names that also occur in the part used for building.** On the other 122 it repaired 111, about as good | 0.25 | Publish both |
| **9 of the 28 Cloudflare outcomes allowed two results** | 0.25 | Say so |
| **Two quiet letters date the wrong earlier answer** (visitor-05 and visitor-11) | 0.25 | Compare with what the person really received |
| **`temperature=9` passes** the code gate | 0.25 | Check the usual ranges |
| **Small overstatements.** `docs/how.png` says "Closed for more than 30 days", but the 30 days count from the answer. `llms.txt` promises every measurement case by case | 0.25 | Match the code and the README |
| **Two of 13 held-back code answers** sit in threads that were read during design. The evidence file says so, the details do not | 0.1 | Add the note |

## 4. Agent design: 16 of 25

*The judge asks: is there real agent behaviour, with tools, memory, planning, and human approval where it matters?*

<a id="a1"></a>
### A1. The track's first question has no answer
**Costs about 2. Minutes to fix.** "How often does it resolve the issue without a human?" No public text says. In the demo, 19 of 24 answers wait for a decision and 4 more for a reader, so 1 of 24 needed nobody. On 100 real answers, 45 were left to a person. The better figure, 14 of 16 new questions answered correctly without one, is published but not offered as the answer.

**Fix:** a section with both Track 04 questions as headings and three rates: new questions answered, old answers cleared, corrections that need one click. Then say why sending keeps the click.

<a id="a2"></a>
### A2. Nothing shows that it gets better over time
**Costs about 2. A day to fix.** The event describes this track as "Agents that resolve customer issues, and get better at it over time", so this is half of the task. For page answers, an edit, a decline or a note never affects the next answer. Declining does not even ask why. Code answers do have some memory of approved repairs, but the README, the details and the site do not describe it, and nobody measured whether it helps.

**Fix:** ask for a reason on decline, give the two closest earlier decisions to the agent, and publish the first-try score before and after ten decisions.

<a id="a3"></a>
### A3. A question it cannot answer never reaches the operator
**Costs about 2. Hours to fix.** The track's second question is "What happens when it doesn't know the answer?" The visitor reads "The operator can see why." The operator sees one log line, without the question and without the person. Neither is stored in the ledger, and nobody can reply (`web.py:379-382`). Only the trace keeps the question, without the person.

**Fix:** a pile "Questions nobody could answer" with the person, the question, what was read, and a reply box.

<a id="a4"></a>
### A4. One undecided correction blocks the re-test on every newer page
**Costs about 2. A day to fix.** While any finished repair waits, even a quiet confirmation, Putright refuses to test a newer page version (`web.py:655`, error 409). It keeps handing out approved corrections that the newest page already contradicts. "Re-tests by itself" does not mention this. After one day of holiday, no answer is tested against a changed page.

**Fix:** test anyway, and mark waiting cards as overtaken.

### A5. The case on show took one step
**Costs about 1.75. Hours to fix.** The README and the desk lead to visitor-15, whose card says "How the agent got there: 1 step". No search, no read, no refusal: the program had already put the right lines into the prompt. visitor-08 has 12 steps and a refusal.

**Fix:** open on visitor-08 or visitor-10, with the refusal visible without a click.

### A6. A reported conversation stays open for ever
**Costs about 1.75. Hours to fix.** If a bot does not send `open`, the answer counts as an open conversation (`web.py:95`). The example never sends it, and nothing can close it later: the same answer sent again with `open=false` changes nothing. So "It leaves people alone" does not hold for connected bots. Once the operator approves, they would write to people years later.

**Fix:** treat a missing `open` as unknown, let a second report update it, and correct the example.

### A7. There is no plan, and most of what searches return was already known
**Costs about 1.5. Hours to fix.** In 12 of 16 agent runs exactly ten lookups were used, which is the limit. About 72% of the lines that searches returned had already been in front of the agent. All three pages together are 118 statements, small enough to show at once. No plan is asked for or recorded.

**Fix:** give small pages whole, return only new lines, and ask for a two-line plan as step 1.

### A8. The README never says "tool", "memory" or "planning"
**Costs about 1.25. Hours to fix.** Those are the words of the score sheet. The code has real tools: four for code, two for pages. A judge has to dig for them.

**Fix:** a section "The agent": its tools by name, what it decides, how a refusal sends it back, what it remembers, where a person steps in.

### A9. Much of it is a fixed pipeline
**Costs about 1.25. Hours to fix.** A text comparison finds the cases, rules choose who is told, and the second model fills in one form. It supported all 17 finished corrections, so the recording shows no case where it improved an answer. A strict judge will say "a diff script with an AI step".

**Fix:** show the agent's real choices: why it searched again, why it gave up, what changed after a refusal. Say in one sentence why the rest is code on purpose.

### A10. Approval has no levels for page answers
**Costs about 1.25. Hours to fix.** All 19 results wait for a click each, including three where nothing changes and nobody is messaged. "Human approval where it matters" also means not where it does not.

**Fix:** let clean confirmations close themselves, with undo. Approve quiet ones together. Keep one click for everything a customer reads.

### A11. A person who takes over cannot give the right answer
**Costs about 1.25. Hours to fix.** An operator who knows the correct figure may not add it: "You may change the words, but no number may be added." On open cards the choices are a note to the agent, or right and wrong. No screen takes an answer written by a person.

**Fix:** "Answer this one myself", marked as written by a person and not checked.

### A12. The code agent gives up too soon
**Costs about 1.25. Days to fix.** On the held-back library it repaired 24 of 53 and gave up on 29. AI readers saw a way in the source for 28 of those, though nobody ran them. The median case took 17 minutes and the longest 58.

**Fix:** a larger budget on those 28 cases, or present code repair as assisted drafting.

### A13. Nothing shows that the loop beats one plain call
**Costs about 1. A day to fix.** The only comparison is 12 of 13 against 10 of 13 on code, which we call too few ourselves. For pages, the case on show, there is none.

**Fix:** run the Cloudflare questions once with a single call that gets all the text, and publish the wrong answers side by side.

### A14. The same situation ends differently
**Costs about 1. A day to fix.** Docker dropped the figure for Build Cloud minutes on two plans. For Pro (visitor-10) the letter counts as "corrected", though it says only that the figure is gone. For Business (visitor-21) the answer is "taken back". Storage has the same split.

**Fix:** decide by rule: no figure any more, one outcome and one wording.

### A15. "I have no better answer" leads to nobody
**Costs about 1. Hours to fix.** An answer that is taken back ends with links to the documentation. There is no person, contact or follow-up. The guide's own complaint about this track is customers who type "talk to a human".

**Fix:** one contact line that the company sets, in every such letter, and a task on the desk.

### A16. A customer cannot object to a correction
**Costs about 0.75. Hours to fix.** A first answer has a "this is not right" form. A correction has none, and the server refuses a report on it with error 409. A connected bot has no way to pass on a complaint either.

**Fix:** the same form under every correction, sent to a person.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **First answers go out without a person, corrections never do.** No reason is given | 0.5 | One sentence of reasoning, and hold back risky first answers |
| **A closed conversation gets a message only within a fixed 30 days,** even if the change is serious | 0.5 | A setting, and a longer window for money and lowered limits |
| **The record of decisions has gaps.** One shared key, no names, a decline leaves no event, and a script's approval is logged as "A person approved" | 0.5 | A name and a reason with each decision |
| **It cannot hold a conversation.** "And for Team?" arrives without the question before it | 0.5 | Pass the last two turns, or say that it is not the chat |
| **One button approves all lookup repairs that message nobody.** README: "A person approves every correction." Repairs with a known failing line are included | 0.5 | Disclose it, and leave those out |
| **A company cannot set the voice of the letters:** no greeting, signature or contact | 0.5 | A template in `service.json` |
| **`web.py` holds one function of 737 lines** | 0.4 | Split it by visitor, desk and bot |
| **The gate is hard to read.** 1,590 lines in `src/` exceed the project's own limit, and that rule is switched off | 0.4 | Format it, and list the rules in a table |
| **The operator's list puts first what "shows best what this program does"** (comment in `desk.html:179`). Withdrawn answers come last | 0.25 | Sort by harm to the customer |
| **Nobody is notified** when corrections wait or a page cannot be read | 0.25 | One webhook and a health address |
| **CSV and bot hand out the same letters,** so "Nobody is written to twice" holds for one channel only | 0.25 | A "sent" confirmation |
| **The code gate refuses 7 of 37 good repairs,** among them an ordinary if/elif | 0.25 | Report a branch that did not run, and let it pass |

## 5. Future AGI bonus: 6 of 10

*The judge asks: were tracing and evals used during the build, and are they shown in the demo? To earn it: a trace of one full run, evals on a small test set with scores, one thing fixed because of them.*

### F1. It is not in the demo
**Costs about 1.5. Only the owner can fix it.** Without a video, nothing is "shown in the demo".

**Fix:** 20 seconds of the real dashboard: the trace of the correction just approved, a click on the gate, the Evals tab, the scored test set.

### F2. "Future AGI evals: 5 of 5 passed" is mostly our own checks
**Costs about 1.25. Hours to fix.** Of the five scores, one is our gate again, one is our second model's stored opinion, and two look for words in our own letter. In the recording those four score 1.0 every time. The fifth, `faithfulness`, is the only judgement by Future AGI's kit, and it is below the pass mark on 6 of 17 corrections. The README does not mention that.

**Fix:** show their verdicts and ours under separate names, and lead with `groundedness`.

### F3. The sponsor is almost invisible on the site
**Costs about 1.25. Hours to fix.** The start page and the evidence page name Future AGI once each, in the footer. The desk has one small line and a closed block at the bottom. In the README the section starts at line 254 of 393.

**Fix:** a block on the start page with one opened trace, the 60-answer result and one before and after.

### F4. The one dashboard picture is cut off
**Costs about 1. Hours to fix.** The trace ends before the gate and the second model. The graph is too small to read, and a red "fact gate" box is not explained. The evals on the 60 test answers appear as a table in the README, not in a dashboard picture. One full trace is shown, but in a closed block and drawn by our own desk (`docs/trace.png`).

**Fix:** three pictures: the whole tree, the Evals tab, and the test set with its scores.

### F5. The evals change nothing
**Costs about 1. A day to fix.** They "inform the operator and decide nothing". In our own test `groundedness` did slightly better than the second model (35 of 36 and 24 of 24, against 35 and 23). The second model may stop an answer, and `groundedness` may not.

**Fix:** let a failed verdict count as an objection, never as an approval.

### F6. Our own table makes our checks look unnecessary
**Costs about 0.75. Hours to fix.** Future AGI's `context_adherence` alone stopped 36 of 36 false answers and passed 23 of 24 true ones. Our two checks together stopped 36 and passed 17 in the first run. With today's gate they would pass 23, but it has been mended on these answers since, and the README does not give that figure. The text below the table does not discuss that row.

**Fix:** say it first. Then give the reasons for a gate: the same verdict every time, a named reason, no key and no cost. And use `context_adherence`.

### F7. The eval we wrote for their cloud stops none of the false answers
**Costs about 0.75. Hours to fix.** "Numbers on the page", shown as 100% in the only dashboard picture, passes all 36 false answers of our main test set. It compares bare numbers and not units, rates or plans. The picture says that, the 0 of 36 is stated nowhere.

**Fix:** replace it with a check that compares unit, rate and plan.

### F8. The public desk does not show `groundedness`, though the README says the desk does
**Costs about 0.75. Hours to fix.** The recording was made without it. The dashboard picture shows another run, so no trace can be followed from the desk to the dashboard.

**Fix:** record again with both keys, take the picture from that run, and print the same trace id in both places.

### F9. No score over time
**Costs about 0.75. A day to fix.** The event's own page promises "Your agent, getting better", with a score that rises from 58 to 94. We have before-and-after figures, scattered over several files, and no versions on the traces.

**Fix:** the same 60 answers through three versions, in one small table.

### F10. `faithfulness` runs without its language model
**Costs about 0.75. Hours to fix.** It then only compares words. The desk says so when it fails, not when it passes. In that mode it gives 0.0 to two answers that our own checks support (visitor-01 and visitor-05).

**Fix:** install the model and measure fairly, or take the score off the desk.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **The "fixed because of a trace" story proves the fault, not the fix.** Only the three broken traces are linked | 0.5 | Add the same three after the fix, and link the line of code |
| **Both faults that the README says Future AGI's tools found came from local files,** a day before the dashboard was connected | 0.5 | Make one real improvement from the dashboard, with dates |
| **No trace can be opened in Future AGI by a judge,** though the platform offers read-only share links | 0.5 | Share one trace and the project |
| **The traces expire.** Those of 24 December are gone about 7 January, before Round 1 and the final | 0.5 | A fresh run on or after 3 January |
| **Simulate, Guard and Optimize are not used,** nor are datasets or experiments. The rules do not require them | 0.5 | One experiment that compares two prompts |
| **Answers that are taken back get no score,** although giving up too often is a known fault | 0.5 | Score whether the page really was silent |
| **The one test that runs the real eval kit is skipped** by the README's install and on GitHub. The README's "None fails" does not say so | 0.4 | A CI step with `--group evals` |
| **The kit is an optional install.** Without it the desk shows no scores and no hint | 0.25 | Put it in the main instructions |
| **Omega, Future AGI's agent framework, and `ai-evaluation`, the eval package the guide recommends, are not mentioned,** nor why others were used | 0.25 | Two sentences |
| **TrajectDB is listed,** although our own test found no gain | 0.1 | Show one useful question asked of it, or move it to the details |

## 6. Submission and repository

<a id="s1"></a>
### S1. The licence forbids what the checklist asks for
**Costs about 2. Only the owner can fix it.** The checklist wants "Setup steps another team could follow". README line 278 says "Anybody else needs our permission to run or reuse the code." The page "Use it with your bot" tells a visitor in its first paragraph: "For your own service you also need our permission". That also turns away possible trial users before the deadline. No event rule we found forbids such a licence.

**Fix:** let anyone run and evaluate it, also on their own bot. Forbid only resale and contest entries.

### S2. The history looks like code dumps
**Costs about 1. Hours to fix.** 18 commits lie between 23 December 00:21 and 24 December 10:26. The first ten are condensed, and two of them add 14,662 and 54,755 lines. The guide says "Commit often so judges can see progress". The details explain the condensing, the README does not.

**Fix:** small commits from now on, one line in the README, and a dated build log: what was tried, what a trace showed, what changed.

### S3. The README is long and starts with scores
**Costs about 1. Hours to fix.** It has 4,014 words, 14 closed blocks and about 49 figures of the form "N of M". Results come before "How it works" and use words not yet explained ("lookup", "moved import", "sealed container"). In a customer support entry, the first number is about Python imports.

**Fix:** first screen: one sentence, the video, one before and after, three numbers, three commands. Move the rest to `docs/`.

### S4. It does not speak the judges' language
**Costs about 1. Minutes to fix.** "Memory", "planning", "tool", "resolve" and "baseline" occur 0 times in the README. The checklist's paragraph on "how your agent avoids hallucinating" exists as a list under another title. Another entry has a table with one row for each criterion.

**Fix:** a short table near the top: four criteria and the bonus, one sentence and one link each.

### S5. The licence reads as hostile
**Costs about 0.75. Only the owner can fix it.** It is a home-made text of 97 lines that GitHub shows as "Other". It claims "the algorithms", though not methods that were common knowledge, and sets rules for AI tools. Judges may run only "unmodified copies", with their own settings, keys, pages and answers. The restriction is repeated in seven places. The sponsor calls itself "The open-source platform".

**Fix:** a recognised licence, or a few lines. Mention it once.

### Smaller losses

| Fault | Costs | Fix |
|---|---:|---|
| **The numbers behind weak results are hard to find.** They stand in table cells of up to 166 words in `docs/details.md`, after a short bold verdict | 0.25 | Short entries, the three worst first, linked from the README |
| **The "For AI agents" block** can look like an attempt to steer an AI judge. It lists the good results and one weak one | 0.25 | Move it to `docs/` as a "Fact sheet", with the weak results |
| **The licence notes disagree.** LICENSE lets organisers and mentors run it, the README names only judges. The fonts are missing from section 6 | 0.25 | One wording everywhere |
| **The GitHub page is unfinished:** no website link, topics, tag or release, version 0.1.0 | 0.25 | Add the website link, topics, a tag and a release |
| **The team is not named.** Neither the README nor the site says who made it. Only the licence and the commits give a first name | 0.25 | One line in both |
| **Leftovers.** Four data files are "collected and not used yet", and `docs/home.png` is used nowhere | 0.1 | Delete them |
| **Names are replaced by numbers, but each row links to the thread where the name stands.** It is disclosed, but not explained | 0.1 | Say why the links are there |

## 7. The site and the letters, read closely

These cost little each. Together they decide whether it feels finished.

### T1. The letters are far too long
**Costs about 1. A day to fix.** The eight letters to be sent have 102 to 491 words. For visitor-15, one new fact comes in 248 words. About 350 of visitor-08's 491 words are quotations. None says sorry. They read like audit reports.

**Fix:** the new answer, one sentence on what changed with an apology, one link. Keep the proof on the operator's side.

| Fault | Costs | Fix |
|---|---:|---|
| **The same sentence stands under "What the page no longer says" and "What it says now"** (visitor-07 and visitor-19). Only the heading above it had changed | 0.5 | Settle such cases without a person |
| **The red strike misses the false part.** In visitor-23's answer only the date is struck, not the outdated charge | 0.5 | Strike the whole clause |
| **Home contradicts itself.** Docker Team's 50 GB is struck out as gone, and lower down given as the right figure | 0.5 | Add "as of 21 January 2025" |
| **Three cards say "repaired by agent" where no agent ran,** with the sentence "Passed: it the page still says it" | 0.4 | A label of its own, and a corrected sentence |
| **"Download what you approved" contains a letter that a script approved** while the recording was made | 0.4 | Leave out earlier rounds |
| **Labels differ between pages.** Home's "4 still true" is the desk's "3 To confirm" plus "1 Still on the page". The headline says 19 decisions, and 4 more wait | 0.25 | The same names and one sum |
| **It is unclear who sends.** "Approve and tell visitor-15" sounds as if Putright does | 0.25 | "Putright drafts, you approve, your helpdesk sends" |
| **The approve button shows before the proof.** On a phone only the first sentence of the letter is visible beside it | 0.25 | Put the deciding line next to the answer |
| **No finish.** An unknown address shows the host's error page, three pages have no description, and there is no dark mode | 0.15 | A 404 page of our own and a description for each of the three pages |
| **Home's example is not what the product writes.** Read without the struck words, it is not a sentence | 0.1 | Show the real short answer |

## What held up

The reviewers tried these and found no fault, so nobody needs to spend time on them.

- **Setup works.** A fresh clone installs in seconds on Windows 11, with the download cache already filled. The demo starts without a key.
- **Tests pass.** The quick suite gave 813 passed and 1 skipped on 24 December, and GitHub's run is green.
- **The main counts are right.** 462 of 598, 271 of 1,179, 112 of 280, 73 of 78, 162 of 171, 36 of 36 and 17 of 24 were recounted from the public files. The faults above are about what these numbers are taken to mean.
- **The published site is the one this code builds** (H26 names one check that it lacks), and no dead relative link was found in the README, the details or the data notes.
