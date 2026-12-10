# Future expansion

Geekatplay Studio - Vladimir Chopine · [geekatplay.com](https://geekatplay.com)

Genres and features planned for Geekatplay Retro Game Maker. Nothing here is built yet; the shipped genres are the platformer, the dungeon crawler and the vertical shooter.

## How a genre is added

Every genre follows the same six-stage workflow and fills the same slots:

| Slot | Where | What a new genre supplies |
| --- | --- | --- |
| Plan | `PLANNERS` in `backend.py` | Planner prompt and JSON schema: hero, enemies, items, guardians, story, worlds. |
| Levels | `build_*_level` in `backend.py` | A level builder made from sections that are known to be beatable. |
| Characters and art | `asset_inventory`, `ITEM_FRAMES` | The sprites, sheets and items the engine expects, with prompts that fix the view (side, top-down, nose up). |
| Engine | `web/engine/<genre>.js`, `ENGINES` | A Phaser scene built on `Stage` in `core.js` (menus, story, saves and settings come for free). |
| Testing | `tools/validate_game.cjs` | A route bot that proves every level can be finished, and a tour that visits every screen. |
| Workflow | `tools/make_workflows.py` | A sample workflow in `workflows/`. |

Style, music, portraits, the names review, offline play and ZIP export work for every genre without changes.

## Planned genres

Ordered from least to most new work.

### Horizontal shooter

The vertical shooter turned sideways: the craft flies right while the world scrolls left.

- **Reuses:** almost all of `shooter.js` (waves, power-ups, options, bombs, shield, guardians, bullet patterns) with the scroll axis swapped.
- **New:** side-view craft prompts with the nose at the right edge; terrain ceilings and floors in some levels.
- **Testing:** the shooter route bot with the axes swapped.

### Endless runner

The hero runs on their own; the player only jumps, slides and attacks. Levels are long runs with a distance goal and a guardian chase at the end of each world.

- **Reuses:** platformer physics, sections, tiles and character sheets.
- **New:** a slide state, auto-run camera, chase guardian, distance and combo scoring.
- **Testing:** the platformer bot with forced right input.

### Puzzle platformer

Single-screen or short rooms where the exit opens only after the puzzle is solved: push crates onto switches, carry keys, flip gravity or swap between two hero forms.

- **Reuses:** platformer physics, character sheets, tiles and items.
- **New:** pushable blocks, pressure plates, doors, levers, one-way gates and a room builder that generates puzzles from solved templates and checks them.
- **Testing:** a search over puzzle states (block positions, door states) that proves every room is solvable and finds the shortest solution for the hint system.
- **Art:** crates, plates, doors and levers per world as an item sheet.

### Side-scrolling brawler

A belt-scrolling fighter: the hero walks along a street or corridor with some depth, and waves of enemies have to be cleared before the screen moves on.

- **Reuses:** side-view character art (the hero already has an attack state), enemy sheets, guardians and story.
- **New:** depth lanes, combo attacks, grabs and throws, breakable props with food and weapons, wave locks.
- **Art:** heavier enemy roster per world and an attack state for enemies.
- **Testing:** a bot that clears waves with the combo.

### Top-down explorer

An action adventure seen from above: an overworld of connected screens, caves and dungeons, keys and tools that open new areas, villagers with hints, and a guardian at the end of each dungeon.

- **Reuses:** the top-down dungeon engine (overhead room maps, eight-direction walking and aiming, floor traps), dungeon items, weapons, armor, inventory paper doll, chests and keys; story and storyteller pages.
- **New:** an overworld of screens with a screen-by-screen camera, a map screen, tool-gated paths and a world builder that guarantees every gate's tool is reachable first.
- **Art:** four-direction character sheets (down, up, side). This is the largest art task: Flux.2 Klein needs explicit "head at the TOP edge" style wording to hold a view (see the shooter facing work), and each direction has to keep the same character.
- **Testing:** a graph search over screens and gates, then a bot run through each dungeon.

### Top-down racer

Laps on tracks drawn from tiles, rival cars, boost pads, hazards and a championship per world.

- **Reuses:** top-down sprite prompts from the shooter (vehicles drawn nose up and rotated in the engine).
- **New:** track builder from curve and straight sections, lap timing, rival driving lines, ghost replays.
- **Testing:** a bot that follows the racing line and must finish under the target time.

### Maze chase

Single-screen mazes: collect every pellet while chasers hunt the hero, with power items that turn the tables.

- **Reuses:** top-down sprites, items, story and guardians (a guardian maze ends each world).
- **New:** maze generator with loops and tunnels, chaser behaviors, power timers.
- **Testing:** reachability of every pellet and a bot that clears the maze.

### Brick breaker

A paddle, a ball and themed bricks; capsules widen the paddle, split the ball or add a laser; each world ends with a guardian that has to be hit through its shield.

- **Reuses:** items, backgrounds, guardians, story and music.
- **New:** brick layouts drawn from the level idea, ball physics, capsule effects.
- **Testing:** a bot that tracks the ball and clears each layout.

### Tower defense

Enemies walk a path; the player places and upgrades towers between waves.

- **Reuses:** enemy sprites, guardians as final waves, story and music.
- **New:** path builder, tower types mapped from the planned items, wave economy and balancing.
- **Testing:** a bot that places a fixed build order and must survive every wave.

## Features for every genre

- **Water levels:** swimming physics for the platformer, dungeon and explorer.
- **Armor on the in-game sprite:** show equipped helmet, body armor and shield on the dungeon hero, not only on the inventory paper doll.
- **Two players on one machine:** a second hero on a second gamepad.
- **Level editor:** move sections, enemies and items in an exported game and re-run the level test.
