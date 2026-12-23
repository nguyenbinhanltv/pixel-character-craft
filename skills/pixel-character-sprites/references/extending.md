# Adding poses, sizes and styles

Edit the skill's source repository, not an installed copy. Run the tests there afterwards.

## A new animation

Add an entry to `cycles` in `assets/poses.json`. Cards, prompts, checks and exports pick it up from there.

```json
"kick": {
  "group": "combat", "fps": 12, "loop": false, "wide": true, "hit_frame": 2,
  "label": "front kick: ready, chamber, kick, recover",
  "keys": [
    {"legs": [{"fwd": -0.1}, {"fwd": 0.1}], "arms": [{"swing": 30, "elbow": 80}, {"swing": 40, "elbow": 80}]},
    {"bob": -0.04, "legs": [{"fwd": 0.2, "lift": 0.5}, {"fwd": 0.0}]},
    {"lean": -12, "legs": [{"fwd": 0.8, "lift": 0.6, "toe": 40}, {"fwd": 0.0}]},
    {"bob": -0.05, "legs": [{"fwd": 0.1}, {"fwd": -0.1}]}
  ]
}
```

- `keys` has one pose for each frame. Use 4, 6 or 8 frames, so that the grid has no empty slots.
- The text after the colon in `label` names the frames in the prompt, one name for each key.
- `wide` selects the larger cell. Use it when limbs or a weapon reach far out.

Pose fields. Lengths are fractions of the leg length and angles are degrees. Left out: `elbow` 16, `head_lean` 0.6 x `lean`, `side` the profile's own stance, `aim` 90, weapon `length` 1, everything else 0.

| Field | Meaning |
|---|---|
| `bob`, `rise`, `slide` | body down or up with the feet planted; whole figure off the ground; whole figure forward |
| `lean`, `head_lean`, `twist` | bend forward from the hips; angle of the head from the hips, keep it near `lean`; left shoulder forward |
| `pitch`, `roll` | rotate the whole body: + falls forward; + tips to the character's right |
| `lying: true` | on the back, resting on the ground; replaces `pitch` and `rise` |
| `legs: [right, left]` | `fwd`, `lift`, `side`, and `toe` (+ is up) |
| `arms: [right, left]` | `swing` (0 down, 90 forward, 180 up), `elbow`, `out` (sideways), `in` |
| `weapon` | `hand`, `aim` (0 down, 90 forward, 180 up, 270 back), `out`, `length` |

The pose must stay readable from every direction, not only from the side.

## A new size

Add a profile to `assets/profiles.json`. Copy the closest one and scale `cell`, `foot_y`, `height`, `slot` and the `rig` values together. The face description must fit the head: at 32 px an eye is one or two pixels.

## A new style reference

Put a transparent PNG of one character at true pixel size in `assets/starters/`. The file name becomes the `--style` name. Record its origin and licence in `THIRD_PARTY_NOTICES.md`.
