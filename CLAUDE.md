# Claude Code rules for this repo

This repo lives on a shared server. Everyone logs in as the same Linux user (`genai08`), so Claude Code sessions, shell history and `~/.ssh` are shared. Follow these rules in every session.

## Who is working, and where

Each person has their own git worktree. Work out who the user is from the current folder:

| Folder | Branch | Person | Commit author | Server port |
|---|---|---|---|---|
| `/workspace/users/genai08/Fubon-wijinzo` | `wijinzo` | wijinzo | `wijinzo <112306026@g.nccu.edu.tw>` | 8765 |
| `/workspace/users/genai08/Fubon-sonia` | `sonia` | Sonia | `Sonia Nguyen <thaontp.tw@gmail.com>` | 8766 |
| `/workspace/users/genai08/Fubon-yeo` | `yeo` | Yeo | `Danielson-38 <yeoshihyiu@gmail.com>` | 8767 |
| `/workspace/users/genai08/Fubon` | `main` | nobody | view only | — |

- If the session is in `Fubon/` (main), do not edit files or commit there. Ask the user to open their own folder instead.
- If the folder is not in the table, ask the user who they are before committing.
- Only touch files inside the current worktree. Never edit, check out, stash, reset or clean another person's folder or branch.
- Do not switch branches inside a worktree. Never use bare `git stash` / `git stash pop`; the stash stack is shared by all worktrees.

## Git

- There is no git identity configured. Every commit must pass the author from the table, e.g. `git -c user.name="wijinzo" -c user.email="112306026@g.nccu.edu.tw" commit ...`. If the person is unclear, ask.
- Commit only when the user asks.
- Never push on your own initiative, not even after a commit the user approved. Push only when the user explicitly asks to push in their current message, and then only the current person's own branch (`git push`). After committing, stop and tell the user the commit is local and ready to push.
- Never push to `main`, never force push, never delete remote branches. Changes reach `main` only through a Pull Request on GitHub.
- To get the latest main: `git fetch` then `git merge origin/main`.
- GitHub access uses a repo-only deploy key (`origin` = `git@github-fubon:...`). Do not change the remote, and never ask for, store or print personal tokens or passwords.

## Running and testing

- Start the server with the person's port: `python server.py --port <port>`. Each worktree has its own `data/`.
- Tests: `python -m unittest discover -s tests -v`.

## Before changing code

Read `AI_DEVELOPMENT_GUIDE.md` (role boundaries and integration rules) and `PROJECT_SPEC.md` (the single current spec). `DEVELOPMENT_GUIDE_EN.md` / `DEVELOPMENT_GUIDE_ZH.md` have current status and next work. When a change alters documented behavior, update `PROJECT_SPEC.md` in the same change.

Conversations here are visible to the whole team. Never paste secrets, API keys or personal data into a session.
