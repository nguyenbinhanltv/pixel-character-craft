# Image models

Facts here were read from vendor documentation on 2026-12-23. Models and sizes change; check the vendor's page when something does not match.

## What the model must support

- Reference pictures: up to three for each request.
- Following a pose card closely. This decides quality more than anything else, and no list can promise it. Judge it on the pilot.
- An opaque output with a flat background, or real transparency. Both work.

## Which route to use

**Codex.** Use the built-in image tool (`$imagegen`). It accepts up to five reference pictures but no size or aspect setting, so run `setup JOB --target auto` first and leave the aspect sentence in the prompt. It saves outside the project; copy the file to `save_as`. The free plan does not include it.

**Claude Code.** There is no built-in image tool. If the session has a connected image tool that accepts reference pictures, use it. Otherwise hand over to the user.

**Hand over.** Give the user a short list for each request: the prompt text, the pictures in order, the aspect, the size and where to save the result. Any app that accepts reference pictures will do. Ask for the original file, not a screenshot or a chat thumbnail.

**Command-line clients.** If the user already has one set up with their own key, it may be used with their agreement. This skill ships no client and never asks for a key.

## Output size

What matters is how many real pixels each art pixel gets. The tool fails below 5 and warns below 7.

| `--target` | For | Sizes the cards are planned for |
|---|---|---|
| `2k` (default) | models with a 2K setting | 2336x1752, 2720x1530, 2048x2048 |
| `1k` | apps that only give 1K files | 1152x864, 1344x756, 1024x1024 |
| `auto` | tools without a size setting | 1536x1024, 1024x1024, 1024x1536 |

A smaller target splits an animation over more cards, so it needs more pictures. `setup` prints the new number. The real file may differ from the plan: the tool measures it and accepts other sizes when the figures still line up with the card.

| Model family | 4:3 | 16:9 |
|---|---|---|
| Gemini `gemini-nano-banana-3`, 2K | 2336x1752 | 2720x1530 |
| Other Gemini image models, 2K | 2400x1792 | 2752x1536 |
| OpenAI `gpt-image` family | flexible, multiples of 16, for example 2048x1536 | 2048x1152 |

Ask for PNG where there is a choice. JPEG works, with slightly shifted colours. The Gemini web app gives 1K files without a paid plan.

## Provenance

Pictures from these vendors carry marks such as SynthID or Content Credentials. Extraction rewrites every pixel, so metadata is lost. Tell the user that the art is AI-generated, and do not present extraction as a way to remove marks.
