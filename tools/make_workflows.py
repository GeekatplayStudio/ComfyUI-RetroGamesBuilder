# Geekatplay Studio - Vladimir Chopine - geekatplay.com
"""Writes the bundled workflows in workflows/: python tools/make_workflows.py"""
import json
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
BRAND = "Geekatplay Studio - Vladimir Chopine"

MODELS = """## Models (download once)

Nothing downloads automatically. Put each file in the folder shown; the names are set in `config.json` in the pack folder.

**Art — Flux.2 Klein 4B** (steps 3 and 4)

- [flux-2-klein-4b.safetensors](https://huggingface.co/Comfy-Org/flux2-klein/resolve/main/split_files/diffusion_models/flux-2-klein-4b.safetensors) → `models/diffusion_models/`
- [qwen_3_4b.safetensors](https://huggingface.co/Comfy-Org/flux2-klein/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors) → `models/text_encoders/`
- [flux2-vae.safetensors](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors) → `models/vae/`

**Music — ACE-Step 1.5 XL SFT** (step 5)

- [acestep_v1.5_xl_sft_bf16.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/diffusion_models/acestep_v1.5_xl_sft_bf16.safetensors) → `models/diffusion_models/`
- [qwen_0.6b_ace15.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors) → `models/text_encoders/`
- [qwen_4b_ace15.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/text_encoders/qwen_4b_ace15.safetensors) → `models/text_encoders/`
- [ace_1.5_vae.safetensors](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/split_files/vae/ace_1.5_vae.safetensors) → `models/vae/`

**Story — local LLM** (step 1)

- Install [Ollama](https://ollama.com/download), then run `ollama pull gemma3:12b` once. Keep Ollama running while you queue.

**Play-testing** (step 6)

- [Node.js 22 or newer](https://nodejs.org) and Chrome, Edge or Chromium. Set the `RETRO_BROWSER` environment variable to use another Chromium browser.

```
📂 ComfyUI/
└── 📂 models/
    ├── 📂 diffusion_models/
    │   ├── flux-2-klein-4b.safetensors
    │   └── acestep_v1.5_xl_sft_bf16.safetensors
    ├── 📂 text_encoders/
    │   ├── qwen_3_4b.safetensors
    │   ├── qwen_0.6b_ace15.safetensors
    │   └── qwen_4b_ace15.safetensors
    └── 📂 vae/
        ├── flux2-vae.safetensors
        └── ace_1.5_vae.safetensors
```
"""

USAGE = """## How to use

1. Write your game idea in **1 · Story & Game Plan**. Name a count to change the campaign size, for example "60 levels in six worlds".
   Pick a **genre** (platformer, dungeon crawler, vertical shooter or top-down dungeon) and a **style** (fantasy, sci-fi, realistic, cartoon, steampunk, spooky, underwater, or "from prompt" to let your prompt decide).
2. Queue the workflow once. Every step previews its work: story, level maps, animated characters, art, music, and the finished levels.
3. On **6 · Build, Test & Export Game**, press **Play** to try the game, **Download ZIP** to share it, or regenerate one asset or world.

Re-queueing reuses every finished image, sheet and track. A new prompt or seed starts a new game project.

The game is saved to `ComfyUI/output/retro_games/<project>/game` with `game.zip` beside it. To play it elsewhere, upload the `game` folder to any static web host, or run `python -m http.server` inside it.
"""

PORTRAITS = """## Portraits

1. In **Hero portrait**, choose a clear photo or drawing of a person (the node's upload button adds it to `ComfyUI/input`). The hero becomes a pixel-art version of them in an adventure outfit in the game's colors. In the vertical shooter they become the pilot: the craft keeps its design and their face tells the story.
2. Optional: select **Guardian portrait**, press Ctrl+B to enable it and choose another photo. It replaces world 1's guardian; each connected portrait adds the next socket, so `guardian1` is world 2's guardian, and so on.
3. Every portrait also gets a funny pixel-art face. The faces tell the story on the intro, world and ending screens, and speak from the side of the screen during levels.

Photos stay on this computer in `output/retro_games/<project>/source`. The exported game contains only the pixel-art versions. Use photos only of people who agreed to appear in your game.
"""


