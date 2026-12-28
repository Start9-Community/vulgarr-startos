# AGENTS.md

This is a StartOS service-package repository — it builds a `.s9pk` for StartOS.

Develop it inside a StartOS packaging workspace created by `start-cli s9pk init-workspace`,
which provides the packaging guide and agent context one level up. If you're reading this in a
bare clone with no workspace, the full guide is at <https://docs.start9.com/packaging>.

- `startos/password.ts` must produce the format Vulgarr's `verify_password` reads.
- Change Vulgarr's database only in `image/startos_setup.py`, through Vulgarr's own functions. Run it through `/entrypoint.sh`, or the files it creates belong to root.
- Never write `app.db` from `image/clean_subs.py`, and don't start it through `/entrypoint.sh`: that script chowns `/data` under the running server.
- Never change `sharedVolumePath`: Radarr and Sonarr mount each shared volume at the same path, and Vulgarr opens files by the path they report.
- The Clean track language (`vol`) must stay a language Jellyfin lists and movies don't use. `instructions.md` names it.
- `make` runs `tests/clean_subs`. `tests/test_*.py` cover the patches: copy them into upstream's `tests/` and run them there in the built image. `tests/smoke.sh IMAGE` runs the image as `startos/main.ts` does and processes a generated clip; keep the two in step.
