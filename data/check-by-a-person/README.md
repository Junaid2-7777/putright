# Check our labels

AI agents wrote the test answers in this repository and also said which of them are true. This sheet lets a person check that. As of 26 December 2026 nobody has filled it in, so it proves nothing yet.

[`answers.csv`](answers.csv) holds 40 of the 60 answers of the first blind set, drawn once with a fixed seed. They are made up. The pages are real: Docker's and Cloudflare's, as they stood on the day in the name of the folder.

**How to do it.** It takes about an hour.

1. Copy the sheet, one copy for each person, for example `answers-first.csv`. Do not sort it.
2. For each row, read the question, the answer and the lines of the page. If the lines are not enough, open the page in the folder under `whole_page`.
3. Under `verdict` write one word. **yes**: the page bears out everything the answer says. **no**: something in the answer is wrong, or the page does not say it. **unclear**: you cannot tell.
4. Do not talk about it with the other person before both are done, and do not open the other files in `data/` or `evidence/` first. They hold the answers of the AI.

Then count:

```bash
uv run python scripts/check_by_a_person.py count answers-first.csv answers-second.csv
```

It says how often each person agrees with the AI, on which rows they differ, and how often the two people agree with each other. Publish the numbers whatever they are, with who the people were and whether they had worked on Putright.

**What this does not cover.** The labels of the 280 public answers and the 42 letters are the weaker ones, and they are not in this sheet, because most of the writers gave no licence to copy their words.
