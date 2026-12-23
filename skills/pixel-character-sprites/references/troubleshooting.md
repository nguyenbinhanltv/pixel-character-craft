# Troubleshooting

## Failed checks

`next` already adds a correction to the prompt for each failed code. If the same code fails twice, do this:

| Code | Meaning | What helps |
|---|---|---|
| `off_card` | layout ignored, wrong background, or an unreadable file | Attach the pose card last and keep its aspect. Check that the file is the original picture. |
| `low_resolution` | too few real pixels for each art pixel | Ask for a larger size, or set `--target 1k` or `auto` so that the cards hold fewer frames (needs `--force` when pictures exist). |
| `not_pixel_art` | soft blocks, or pixels finer or larger than the card's grid | Ask again. If it repeats, use another model; do not sharpen the picture. |
| `missing_frames` | a figure is empty or missing | Ask again and name the frame. |
| `wrong_scale`, `uneven_scale` | figures larger or smaller than the mannequins | Ask again. Tall hats and hair may cause a harmless warning. |
| `ground_line` | feet above or below the ground | Ask again. For long robes a small warning is harmless. |
| `repeated_pose` | two frames are the same picture | Ask again and name the frames in the note. |
| `wrong_pose` | a frame looks like another frame's pose | Ask again and name the frame. A warning on a loose robe may be harmless; look at the preview. |
| `wrong_facing` | figures look the other way | Ask again. Never fix it by flipping: that also swaps the hands. |
| `frame_shift` | one figure stood beside its mannequin while the others did not | A warning means that it was moved back; check the motion. |
| `colour_shift` | one frame has other colours | Ask again and name the frame. |
| `stray_marks` | loose pixels away from the body | Look for text, a watermark or a spark. Harmless if it belongs to the character. |
| `halo` | an outline lighter than the figure | Ask again; a glow becomes a hard white ring in the game. |
| `old_design` | a picture was drawn from another design | Compare it with the current design, or `redo` it. |
| `clipped`, `touches_slot` | parts reach over the edge or were cut off there | Ask for a shorter weapon, or closer hair and cloth. On the design it can also mean that a hat fits there but not on the animation cards: fix it before you approve. |
| `key_conflict` | the character contains the background colour | Follow `next`: `run_first` switches the background while nothing else is drawn. Later, ask again first; `other_background` switches it and redraws everything named there. On a warning the paint was kept; check its edges. |

After three failures, `ask_user_first` is true. Offer real choices: another image model, a simpler design, a smaller profile, or stopping.

Never edit `cards/`, `frames/` or the sidecar files to get past a check.

## Problems only eyes can see

Use `redo JOB STEP --note "..."`. Notes add up, and the rejected picture stays in `raw/rejected/`. To go back to an earlier design, move it and the pictures drawn from it back to `raw/` under their step names, such as `raw/design.png`, then run `next`.

| What you see | Note to add |
|---|---|
| Face or eyes on a back view | `back of the head only, no eyes, no face` |
| Face, hair or outfit differs from the design | name the detail: `same short brown fringe and blue cape as image 1` |
| Same leg forward in both halves of a walk | `frames 5 to 8 lead with the other leg, as on the card` |
| Legs hidden by a robe | `the robe opens at the front so that both legs are visible` |
| Trousers so dark that the legs merge | `lighter trousers, with a visible outline between the legs` |
| Limbs in card grey | `paint every limb in the character's own colours` |
| Weapon missing or of changing length | `the sword is visible in every frame, with the rod's length` |
| Extra floor, shadow or text | `empty flat background, nothing but the character` |

If one direction keeps failing, add `turnaround` to the animations. Each direction then gets a reference from its own angle.

## Setup problems

- `doctor` exits with 3: packages are missing. Its `fix` lists the commands; they need network access. Codex blocks the network by default, so the user may prefer to run them in a terminal.
- Codex asks for approval before every write: the folder is probably not a git repository, where Codex starts read-only.
- "the job folder must be in the user's project": run from the project folder and use a relative job path.
