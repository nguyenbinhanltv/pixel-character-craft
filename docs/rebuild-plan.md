# Rebuild plan

**English** · [Tiếng Việt](rebuild-plan.vi.md)

## Before the rebuild

The working folder `pixel-character-draft` was **empty**: it had no files and was not yet a git repository. The target repository on GitHub, `pixel-character-craft`, was empty too. There was nothing to keep, refactor or move, so this is a new build. The "old" column of the mapping is therefore the reference repository.

## Principles

1. **One source of truth.** Every number lives in exactly one JSON file in `assets/`. Tests compare the documentation with the data.
2. **One skill for both agents.** Both use the same folder, `skills/pixel-character-sprites/`; neither has a version of its own. The only difference is `agents/openai.yaml`, a file that Claude Code ignores.
3. **A thin `SKILL.md`.** The script decides the next step through the `next` command; the agent reads a reference only when it needs one.
4. **No tie to an image provider.** The skill makes the prompts and cards. The pictures come from the agent's own tool or from the user.
5. **Better to report an error than to return a broken picture.** The extractor and the QC read the grid from the file that comes with the card, so their sizes cannot drift away from the card.

## Structure

```text
pixel-character-craft/
├── README.md                     Vietnamese version: README.vi.md
├── LICENSE
├── docs/                         the REA and this plan; Vietnamese versions: *.vi.md
├── scripts/install.sh            installs, updates and removes for both agents
├── skills/pixel-character-sprites/
│   ├── SKILL.md                  shared entry point
│   ├── agents/openai.yaml        display name in Codex
│   ├── assets/                   sizes, poses, species, prompts, sample styles
│   ├── references/               read when needed
│   └── scripts/
│       ├── pixelchar.py          the only command that the agent calls
│       └── pxc/                  rig, cards, extraction, QC, sheet export
└── tests/                        tests and dry runs with a simulated image model
```

The name `pixel-character-sprites` says what the skill does, because recent Codex versions show the model only the skill's name by default.

## Mapping

| `nb3-pixel-character-craft` | This repository |
|---|---|
| `SKILL.md` (192 lines) | A short `SKILL.md` plus the `next` command |
| `references/prompt-templates.md` | `assets/prompts/*.txt` and `references/troubleshooting.md` |
| `references/engine-import-guide.md` | `references/engines.md` plus Godot and Aseprite JSON export |
| `tools/build_mannequin_library.py`, `build_side2_mannequins.py` | `pxc/raster.py`, `pxc/human.py`, `assets/profiles.json`, `assets/poses.json` |
| `tools/build_quad_mannequins.py` | `pxc/quadruped.py`, `assets/species.json` |
| `tools/extract_nb3_strip.py` (4 code paths) | `pxc/extract.py` (1 code path) |
| `tools/stabilize_strip.py` | `pxc/qc.py`; frame shifting is gone |
| `tools/assemble_sheet.py` | `pxc/sheet.py`, `pxc/job.py` |
| `mannequins/` (6.8 MB) | `pxc/cards.py` makes the cards when they are needed |
| `mannequins/actions/` | Redrawn as pose data in `poses.json` |
| `starters/` | 8 styles in `assets/starters/`, taken from `samples/` |
| `samples/`, `viewer/` | Dropped; each job has pictures and GIFs in `preview/` instead |
| `studio_64` | `studio_80`: the same mannequin in a larger cell, with room for hair |
| None | Combat, turnaround, installer, tests |

## Steps

- [x] Read and measure the original repository, look up both agents' skill rules
- [x] Rewrite the rig as data and compare every frame with the original
- [x] Cards with a grid description file, extractor, QC, sheet export
- [x] The job flow: `setup`, `next`, `approve`, `redo`, `build`
- [x] `SKILL.md`, references, installer, README
- [x] Lint, tests, three dry runs
- [x] Cross-review by several agents, with the confirmed bugs fixed
- [ ] Draw with a real image model, then tune the QC thresholds

## Not verified

- `[UNVERIFIED]` How closely real models follow the pose cards, especially the new combat poses.
- `[UNVERIFIED]` The QC thresholds. They were tuned on simulated pictures; only the grid reading was tried on 4 pictures that ship with the original repository.
- `[UNVERIFIED]` That the skill shows up and runs in Claude Code and Codex. Neither agent's CLI was on the PATH of the build machine; the structure follows the official documentation.
- `[UNVERIFIED]` Import into Godot, Phaser and Unity. The files are written from the format documentation.
