# REA: nb3-pixel-character-craft

**English** · [Tiếng Việt](rea-nb3-pixel-character-craft.vi.md)

- **Source:** <https://github.com/cayden970207/nb3-pixel-character-craft>, commit `519beae` (2026-12-18), read on 2026-12-23.
- **Scope:** all of `SKILL.md`, the README, 2 reference files, 6 Python scripts, the viewer, the JSON files, 11 commits, 3 issues and 1 open PR. Only some of the pictures were viewed.
- **How it was checked:** the scripts were run again on a copy, the repository's own pose cards were fed through its extractor, and the cards were then damaged on purpose (JPEG, offset, grid drift, transparent background).
- **Not done:** no real image model was called. The quality of new pictures from a model is `[UNVERIFIED]`.

## What the original does

An image model draws the character over "pose cards" (grey mannequins on a magenta background). Python scripts sample the returned picture into real pixels, mirror it to get every direction, and assemble the sprite sheet.

```text
pick a style -> draw the base character (ref1) -> draw over the pose card (ref2) -> sample pixels -> mirror and assemble the sheet -> QC
```

| Part | Size | Content |
|---|---|---|
| `SKILL.md` | 18 KB | the workflow, mixed with release notes and promotion |
| `references/` | 26 KB | 10 prompt templates, an engine import guide |
| `tools/` | 6 scripts, about 3,600 lines | mannequin generation, extraction, frame stabilising, sheet assembly |
| `mannequins/` | 6.8 MB | ready-made pose cards |
| `starters/`, `samples/` | 8.5 MB | sample styles, showcase pictures |
| `viewer/` | 84 KB | an animation viewer page with a Chinese interface |

## Core capabilities

1. **The pose card decides the motion.** The model only "dresses" the mannequin, so the gait does not depend on the prompt. This is the best idea in the repository.
2. **A small 3D rig written in NumPy.** Running it again gives the same result down to the pixel, and it includes a four-legged rig controlled by sliders.
3. **Sampling on a virtual grid.** With the 2x4 layout and a clean picture, the result matches pixel for pixel.
4. **Mirrored directions:** draw 5 directions to get 8, or 3 to get 4.
5. **The pilot gate:** approve one direction before paying for the others.

## Hidden assumptions

| Assumption | Reality |
|---|---|
| The agent can call Nano Banana 3 | There is no model ID, call or availability check. Claude Code has no built-in image tool; Codex has one but cannot choose the size. |
| The machine has `uv` and a network | The test machine had no `uv`. Codex blocks the network by default. |
| The picture comes back in the right aspect ratio on solid magenta | A model may return a transparent PNG, a JPEG or another ratio. |
| The skill folder is writable | Both agents protect it. |
| The character is symmetrical | Mirroring moves weapons, scars and the light to the other side. |
| The character wears no pink or purple | The background remover deletes those colours. |

## Failure modes

Level A: reproduced here. Level B: seen in the code or run by an audit agent.

| # | Failure | Evidence | Level |
|---|---|---|---|
| 1 | Side-view jumps are pressed to the ground | `extract_nb3_strip.py:580` pins the lowest point of every frame to `foot_y`; foot rows 58/55/53/58 become 59/59/59/59 | A |
| 2 | Action pose cards have the wrong size | The cards are drawn on a 128x72 grid but the extractor reads 160x90; a 43 px person becomes 54 px | A |
| 3 | The 1x4 path misplaces frames | Lines 269-276 realign each frame by its body; frames move sideways by up to 6 px while `leak` reports 0 | A |
| 4 | A transparent PNG becomes a black block | `convert("RGB")` drops the alpha channel; exit 0, `leak` 0 | A |
| 5 | Pink and purple clothes are deleted | Lines 54 and 147; recolouring the mannequin's limbs to pink `#FF69B4` loses 35% of the pixels, `leak` 0 | A |
| 6 | The QC cannot be trusted | 16 of 19 kinds of deliberate damage still pass; 10 of the repository's own 32 samples fail | B |
| 7 | One empty frame crashes the QC | `stabilize_strip.py:97`, `IndexError`; the title of open PR 1 mentions this bug too | A |
| 8 | Mirrored directions are half a stride out of step | Mirroring swaps the left and right legs but the frame order stays the same, so the character "changes legs" when it turns. The match with the truly drawn direction is 0.79 to 0.85; moving it by 4 frames gives 1.00 | A |
| 9 | Walk, run and idle overwrite each other | The file names do not contain the animation | B |
| 10 | The 64 px cell is too tight | The studio mannequin reaches almost to the edge, with no room for hair or a hat | A |
| 11 | The generator runs on macOS only | `build_mannequin_library.py:728` hard-codes the STHeiti font | B |

