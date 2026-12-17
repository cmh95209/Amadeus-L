# Contributing to Amadeus (collab repo)

Thanks for helping. This private repo is where trusted contributors and the maintainer share the newest
working build of Amadeus.

## Branches
- **`dev`** is the shared bleeding-edge build. Everything finished, released or not, is merged here.
  Only the maintainer merges into `dev`; please never push to it directly.
- **Your own branches** are yours: make as many as you like (for example `live2d/head-angles`), push as often
  as you want, keep them rough while you experiment, and merge `dev` into them whenever you want the latest
  work. Combining your own branches is fine too.
- **`docs`** holds design notes and the developer reference. Read only; it never goes into a release.

## Getting your work into `dev`
1. Merge the latest `dev` into your branch and check it still runs.
2. Open a pull request from your branch **into `dev`**. A draft PR early on is welcome, so we can follow
   along and comment while you work.
3. The maintainer reviews and tests it, then merges it into `dev`. The PR then shows as merged on its own.
   Nothing is merged with the GitHub button.
4. Released versions of Amadeus are published separately from finished work; your commits keep your name.

## Running and testing
- Run your own copy of the app with your own connection and keys. Never connect to anyone else's install,
  and never commit keys, settings files from `backend/data/`, or chat/memory data.
- Page: in `frontend`, `npm ci`, then `node tests/run.mjs` and `node node_modules/typescript/bin/tsc -b`.
- Backend: targeted tests with `python -m pytest backend/tests/<test_file>.py -q`.
- Check your change in at least English, Japanese and Chinese display.

## House rules
- New features live in their own module with a `TUNABLES` block at the top.
- No rules that match words in one language; the app runs in many languages.
- It has to work well on the built-in local model (slow 6 GB graphics cards), not only on cloud models.
- Keep test data and examples generic: no real names, places or usernames.
- Language files (`frontend/src/lang/*.json`): add new lines without re-sorting, and fill every language.
- Commits: short imperative subject (`fix: ...`, `feat: ...`) and a short bullet body. Line endings LF.

## Licence
Amadeus is licensed under AGPL-3.0-or-later with a Live2D exception (see `LICENSE`). By opening a pull
request you agree that your contribution is released under the same licence.
