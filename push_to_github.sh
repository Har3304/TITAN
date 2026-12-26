#!/usr/bin/env bash
# Usage: ./push_to_github.sh https://github.com/<you>/<repository>.git
# Pushes this folder to a NEW, EMPTY GitHub repository (no README, no licence), branch "main".
# When GitHub asks for a password, give a personal access token, not your account password.
set -euo pipefail
cd "$(dirname "$0")"
URL="${1:-}"
if [ -z "$URL" ]; then echo "Usage: ./push_to_github.sh https://github.com/<you>/<repository>.git" >&2; exit 2; fi
case "$URL" in https://github.com/*/*.git|git@github.com:*/*.git) ;; *) echo "That does not look like a GitHub repository URL: $URL" >&2; exit 2;; esac
command -v git >/dev/null 2>&1 || { echo "git is not installed. Install it from https://git-scm.com and run this again." >&2; exit 1; }

[ -d .git ] || git init -q
git symbolic-ref HEAD refs/heads/main 2>/dev/null || git checkout -q -B main
if ! git config user.name >/dev/null; then git config user.name "${GIT_AUTHOR_NAME:-$(whoami)}"; fi
if ! git config user.email >/dev/null; then git config user.email "${GIT_AUTHOR_EMAIL:-$(whoami)@users.noreply.github.com}"; fi

git add -A
# safety: never push secrets or local databases, even if .gitignore was edited
BAD=$(git diff --cached --name-only | grep -E '(^|/)\.env($|\.)|\.db$|\.db-(wal|shm)$' | grep -v '\.env\.example$' || true)
if [ -n "$BAD" ]; then echo "Refusing to push: these files look like secrets or local data:" >&2; echo "$BAD" >&2; git reset -q; exit 1; fi

if git diff --cached --quiet; then echo "Nothing new to commit."; else
  if git rev-parse -q --verify HEAD >/dev/null; then git commit -q -m "Update TITAN"; else git commit -q -m "Initial commit: TITAN maintenance window planner"; fi
fi
if git remote get-url origin >/dev/null 2>&1; then git remote set-url origin "$URL"; else git remote add origin "$URL"; fi
echo "Pushing to $URL (branch main). If asked for a password, paste a personal access token."
git push -u origin main
echo "Done: $(git rev-parse --short HEAD) is on ${URL%.git}"