The sources also disagree with each other: `foot_y` of `side_chibi_64` is 58 in the mannequin script but 59 in the extractor and the documentation, the number of archetypes and starters differs between sections, and one example command in the README fails (`--tail curly_loop`).

The original has **no** combat, turnaround workflow, instructions for installing it in the right place for Claude Code, or engine export files.

## Measurements on existing pictures

The original contains 4 large design pictures (`samples/styles/ref1_*.png` and `samples/modern_boy/ref1_modern_boy.png`, 1344x756). Their pixel grid is very regular: exactly 5.25 px per art pixel, which is 256x144.

- With this correct grid, the new extractor recovers the silhouette almost completely (IoU from 0.9997), and fewer than 0.2% of the pixels are clearly off in colour.
- With a wrong grid, the measured softness is about 0.8 instead of 0.1. The new QC uses this gap to detect pictures that do not fit the grid.
- Because pictures at 5.25 px still read well, the new skill's minimum is 5 px per art pixel.

## Lessons from the git history

- `--lock-head` was recommended and then demoted 8 hours later, because the head became as stiff as a "chicken head".
- The symmetrical bob was on by default and then turned off, because it also lifted the supporting foot.
- Two calls of 4 frames were replaced by one call of 8 frames, which is cheaper and leaves less mismatch between the halves.
- The studio mannequin was enlarged, but the action cards and most sample pictures were not made again.

Conclusion: do not correct the motion after drawing, and give every number exactly one source.

## Keep, upgrade, drop

| Decision | Content |
|---|---|
| **Keep** | The pose card idea; the rig's maths (at the time it was moved, 1,152 of 1,152 human silhouettes matched, and 768 of 768 animal frames matched pixel for pixel); mirrored directions; the pilot gate; colour-coded limbs; the prompt rules learned from real failures |
| **Upgrade** | Four extractors become one; the QC compares each frame with its own mannequin; cards are made when needed and come with a grid description file; 10 prompt templates become 2 plus 1 shared set of rules; the background colour is chosen to suit the character; alpha is read; the phase is corrected when mirroring; idle no longer lifts the feet off the ground (so 336 of 384 idle frames now differ from the original, while walk and run still match) |
| **New** | Combat, turnaround, Godot and Aseprite JSON export, the `next` workflow, an installer for both agents, tests |
| **Drop** | Ready-made cards, showcase pictures, the viewer, `--lock-head`, `--stabilize`, the `uv` dependency, names of commercial games in prompts, release notes in `SKILL.md` |

## Licences

- The original code and documentation: MIT. `mannequins/` and `samples/`: CC0.
- `starters/` is **not** named in the LICENSE file; only the README and `STARTER_CATALOG.json` say that it is CC0. The new skill therefore takes only 8 sample styles that are in `samples/`.
- The 青云 characters (`samples/xianxia_showcase/` and `cn_xianxia` in `studio_64` and `heroic_128`) are not used, because the name matches the game 青云仙镇, which the original uses as its benchmark. `chibi_wuxia` and `cozy_wuxia` are different characters.

The full credits are in [THIRD_PARTY_NOTICES.md](../skills/pixel-character-sprites/THIRD_PARTY_NOTICES.md).
