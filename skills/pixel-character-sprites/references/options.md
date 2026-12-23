# Choosing options

`python3 scripts/pixelchar.py list` prints every valid name.

## View

| `--view` | Use for | Rows drawn | Rows mirrored |
|---|---|---|---|
| `topdown4` | farm and action RPGs seen from above | S, E, N | W |
| `iso8` | isometric games with eight directions | S, SE, E, NE, N | NW, W, SW |
| `side2` | platformers and fighters | E | W |

## Profile

The cell is the frame size in the finished sheet. Wide animations (jump, combat, cheer, bow, sleep) use a larger cell on the same scale.

| `--profile` | Cell | Body height | Suits |
|---|---|---|---|
| `chibi_32` | 32 | about 24 px | retro and mobile, very low detail |
| `cozy_48` | 48 | about 35 px | farm and town games |
| `studio_80` | 80 | about 57 px | detailed RPG characters; a good default |
| `heroic_128` | 128 | about 88 px | tall tactical or action characters; animations with 6 or 8 frames need two or more pictures for each direction |
| `side_chibi_64` | 64 | about 56 px | side view only, big head |
| `pet_64` | 64 | about 38 px | four-legged animals |

## Animations

- Locomotion: `idle`, `walk`, `run` (8 frames; 4 in `side_chibi_64`), `jump` (6)
- Combat: `attack_slash`, `cast`, `death` (6), `guard`, `hurt` (4)
- Social: `talk`, `wave`, `bow`, `cheer`, `sit`, `sleep` (4)
- Design: `turnaround`, one standing pose for each drawn direction

Add `turnaround` when there are several directions. It is one extra picture at `--target 2k`, and up to five at `1k` or `auto`. Later directions then copy the right view of the character instead of guessing the back from the front.

## How many pictures

One for the design, usually one for a turnaround, then one for each animation and drawn direction. For example `topdown4` with `idle,walk` needs 1 + 2 x 3 = 7. `setup` prints the exact number as `images_total`, and what is still missing as `images_left`. To save cost, start with one animation and add others later with `setup JOB --cycles idle,walk,run`; the list replaces the old one, and finished pictures are kept. The first animation in the list is the pilot, so keep it first.

## Mirroring

West-facing rows are flipped copies of the east-facing ones. That is free, but a weapon, scar, badge or eyepatch changes sides, and so does the light. When the character has such a feature, tell the user before the pilot. `--no-mirror` draws every direction and raises the number of pictures. Finished pictures stay valid, except a turnaround, which has to be drawn again. For walks and runs the tool also shifts mirrored rows by half a cycle, so the same foot keeps leading when the character turns.

## Weapon

`--weapon "short sword"` puts a guide rod in the right hand for `attack_slash`, `cast`, `guard` and `hurt`; dark brown marks where the body covers it. In the other animations the hands stay empty. Use `--weapon none` for bare hands. Describe a sheathed or carried weapon in `--character`.

## Pets

`--profile pet_64 --species cat|dog|piglet|fox` gives the body plan, not the breed; describe breed and coat in `--character`. Adjust anatomy with `--slider NAME=VALUE` (repeatable; 1 resets one, `--slider none` resets all):

| Slider | Range | Example |
|---|---|---|
| `head_scale` | 0.7 to 1.4 | kitten 1.2 |
| `body_length` | 0.6 to 1.4 | dachshund 1.35 |
| `body_chub` | 0.7 to 1.4 | greyhound 0.8 |
| `leg_length` | 0.5 to 1.4 | corgi 0.6 |
| `muzzle_scale` | 0.0 to 1.6 | pug 0.3 |
| `ear_scale` | 0.3 to 2.2 | rabbit-like 2.0 |
| `tail_scale` | 0.0 to 1.5 | bobtail 0.2 |

Pets support `turnaround`, `idle`, `walk` and `run`.

## Background colour

`--key auto` picks magenta, green or blue, whichever the description does not mention. Set it yourself when a reference picture contains colours that the description leaves out. The background colour is removed from the sprite, so clothing close to it would be damaged. When the description changes to a colour close to the background, `setup` picks another one and says which pictures that affects.

## Style

`--style` attaches a small sprite as a style reference (`chibi_*` at 32 px, `cozy_*` at 48 px, `heroic_*` at 128 px). Choose one close to the profile's size. `--style-note` describes a style in words. Describe the look ("muted palette, thick dark outline"), not the name of a commercial game. `--reference PATH` turns the user's own picture into the character; the job keeps its own copy. `none` clears any of these settings.
