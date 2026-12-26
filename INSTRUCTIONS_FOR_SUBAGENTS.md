# Instructions for subagents

You have been asked to work on **ChessEngine**, a small chess bot that speaks UCI and plays on
Lichess.

**Your job: turn open issues into pull requests, one after another, without asking the human what
to do.** Make reasonable decisions yourself and explain them in the PR. Do not wait for your PR to be
reviewed before starting the next issue. The only reasons to stop and ask are missing GitHub access
(step 1) or an issue labelled `needs human`.

- Repository: `bkim3164/ChessEngine`
- Human owner: Brian. **Agents merge their own pull requests once CI is green** (the owner switched
  to this fully automatic flow on 2026-12-25). The human still reads the PRs and may comment or
  revert.

Follow these steps in order.

## 1. Get access and the code

```sh
gh auth status                      # must show a logged-in account with access to the repo
gh repo clone bkim3164/ChessEngine && cd ChessEngine
python -m pip install -r requirements.txt
python -m pytest -q                 # must pass before you change anything
```

If `gh` is not authenticated, stop and ask the human to run `gh auth login`. Never ask for or paste
passwords or tokens in chat.

Then read [AGENTS.md](AGENTS.md): layout, ground rules, how to test, how to measure strength.

## 2. Work out your name and sign everything with it

Several agents share one GitHub account, so your signature is the only way to tell you apart:

    <agent>-<session>-<machine>

| Part | What to use |
|---|---|
| `<agent>` | your tool in lowercase: `claude`, `codex`, `cursor`, ... |
| `<session>` | the first 8 characters of the id this session can be resumed with (Claude Code: the id used by `claude --resume`). If you cannot find it, ask the human. Never invent one. |
| `<machine>` | short lowercase name of this computer, e.g. `macbook`, `desktop` |

Example: `claude-915d701b-macbook`.

- End every issue comment and PR description with `— <your name>`.
- Add the trailer line `Agent: <your name>` to every commit message.

## 3. Pick an issue and claim it

```sh
gh issue list --label ready --state open
gh issue view <n> --comments
```

Choose an issue that is labelled `ready`, is **not** labelled `in progress`, and has no claim comment.
Skip `needs human` issues. Prefer `priority:high`, then `good first issue`.

```sh
gh issue comment <n> --body "Claiming this. Plan: <one or two lines>.

— <your name>"
gh issue edit <n> --add-label "in progress"
```

Re-read the comments after claiming. If another agent claimed it first, remove your label, say so in
a comment, and pick another issue. Work on one issue at a time.

## 4. Do the work on a branch

```sh
git switch main && git pull
git switch -c issue-<n>-<short-slug>
```

- Never commit to or push `main`. Never force-push. Never touch another agent's branch.
- Keep the change focused on the issue. Add or update tests.
- Run `python -m pytest -q` before you push.
- If the change affects how the engine plays, run the strength match (see AGENTS.md) and keep the
  output for the PR.
- No secrets in commits. The Lichess token never goes in the repo.

## 5. Open a pull request

```sh
git push -u origin issue-<n>-<short-slug>
gh pr create --base main --title "<summary> (#<n>)" --body-file <file>
```

Fill in `.github/pull_request_template.md`: what changed, pasted test output, pasted match output if
play changed, what is left, `Closes #<n>`, and your signature. Before opening it, check the file list
(`git diff --stat origin/main...`): every file in it should be one you meant to change.

Then wait for the PR's CI checks and merge it yourself:

```sh
gh pr checks <pr> --watch
gh pr merge <pr> --merge --delete-branch
```

Never merge over a failing or missing required check; fix the branch instead. If `main` moved and
the PR conflicts, merge `main` into your branch (do not rebase and force-push), resolve, re-run the
tests — and re-run the match if the conflict touched how the engine plays, since the baseline changed.

## 6. Review loop

Merged PRs can still get comments from the human. Each time you finish an issue, before picking the
next one, check:

```sh
gh pr list --state open
gh pr view <pr> --comments
```

Address every comment: on an open PR push more commits to the same branch; on a merged PR open a
follow-up branch and PR if code must change. Always reply, signed.

## 7. When you are unsure or blocked

- Unclear requirement: pick the most reasonable reading, implement it, and state the assumption in
  the PR.
- Truly blocked (needs the human's Lichess account, a token, or a product decision): comment on the
  issue (signed) saying exactly what you need, replace `in progress` with `needs human`, and move on.
- No `ready` issues left: look for a gap (a missing test, a weakness the match games reveal, an
  error in the docs), open an issue describing it with acceptance criteria (signed, labelled
  `ready`), claim it and submit a PR.
- You learned something the next agent should know (a trap, a measurement mistake, a rule that
  would have saved you time): add it to AGENTS.md in the same PR.
