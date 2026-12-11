# Geekatplay Retro Game Maker for ComfyUI

Geekatplay Studio - Vladimir Chopine · [geekatplay.com](https://geekatplay.com)

![Three games made from three prompts: a platformer, a dungeon crawler and a vertical shooter](docs/screenshots/banner.png)

A ComfyUI node pack that turns one prompt into a complete, original, playable browser game. Pick a genre and a style, queue the workflow, and get a story, characters with animation, worlds, levels, music and a tested web build you can play by double-clicking `index.html`.

- **Four genres:** run-and-jump platformer, side-view dungeon crawler, vertical scrolling shooter, top-down dungeon crawler.
- **Seven styles:** fantasy, sci-fi, realistic, cartoon, steampunk, spooky, underwater, or "from prompt".
- **Everything runs locally:** a local LLM plans the game, Flux.2 Klein draws it, ACE-Step 1.5 composes the music. No cloud services.
- **Tested before export:** a headless browser plays every level and repairs sections it cannot finish, then tours every screen.

## Games it makes

### Platformer

![Platformer story page](docs/screenshots/platformer-story.png)

| Gameplay | Guardian fight |
| --- | --- |
| ![Platformer gameplay](docs/screenshots/platformer-gameplay.png) | ![Platformer guardian](docs/screenshots/platformer-guardian.png) |

Run, jump, stomp, bump treasure blocks and collect two power-ups across levels built from jump-tested sections: gaps with coin arcs, pillars, plateaus, floating bridges, moving platforms and hazards. The last level of each world ends with a guardian.

### Dungeon crawler

| Exploring | Inventory |
| --- | --- |
| ![Dungeon gameplay](docs/screenshots/dungeon-gameplay.png) | ![Dungeon inventory with paper doll](docs/screenshots/dungeon-inventory.png) |

![Dungeon guardian](docs/screenshots/dungeon-guardian.png)

Rooms joined by doorways: monster halls, ledges, spike traps, haunted crypts and treasure vaults. Chests hold weapons, armor, potions, treasure and the key to the exit door. Five weapons (blade, blaster, piercing laser, bursting throwable and a spirit catcher, the only way to capture ghosts that drift through walls). Helmet, body armor and shield each absorb a hit and show on the inventory paper doll.

### Vertical shooter

| Powered up | Guardian fight |
| --- | --- |
| ![Shooter gameplay](docs/screenshots/shooter-gameplay.png) | ![Shooter guardian](docs/screenshots/shooter-guardian.png) |

The craft flies up while the world scrolls beneath it. Waves of fighters, gunships and ground turrets; power-ups widen the shot and grow the craft through three designs; options add helper drones; bombs clear the screen; a shield blocks one hit. Every world ends with a guardian firing aimed fans and bullet rings.

### Top-down dungeon

| Exploring | Guardian fight |
| --- | --- |
| ![Top-down gameplay](docs/screenshots/topdown-gameplay.png) | ![Top-down guardian](docs/screenshots/topdown-guardian.png) |

The dungeon crawler seen from above, in the style of classic 8-bit home computer games: a map of rooms joined by doorways, walked and aimed in eight directions. Monster halls, pillar rooms, wall-stub mazes, floor traps, haunted crypts and treasure vaults; the same weapons, chests, keys, potions, armor and inventory as the side-view crawler. Shots home in on a monster within a few degrees of where the hero faces. Every dungeon ends with a guardian that fires rings of orbs.

### Characters

![Generated heroes and guardians](docs/screenshots/characters.png)

Heroes, enemies and guardians are drawn once and animated from that drawing (idle, run, jump, fall, hurt, attack and defeat for the hero), so a character stays the same across every state. Shooter crafts are drawn from above, nose up.

## The workflow

Six stage nodes, each with its own preview:

| Stage | Node | Preview |
| --- | --- | --- |
| 1 | Story & Game Plan | Title, hero, items, story pages, every world with enemies, guardian and taunt, level ideas, ending and interface text. |
| 2 | Level Design | A map of every level and the level list. |
| 3 | Characters & Animation | Each character's drawing beside its animation states. |
| 4 | World Art & Story Scenes | Title splash, story scenes, backgrounds, tiles and items per world. |
| 5 | Music | A preview of every track and the track list. |
| 6 | Build, Test & Export Game | Every level drawn with its art, interface tour screenshots, the report and a play panel. |

![World art and story scenes in ComfyUI](docs/screenshots/workflow-art.png)

![Build, test and export node with report and play panel](docs/screenshots/workflow-export.png)

The export panel has Play, Download ZIP and Validation links, an embedded preview, and regeneration of a single asset or a whole world.

## Install

1. Clone into `ComfyUI/custom_nodes` and restart ComfyUI:
   ```
   cd ComfyUI/custom_nodes
   git clone https://github.com/GeekatplayStudio/ComfyUI-RetroGamesBuilder.git
   ```
   No extra Python packages are needed.
2. Run a local LLM server with a `/v1/chat/completions` endpoint. The default is [Ollama](https://ollama.com/download) with `gemma3:12b` (`ollama pull gemma3:12b`) at `http://127.0.0.1:11434`. Only loopback addresses are accepted. If nothing answers on Ollama's port, the planner starts an installed Ollama itself. The model is unloaded after planning so the image model gets the VRAM.
3. Image models (Flux.2 Klein 4B):
   - [flux-2-klein-4b.safetensors](https://huggingface.co/Comfy-Org/flux2-klein/resolve/main/split_files/diffusion_models/flux-2-klein-4b.safetensors) → `models/diffusion_models`
   - [qwen_3_4b.safetensors](https://huggingface.co/Comfy-Org/flux2-klein/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors) → `models/text_encoders`
   - [flux2-vae.safetensors](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors) → `models/vae`
4. Music models (ACE-Step 1.5, optional):
   - [acestep_v1.5_xl_sft_bf16.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/diffusion_models/acestep_v1.5_xl_sft_bf16.safetensors) → `models/diffusion_models`
   - [qwen_0.6b_ace15.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors) and [qwen_4b_ace15.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/text_encoders/qwen_4b_ace15.safetensors) → `models/text_encoders`
   - [ace_1.5_vae.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/vae/ace_1.5_vae.safetensors) → `models/vae`
5. For level testing, install Node.js 22+ and Chrome, Edge or Chromium (or point `RETRO_BROWSER` at a browser).

Model names, steps and the LLM address live in `config.json`. Nothing is ever downloaded during generation.

## Use

Open a workflow from `workflows/`, enter a prompt in the first node, and queue it:

| Workflow | Makes |
| --- | --- |
| `single_prompt.json` | A platformer from one prompt. |
| `advanced.json` | The same with a fixed seed and a 40-level campaign. |
| `dungeon_crawler.json` | A dungeon crawler. |
| `vertical_shooter.json` | A vertical shooter. |
| `topdown_dungeon.json` | A top-down dungeon crawler. |
| `portrait_platformer.json`, `portrait_dungeon.json`, `portrait_shooter.json` | Games starring people from photos (see below). |

Counts come from the prompt: "with 12 levels in 3 dungeons" or "100 levels in eight worlds". The default is 30 levels in 5 worlds. Every workflow carries notes with these model links.

**Continue a game:** the story preview starts with the game's `PROJECT ID`. Paste it into `project_id` on the Story & Game Plan node and queue, from any workflow. The game keeps its own prompt, seed, genre, style and portrait photos, and only what is still missing is generated, for example after you stopped a long run. A `level_count` above 0 changes the number of levels.

The game is written to `ComfyUI/output/retro_games/<game title>/game`, with `game.zip` beside it. Double-click `game/index.html` to play, or upload the `game` folder to any static web host.

**Controls:** keyboard (arrows or WASD, Space/Z jump or fire, Shift run, X attack or bomb, Esc/P pause), gamepad, and touch on phones and tablets. Dungeon crawlers add Q/E or 1–5 to switch weapons, H for a potion and I or Tab for the inventory. In top-down dungeons the arrows walk in eight directions, Space, X or Z attacks and Shift turns to aim without walking.

**Portraits:** connect a photo to `hero_portrait` on the Characters node, and optionally more to `guardian_portraits`. Each person becomes a pixel-art character in an adventure outfit plus a cartoon storyteller face for the story pages. Photos stay in the project's `source` folder; the exported game contains only the pixel art. Use photos only of people who agreed to it.

**Speed** on an RTX 3090: a 6-level game with music takes about 8–10 minutes, a 30-level game about 15–25 minutes. Re-running a prompt reuses every finished plan, image and track; only changed or regenerated assets render again.

## Original content

Every character, name, story and image is generated new. A prompt that mentions an existing game sets the genre, style and gameplay only. After planning, the planner model reviews every name and replaces any that belongs to an existing game, film or brand; `source/plan-meta.json` lists the replacements. Review the character previews before you publish a game.

## Privacy

The pack makes no internet requests. The LLM address must be a loopback address, the play test fails if a game requests anything outside its own folder, and exports carry no model weights or source photos.

## Limits

- Mechanics are fixed per genre; theme abilities are mapped onto them. No swimming or puzzles.
- Armor shows on the dungeon inventory paper doll, not on the in-game sprite.
- Generated animation should be reviewed before publishing; contact sheets and GIFs for every character are saved in `source/previews`.
- Generated artwork and music follow the terms of the models you use.

## Future expansion

Planned genres: horizontal shooter, endless runner, puzzle platformer, side-scrolling brawler, top-down explorer, top-down racer, maze chase, brick breaker and tower defense, plus water levels, armor on the in-game sprite, two-player play and a level editor. See [ROADMAP.md](ROADMAP.md).

## Development

```
python -m unittest discover -s tests
node --test tests/test_validation.cjs
node tools/validate_game.cjs <game folder>          # plays every level
node tools/test_runtime.cjs <game folder> [shots]   # tours every screen in a headless browser
python tools/make_workflows.py                      # rebuilds workflows/
```

Engines live in `web/engine`: `core.js` (menus, story, saves, shared level scene), `platformer.js`, `dungeon.js` (built on the platformer), `topdown.js` (built on the dungeon) and `shooter.js`. An export bundles the core plus its own genre's engine into `runtime.js`.

## Credits

Geekatplay Retro Game Maker · Geekatplay Studio - Vladimir Chopine · [geekatplay.com](https://geekatplay.com)

Built on [ComfyUI](https://github.com/comfyanonymous/ComfyUI) and [Phaser](https://phaser.io) (MIT, `vendor/PHASER-LICENSE.md`). DejaVu Sans font (`vendor/DEJAVU-LICENSE.txt`).

## License

MIT, see `LICENSE`.
