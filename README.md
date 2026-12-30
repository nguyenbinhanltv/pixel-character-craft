# pixel-character-sprites

**English** · [Tiếng Việt](README.vi.md)

A skill for **Claude Code** and **Codex** that turns a description or a reference picture into animated pixel-art sprite sheets, ready to use in a game.

An image model draws the character over pose cards. The skill does the rest: it makes the cards and prompts, turns the pictures into real pixels, checks every frame, assembles the sheets, and exports PNG, Aseprite JSON and Godot `.tres`.

- **Views:** 4-direction top-down, 8-direction isometric, side view
- **Characters:** 5 human sizes in cells from 32 to 128 px (the character is about 24 to 88 px tall), and four-legged animals
- **Animations:** idle, walk, run, jump, slash, cast, guard, hurt, death, 6 emotes, and a turnaround

> The skill cannot draw by itself. Codex has a built-in image tool (not on the Free plan). Claude Code has none, so the agent gives you the prompt and the pictures to attach, and you create the image in another app.

## Install

You need Python 3.9 or later.

```bash
git clone https://github.com/nguyenbinhanltv/pixel-character-craft.git && cd pixel-character-craft
```

This command installs the skill for both agents and creates a private Python environment with NumPy and Pillow:

```bash
scripts/install.sh --deps
```

| To | Command |
|---|---|
| Install for Claude Code only (`~/.claude/skills/`) | `scripts/install.sh --agent claude` |
| Install for Codex only (`~/.agents/skills/`) | `scripts/install.sh --agent codex` |
| Install for Codex in `~/.codex/skills/` | `scripts/install.sh --agent codex --codex-home` |
| Install into one project (`.claude/skills/` and `.agents/skills/`) | `scripts/install.sh --project PATH` |
| Preview without changing anything | `scripts/install.sh --dry-run` |
| Remove from your account | `scripts/install.sh --uninstall` |
| Remove from a project | `scripts/install.sh --project PATH --uninstall` |

An account install uses symlinks, so `git pull` is enough to update it. A project install copies the files; run the command again to update them. The script never overwrites anything that it did not install.

Install in one place only: for your account **or** for a project. With both, Claude Code uses the account copy and Codex lists the skill twice.

Codex still reads `~/.codex/skills/`, but its documentation now names only `~/.agents/skills/`. Use one of the two, not both.

## Quick start

Open a new session in your game's folder and call the skill:

| Agent | Type |
|---|---|
| Claude Code | `/pixel-character-sprites make a knight with a blue cape, top-down, with a walk and a sword slash` |
| Codex | `$pixel-character-sprites make a knight with a blue cape, top-down, with a walk and a sword slash` |

The agent asks for whatever is missing, tells you how many pictures are needed, and stops twice for your approval: at the character design and at the first animation. The results are in `out/` inside the job folder.

### Run it by hand

```bash
python3 skills/pixel-character-sprites/scripts/pixelchar.py setup sprites/knight --character "young knight, blue cape" --view topdown4 --profile studio_80 --cycles idle,walk
```

```bash
python3 skills/pixel-character-sprites/scripts/pixelchar.py next sprites/knight
```

`next` always tells you what to do next. Use `--help` to see the other commands and `list` to see the options.

## Tests

```bash
tests/run.sh ~/.local/share/pixel-character-sprites/venv/bin/python
```

```bash
~/.local/share/pixel-character-sprites/venv/bin/python tests/dry_run.py
```

The second command runs three complete sample jobs (turnaround and idle, combat, missing settings) with a simulated image model. It proves that the pipeline works, not how good a real model's pictures are.

## Common problems

- **The skill does not show up:** open a new session. In Codex, try `/skills`.
- **Codex keeps asking for permission:** the folder is not a git repository, so Codex runs in read-only mode. Run `git init`.
- **NumPy or Pillow is missing:** run `scripts/install.sh --deps` again in your own terminal.

## Documentation

- [Analysis of the original repository](docs/rea-nb3-pixel-character-craft.md)
- [Rebuild plan and mapping](docs/rebuild-plan.md)
- [The skill](skills/pixel-character-sprites/SKILL.md)

## License

Released under the [Apache License 2.0](LICENSE) by [nguyenbinhanltv](https://github.com/nguyenbinhanltv). You may use, change, share and sell it, in commercial projects too, as long as you keep the license text and the [NOTICE](NOTICE) and say which files you changed. It comes without any warranty.

| Part | License | Copyright |
|---|---|---|
| Code, data and documentation of this repository | Apache 2.0 | 2026 nguyenbinhanltv and contributors |
| The rig, the gait data and parts of the prompts, developed from [nb3-pixel-character-craft](https://github.com/cayden970207/nb3-pixel-character-craft) | MIT | 2026 nb3-pixel-character-craft contributors |
| Sample characters in `assets/starters/` and the test picture, from the same project | CC0 1.0 | None (public domain) |

The license covers this repository, not the pictures that you make with it. For those, check the terms of your image model. The [third-party notices](skills/pixel-character-sprites/THIRD_PARTY_NOTICES.md) list the origin of each part.
