# Engine import

`out/` holds `NAME_CYCLE.png`, `NAME_CYCLE.json` for each animation and one `NAME.tres`.

- Each row is a direction, in the order of `meta.sprite.directions` in the JSON. Each column is a frame.
- `meta.sprite` also has `cell`, `pivot`, `fps`, `loop`, `mirrored` and, for attacks and spells, `hitFrame` (counted from 0).
- `pivot` (`x`, `y`) is the point on the ground under the body, in pixels from the cell's top left. Toes may reach a few pixels below it in top-down and isometric views. That is correct; do not trim it.
- Wide animations have a larger cell but the same scale. Align animations by pivot, never by the cell's corner or centre.

Turn off filtering and compression in every engine, and scale by whole numbers.

These imports follow each engine's documented file formats. They have not been run in the engines themselves.

## Godot 4

Copy the PNG files and the `.tres` into the same folder, then assign the `.tres` to `AnimatedSprite2D.sprite_frames`. Animations are named `walk_SE`, `idle_S` and so on. Set the project's default texture filter to Nearest. With `centered` on, set for each animation `offset = Vector2(cell / 2 - pivot.x, cell / 2 - pivot.y)`.

## Phaser 3

The JSON is in Aseprite format with index names.

```js
this.load.aseprite('knight_walk', 'knight_walk.png', 'knight_walk.json');
// in create():
this.anims.createFromAseprite('knight_walk');
const { pivot, cell } = this.cache.json.get('knight_walk').meta.sprite;
sprite.setOrigin(pivot.x / cell, pivot.y / cell).play({ key: 'walk_SE', repeat: -1 });
```

`repeat` must be set by hand; use `-1` when `loop` is true. Animation names are the same for every character, so with several characters pass the sprite as the third argument of `createFromAseprite` to keep them local to it.

## Unity

Import the PNG as Sprite (2D and UI), Sprite Mode Multiple, Filter Mode Point, Compression None. Slice by cell size. Use a custom pivot, normalised from the bottom left: `(pivot.x / cell, 1 - pivot.y / cell)`. Sort by the pivot for top-down games.

## Other engines

Cut the sheet on a plain grid of `cell` pixels. Frame time in milliseconds is in `frames[].duration`.
