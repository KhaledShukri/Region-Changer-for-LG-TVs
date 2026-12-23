# Contributing

- **The most useful help:** an "It worked" or "It did not work" report with the TV model, the webOS version, the code before and the code after.
- **A code or a name is wrong?** Change `app/regions.py`, then run `python tools/update_guides.py`, which rewrites the tables in both guides. Say in the pull request where the information comes from.
- **Sentences** are in `app/texts.py`, always in both languages.
- **Before a pull request:** `python -m unittest discover -s tests`. The tests use a pretend TV and never touch a real one.
- Never write to the TV without the person agreeing, and never retry a write automatically.
- The VPN step must never ask for, store or pass on a user name or password, and no Windscribe file may be added to this project: its terms do not allow others to redistribute it.
- Do not post your passphrase, your key or your home address in an issue.