def build(prompt, seed, title, genre, style, intro, portraits=False):
    nodes, links = [], []

    def node(id, type, pos, size, inputs, outputs, widgets=None, title=None, mode=0):
        n = {"id": id, "type": type, "pos": pos, "size": size, "flags": {}, "order": id - 1, "mode": mode,
             "inputs": [{"name": name, "type": kind, "link": None} for name, kind in inputs],
             "outputs": [{"name": name, "type": kind, "links": []} for name, kind in outputs],
             "properties": {"Node name for S&R": type}, "widgets_values": widgets if widgets is not None else []}
        if title:
            n["title"] = title
        nodes.append(n)
        return n

    def link(src, slot, dst, dslot):
        lid = len(links) + 1
        links.append([lid, src["id"], slot, dst["id"], dslot, src["outputs"][slot]["type"]])
        src["outputs"][slot]["links"].append(lid)
        dst["inputs"][dslot]["link"] = lid

    S, P, A = "STRING", "RETRO_PLAN", "RETRO_ASSETS"
    row = [0, 640, 1280, 1920, 2560, 3200]
    plan = node(1, "GeekatplayRetroPlan", [0, row[0]], [440, 320], [], [("plan", P), ("story", S)], [prompt, seed, 0, genre, style, ""])
    story = node(2, "PreviewAny", [500, row[0]], [960, 520], [("source", "*")], [], [None, None, None], "Story, characters, worlds and interface text")
    levels = node(3, "GeekatplayRetroLevels", [0, row[1]], [440, 120], [("plan", P)], [("campaign", "RETRO_CAMPAIGN"), ("level_maps", "IMAGE"), ("level_list", S)])
    maps = node(4, "PreviewImage", [500, row[1]], [960, 540], [("images", "IMAGE")], [], [], "Level design maps")
    listing = node(5, "PreviewAny", [1500, row[1]], [700, 540], [("source", "*")], [], [None, None, None], "Level list")
    character_inputs = [("plan", P)]
    if portraits:
        character_inputs += [("hero_portrait", "IMAGE"), ("guardian_portraits.guardian0", "IMAGE"), ("guardian_portraits.guardian1", "IMAGE")]
    chars = node(6, "GeekatplayRetroCharacters", [0, row[2]], [440, 160], character_inputs, [("characters", A), ("character_sheets", "IMAGE")])
    sheets = node(7, "PreviewImage", [500, row[2]], [960, 540], [("images", "IMAGE")], [], [], "Characters, animation states and storyteller faces")
    art = node(8, "GeekatplayRetroArt", [0, row[3]], [440, 140], [("plan", P), ("characters", A)], [("art", A), ("scenes", "IMAGE"), ("art_kits", "IMAGE")])
    scenes = node(9, "PreviewImage", [500, row[3]], [960, 540], [("images", "IMAGE")], [], [], "Splash and story scenes, world backgrounds")
    kits = node(10, "PreviewImage", [1500, row[3]], [960, 540], [("images", "IMAGE")], [], [],
                "Items and background per world" if genre == "shooter" else "Tiles, items, flag and exit per world")
    export = node(11, "GeekatplayRetroExport", [0, row[5]], [640, 1100], [("plan", P), ("campaign", "RETRO_CAMPAIGN"), ("characters", A), ("art", A), ("music", "RETRO_MUSIC")],
                  [("game_directory", S), ("report", S), ("levels", "IMAGE"), ("interface", "IMAGE")])
    final = node(12, "PreviewImage", [700, row[5]], [960, 540], [("images", "IMAGE")], [], [], "Final levels with art (after route repairs)")
    screens = node(13, "PreviewImage", [1700, row[5]], [960, 540], [("images", "IMAGE")], [], [], "Interface tour screenshots")
    report = node(14, "PreviewAny", [700, row[5] + 580], [960, 160], [("source", "*")], [], [None, None, None], "Report")
    music = node(15, "GeekatplayRetroMusic", [0, row[4]], [440, 140], [("plan", P)], [("music", "RETRO_MUSIC"), ("soundtrack", "AUDIO"), ("track_list", S)])
    listen = node(16, "PreviewAudio", [500, row[4]], [500, 160], [("audio", "AUDIO")], [], [], "Soundtrack preview (20 seconds of every track)")
    tracks = node(17, "PreviewAny", [1100, row[4]], [1100, 520], [("source", "*")], [], [None, None, None], "Track list")
    link(plan, 1, story, 0)
    link(plan, 0, levels, 0); link(levels, 1, maps, 0); link(levels, 2, listing, 0)
    link(plan, 0, chars, 0); link(chars, 1, sheets, 0)
    link(plan, 0, art, 0); link(chars, 0, art, 1); link(art, 1, scenes, 0); link(art, 2, kits, 0)
    link(plan, 0, music, 0); link(music, 1, listen, 0); link(music, 2, tracks, 0)
    for slot, source in enumerate((plan, levels, chars, art, music)):
        link(source, 0, export, slot)
    link(export, 2, final, 0); link(export, 3, screens, 0); link(export, 1, report, 0)
    text = f"# Geekatplay Retro Game Maker\n\n**{BRAND}** · [geekatplay.com](https://geekatplay.com)\n\n{intro}\n\n{USAGE}"
    if portraits:
        text += "\n" + PORTRAITS
        hero = node(18, "LoadImage", [-1000, row[2]], [420, 520], [], [("IMAGE", "IMAGE"), ("MASK", "MASK")], ["portrait.png", "image"], "Hero portrait")
        guardian = node(19, "LoadImage", [-540, row[2]], [420, 520], [], [("IMAGE", "IMAGE"), ("MASK", "MASK")], ["guardian.png", "image"],
                        "Guardian portrait (Ctrl+B to enable)", mode=4)
        link(hero, 0, chars, 1); link(guardian, 0, chars, 2)
    node(len(nodes) + 1, "MarkdownNote", [-1000, row[0] - 50], [900, 1180], [], [], [text], "How to use")
    node(len(nodes) + 1, "MarkdownNote", [-1000, row[3] - 50], [900, 1240], [], [], [MODELS], "Setup: models and tools")
    names = ["1 · Story & game plan (local LLM)", "2 · Level design", "3 · Characters & animation", "4 · World art & story scenes",
             "5 · Music (ACE-Step 1.5)", "6 · Build, play-test & export the game"]
    heights = [580, 600, 600, 600, 600, 1200]
    groups = [{"id": i + 1, "title": f"{BRAND} — {title} — {name}" if i == 0 else name, "bounding": [-30, row[i] - 50, 2730, heights[i]],
               "color": color, "font_size": 24, "flags": {}}
              for i, (name, color) in enumerate(zip(names, ["#37616d", "#3f6d37", "#6d3758", "#6d5a37", "#5a376d", "#37476d"]))]
    if portraits:
        groups.append({"id": 7, "title": "Portraits → pixel-art characters and storyteller faces", "bounding": [-1030, row[2] - 50, 960, 600],
                       "color": "#6d3758", "font_size": 24, "flags": {}})
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, title)), "revision": 0, "last_node_id": len(nodes), "last_link_id": len(links),
            "nodes": nodes, "links": links, "groups": groups, "config": {}, "extra": {"ds": {"offset": [1060, 140], "scale": 0.36}}, "version": 0.4}


