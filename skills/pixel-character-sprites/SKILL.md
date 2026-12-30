---
name: pixel-character-sprites
description: Create pixel-art game character sprite sheets from an idea or a reference picture. Use for walk, run, idle, attack, hurt, death, cast and emote animations, 8-direction isometric, 4-direction top-down and side-view characters, turnarounds, and four-legged pets, exported as PNG with Aseprite JSON and Godot SpriteFrames. Builds pose cards and prompts for an image model, then extracts true pixels, checks every frame and assembles the sheet. Do not use for tilesets, UI icons, scenery, portraits, 3D models or editing an existing finished sheet.
license: Apache-2.0
metadata:
  author: nguyenbinhanltv
  version: "1.0.0"
  short-description: Pixel-art character sprite sheets with checked animation frames
---

# Pixel character sprites

An image model draws the character over grey mannequin pose cards. The bundled tool makes the cards and prompts, turns each returned picture into real pixels, checks it, and builds the sheets. The tool cannot draw; pictures come from an image tool or from the user.

## Ground rules

- Run `python3 scripts/pixelchar.py`, with the path resolved against the folder that contains this file. Keep the working directory in the user's project and put the job there, for example `sprites/knight`. Never write inside the skill folder.
- `next` decides the order of work. Do what it returns, then run it again. Do not invent grids, prompts or frame positions.
- Answer in the user's language. Write `--character`, `--weapon` and `--note` in English.
- Generating pictures can cost the user money or quota. Before the first one, say how many are needed (`images_left`) and how they will be made.
- Never hand over a raw model picture as a sprite, and never fake one by drawing it with code. If no picture can be made, stop at the prompts and cards and say so.

## Start

```bash
python3 scripts/pixelchar.py doctor
python3 scripts/pixelchar.py setup sprites/knight --character "young knight, short brown hair, steel armour, blue cape" --view topdown4 --profile studio_80 --cycles idle,walk,attack_slash --weapon "short sword"
python3 scripts/pixelchar.py next sprites/knight
```

Pass only what the user said or clearly implied. `next` returns `ask` for the rest. If `doctor` exits with code 3, show the user its `fix` commands and get their agreement before installing anything.

Read [references/options.md](references/options.md) when choosing a view, size, animation, pet body, weapon or background colour.

## Loop

Act on the `action` that `next` returns:

| action | What to do |
|---|---|
| `ask` | Ask the user the listed questions in one message, with the suggestions. Save the answers with `setup`. Do not guess: each one changes how many pictures are needed. |
| `generate` | Fulfil every entry in `requests` (below), then run `next`. |
| `regenerate` | The picture failed a check. Tell the user why in one line, generate again from the updated request, then run `next`. If there is a `run_first` command, run that instead and then `next`. `other_background` is for a colour conflict that repeats: it redraws every picture it names, so ask the user first. If `ask_user_first` is true, stop and ask how to go on. |
| `review` | Open every file in `show` and look at it. The PNG has all frames above their mannequins; the GIF is for the user, since your viewer may show only its first frame. Add your own remarks. Run `approve` only after the user agrees, otherwise change it as described below. |
| `build` | Run `build JOB`, then report as described under Finish. |

### Fulfil a request

Each request has `prompt_file`, `images` (in order), `aspect`, `size` and `save_as`.

1. With an image tool that accepts reference pictures, send the full text of `prompt_file` and all `images` in the given order. Save or copy the result to `save_as`; `.jpg` and `.webp` also work.
2. Without one, hand over: give the user the prompt, the pictures to attach in order, the aspect, the size and the `save_as` path. Then wait.

Read [references/image-models.md](references/image-models.md) before the first request. It covers which tools qualify, output sizes, and `--target` for tools without a size setting.

### Review with your own eyes

The checks measure the grid, scale, position, facing, frame order and repeated frames. They cannot judge likeness. Look for a changed face, hair or outfit, a face on a back view, swapped left and right limbs, a missing weapon, a glow around the figure, and stray marks. Read [references/troubleshooting.md](references/troubleshooting.md) for the note that fixes each one, or when a check fails twice.

Review the pilot's motion as well as its frames. It is the last cheap moment to change the design, because every later direction copies it.

### Change something

- The drawing is wrong: `redo JOB STEP --note "..."`. Notes add up, so write only the new correction; `--note none` drops them.
- The character should look different: `setup JOB --character "..."` with the full new description, then `redo JOB design`.
- Redoing the design sets aside every picture that copied it, and some settings make finished pictures unusable. `setup` then stops and names them. Tell the user how many pictures have to be drawn again before you use `--force`. `dropped_notes` lists corrections that were written for the old look; repeat those that still apply. Nothing is deleted: old pictures move to `raw/rejected/`.

## Finish

`build` writes to the job's `out/`: one PNG and one JSON for each animation, a Godot `.tres`, and `report.json`. Exit code 2 means that some animations were left out; `skipped` names the pictures they need. `outdated` names files of earlier builds that this one did not replace; they stay in `out/`, so tell the user not to use them.

Look at the files in `preview/` before you report. Then tell the user:

- which sheets exist, with cell size, pivot, directions and frame rate;
- every warning in the report, in plain words;
- which directions are mirrored, because a weapon, scar or badge changes sides there (`setup JOB --no-mirror` draws them instead, at the cost of more pictures);
- that the art is AI-generated.

Read [references/engines.md](references/engines.md) when the user wants to import the sheets into a game engine. To add a pose, size or style, read [references/extending.md](references/extending.md).
