# Push this project to GitHub

1. On github.com, create a new repository: **empty** (no README, no licence) and **private**.
2. Unzip, then in the `TITAN` folder run one command:
   - Windows: `push_to_github.bat https://github.com/<you>/<repository>.git`
   - Linux: `./push_to_github.sh https://github.com/<you>/<repository>.git`
3. When GitHub asks for a password, give a **personal access token**, not your account password.

What the script does: initialises git if needed, puts everything on branch `main`, makes one commit, sets `origin` to your URL and pushes. Running it again later pushes your changes.

What it will not push: `.env`, local databases, `.venv`, `node_modules` and the built client (`.gitignore`). If a `.env` or database file is staged anyway, the script stops before committing.

Tested on Linux against a local stand-in repository (`docs/verification/12_push_script.log`). The Windows `.bat` follows the same steps but has not been run on Windows.
