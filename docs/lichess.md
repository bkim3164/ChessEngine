# Connecting the engine to Lichess

The engine plays on Lichess through [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot),
which speaks the Lichess API on one side and UCI on the other. The engine honours the clock
(`wtime`/`btime`/`winc`/`binc`) since #2, so it is safe to play timed games.

Everything below except steps 1–3 is already prepared in this repo. **The API token never goes
into this repository** — `.gitignore` covers `config.yml`, and the token lives only in your local
lichess-bot folder.

## 1. Create the bot account (human, once)

1. Create a **new** Lichess account at <https://lichess.org/signup>. It must never have played
   a game — accounts with games cannot become bots.
2. While logged in as that account, create a personal access token with the **`bot:play`** scope:
   <https://lichess.org/account/oauth/token/create?scopes%5B%5D=bot:play&description=lichess-bot>.
   Copy the token somewhere safe; Lichess shows it only once.
3. Upgrade the account to a bot (irreversible for that account):

   ```sh
   curl -d '' https://lichess.org/api/bot/account/upgrade -H "Authorization: Bearer YOUR_TOKEN"
   ```

   (lichess-bot can also do this for you later with `python lichess-bot.py -u`.)

## 2. Install lichess-bot (next to this repo, not inside it)

```sh
cd ..                                                    # sibling of ChessEngine/
git clone https://github.com/lichess-bot-devs/lichess-bot
cd lichess-bot
python -m pip install -r requirements.txt
```

## 3. Configure it to run this engine

```sh
# from the lichess-bot folder; use copy on Windows
cp ../ChessEngine/docs/lichess-bot.config.example.yml config.yml
```

Then edit `config.yml` and paste your token into the `token:` field. The example config points
lichess-bot at `ChessEngine/scripts/run_engine.bat` (Windows). On Linux/macOS change
`engine.name` to `run_engine.sh`. If the repos are not siblings, fix `engine.dir`.

The launcher scripts just start `python -m engine` from the repo root; the engine needs no
install step beyond `python -m pip install -r requirements.txt` in ChessEngine.

## 4. Run it and play a game

```sh
python lichess-bot.py -v        # -v for verbose logging on the first run
```

Log in to Lichess with your normal account, open the bot's profile and send it a challenge
(standard chess; casual or rated — the example config accepts both). The bot accepts, and the
engine's moves appear with `info depth ... score cp ...` lines in the lichess-bot log.

## Notes and limitations

- The engine speaks minimal UCI: `uci`, `isready`, `ucinewgame`, `position`, `go`, `quit`.
  It ignores `setoption` (it has no options) and does not support `stop` or pondering —
  keep `ponder: false` in the config.
- Time is budgeted as clock/30 + increment/2 with a 25 ms I/O margin (see AGENTS.md). Bullet
  with zero increment is risky on a slow machine; start with blitz or rapid.
- `challenge.variants` must stay `[standard]`; the engine knows nothing about variants.