WORKFLOWS = (
    ("single_prompt.json", "Create a classic side-scrolling platformer about dragons.", -1, "Prompt to Platformer", "platformer", "from prompt",
     "One prompt makes a complete run-and-jump platformer: story, levels, animated characters, art, music, play-testing and a web export."),
    ("advanced.json", "Create a classic side-scrolling platformer about dragons, with 40 levels in eight worlds.", 42, "Seed and Campaign Controls", "platformer", "from prompt",
     "The same platformer graph with a fixed seed and a 40-level prompt. Open **Show advanced inputs** on step 1 for the seed and level count."),
    ("dungeon_crawler.json", "Create a side-view dungeon crawler about a team of ghost hunters clearing a haunted castle, with 40 levels in eight dungeons.", -1,
     "Prompt to Dungeon Crawler", "dungeon", "from prompt",
     "One prompt makes a side-view dungeon crawler with weapons, chests, keys, potions, ghosts, armor and an inventory paper doll."),
    ("portrait_platformer.json", "Create a classic side-scrolling platformer about a hero who rescues their friends from a candy kingdom.", -1,
     "Portraits to Platformer", "platformer", "from prompt",
     "Turn photos of people into the hero and guardians of a platformer. Their funny pixel-art faces tell the story."),
    ("portrait_dungeon.json", "Create a side-view dungeon crawler about a brave hero exploring a haunted castle full of friendly rivals.", -1,
     "Portraits to Dungeon Crawler", "dungeon", "from prompt",
     "Turn photos of people into the hero and guardians of a dungeon crawler. Their funny pixel-art faces tell the story."),
    ("vertical_shooter.json", "Create a vertical scrolling shooter about a young pilot defending floating sky islands from a robot armada, "
     "with 30 levels in five worlds.", -1, "Prompt to Vertical Shooter", "shooter", "sci-fi",
     "One prompt makes a vertical scrolling shooter: the craft flies up while the world scrolls beneath it, shoots enemy waves, collects "
     "power-ups that make it grow, launches bombs and fights a guardian at the end of every world. Change **style** for fantasy, realistic and more."),
    ("topdown_dungeon.json", "Create a top-down dungeon crawler in the style of classic 8-bit home computer games, about a young wizard exploring "
     "a sunken temple, with 30 levels in five dungeons.", -1, "Prompt to Top-Down Dungeon", "topdown", "from prompt",
     "One prompt makes an overhead dungeon crawler in the classic 8-bit style: rooms walked in eight directions, weapons, chests, keys, "
     "floor traps, ghosts, armor and a guardian at the end of every dungeon."),
    ("portrait_shooter.json", "Create a vertical scrolling shooter where a brave dragon rider protects the cloud kingdom from a stormy sorcerer's flying army.", -1,
     "Portraits to Vertical Shooter", "shooter", "fantasy",
     "Turn photos of people into the pilot and the guardians of a vertical shooter. Their funny pixel-art faces tell the story beside the playfield."),
)

for name, prompt, seed, title, genre, style, intro in WORKFLOWS:
    workflow = build(prompt, seed, title, genre, style, intro, portraits=name.startswith("portrait_"))
    (ROOT / "workflows" / name).write_text(json.dumps(workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(name)
