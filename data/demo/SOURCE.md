# The pages of the recorded run

Docker's public documentation, Apache License 2.0 (`LICENSE` in this folder).

| Folder | Where from |
|---|---|
| 2025.1.21, 2025.2.22, 2025.3.27, 2025.4.2 | https://github.com/docker/docs, commits `cd6b6e66f`, `d9eb2332f`, `17c998c2d` and `477ecdaace`. Copies of the same folders in `../pages/docker-hub`, so that a look at the live pages there never changes the recorded run |
| 2026.12.23 | The three addresses in `service.json`, read on 23 December 2026 the same way the desk's button "Read the live pages" does it |

`../demo.db` is the ledger of that run, `../demo-traces.jsonl` holds its traces, and `../demo-prepared.json` what the program did with notes and questions that a visitor can send. `scripts/make_demo.py` makes all three. It plays the four versions of 2025 one after the other, each with the clock set to a day in its time, and approves by a rule that stands in the script. The version of December 2026 is only used to look which corrections still hold. The old answers in the run are made up; the pages, the readings and the corrections are not.

They are kept to show what happens to an answer when a page changes. Do not use them to look up Docker's limits.
