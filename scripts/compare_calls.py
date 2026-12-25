"""After an import was moved, does the release still accept the calls below it?

  uv run python scripts/compare_calls.py

evidence/calls-compared.json came from an earlier form of this script, which made the refused calls only and counted any error at all. An outside review pointed out that
calls which are fine raise errors too when they get stand-in values. So the trial now has a control group and reads what the error says: see measure_calls_control.py.
"""
from measure_calls_control import main

if __name__ == "__main__":
    main()
