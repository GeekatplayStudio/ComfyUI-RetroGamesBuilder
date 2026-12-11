# Geekatplay Studio - Vladimir Chopine - geekatplay.com
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import wave
import zipfile
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parent


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        temporary = Path(file.name)
    temporary.replace(path)


def save_png(image, path):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.stem}.", suffix=".png", delete=False) as file:
        temporary = Path(file.name)
    image.save(temporary, format="PNG")
    temporary.replace(path)


def project_directory(output_root, identity):
    """A game's project folder: named after its title once planned (see name_project), else after its identifier."""
    if not re.fullmatch(r"[0-9a-f]{16}", identity):
        raise ValueError("Invalid game project identifier.")
    root = Path(output_root).resolve() / "retro_games"
    project = root / identity
    for marker in root.glob("*/project.json"):
        try:
            owner = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # one damaged or foreign folder must not hide every other project
        if isinstance(owner, dict) and owner.get("id") == identity:
            project = marker.parent
            break
    if not project.resolve().is_relative_to(root):
        raise ValueError("Game project escapes the ComfyUI output directory.")
    return project


RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10))}


def name_project(base, identity, title, settings):
    """Rename a project folder from its identifier to the game title once and record its settings; returns the folder in use."""
    if base.name == identity:
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip(" .")[:60].strip(" .") or identity
        if name.split(".")[0].upper() in RESERVED_NAMES:
            name += " game"
        target, number = base.parent / name, 1
        while target.exists():
            number += 1
            target = base.parent / f"{name} {number}"
        try:
            base = base.rename(target)
        except OSError:
            # Windows refuses while a file in the folder is open elsewhere; the next run renames it.
            pass
    write_json(base / "project.json", {"id": identity, "title": title, **settings})
    return base


def saved_project(output_root, identity):
    """A project's saved plan and settings, so its identifier alone continues the game."""
    base = project_directory(output_root, identity)
    plan = base / "source" / "plan.json"
    if not plan.exists():
        raise ValueError(f"No saved plan for game project {identity} in output/retro_games. Check the ID, or queue the game with its prompt.")
    marker = base / "project.json"
    settings = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}
    return json.loads(plan.read_text(encoding="utf-8")), settings


class LocalOnlyRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("The local LLM endpoint must not redirect requests.")

PLANNER_PROMPT = """You are the lead designer of a complete, original side-scrolling platform game in the
spirit of classic run-and-jump console platformers. Return ONLY one JSON object, no Markdown.
The user's prompt is the creative brief. Unless it asks otherwise, make it bright, colorful,
cheerful pixel art with friendly characters and a light-hearted adventure for all ages.
Invent ORIGINAL names, characters and places; never use characters, names or places from
existing games, films or brands.
Every game uses the same fixed mechanics: run, jump, stomp enemies, collect treasure, bump
blocks from below, a projectile power-up and a temporary protection power-up. Map theme
abilities onto them (fire breath becomes the projectile). Never add flight, swimming,
puzzles, timers, switches, keys or code.
Every "description" is a prompt for a pixel-art image model: one concrete subject, its shape,
colors and materials, one or two sentences, never any text or lettering.
Schema:
{"title":"...","premise":"one sentence","aesthetic":"art direction for every image",
 "palette":["#rrggbb","#rrggbb","#rrggbb","#rrggbb","#rrggbb"],
 "hero":{"name":"...","description":"..."},
 "items":{"collectible":{"name":"...","description":"small treasure, like a coin"},
          "power":{"name":"...","description":"pickup granting the projectile"},
          "projectile":{"name":"...","description":"the small shot the hero throws"},
          "protection":{"name":"...","description":"pickup granting brief invincibility"}},
 "story":{"intro":["3 short pages"],"ending":["2 or 3 short pages"]},
 "worlds":[{"name":"...","background":"#rrggbb sky color","description":"environment",
   "story":"one page introducing this world and its guardian",
   "terrain":"ground material with its top surface",
   "hazard":"a solid harmful object on the ground, such as spikes, thorns or crystals",
   "enemies":{"patrol":{"name":"...","description":"walking creature"},
              "hopper":{"name":"...","description":"jumping creature"},
              "flyer":{"name":"...","description":"flying creature"}},
   "guardian":{"name":"...","description":"large boss creature","taunt":"one short spoken line without quotation marks"},
   "levels":[{"name":"...","intro":"one-line goal","pattern":"mixed|hills|bridges|towers|treasure|pits",
              "enemy_kind":"patrol|hopper|flyer"}]}],
 "copy":{"start":"start button","pause":"pause heading","retry":"retry button","next":"next level button",
         "title":"return to title button","select":"level select button","victory":"level complete heading",
         "game_over":"game over heading"},
 "asset_prompts":{"splash":"title screen scene with the hero","story_intro":"opening story scene",
                  "ending":"happy ending scene"}}
Rules: each world has a different environment, terrain, hazard, three enemies and guardian,
and the worlds grow more dramatic toward the finale. Level names are unique across the game
and mix all patterns. Story pages and world stories are at most 220 characters each.
"""

CHARACTER = {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}}, "required": ["name", "description"]}
PLANNER_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"}, "premise": {"type": "string"}, "aesthetic": {"type": "string"},
        "palette": {"type": "array", "items": {"type": "string"}, "minItems": 4},
        "hero": CHARACTER,
        "items": {"type": "object", "properties": {key: CHARACTER for key in ("collectible", "power", "projectile", "protection")},
                  "required": ["collectible", "power", "projectile", "protection"]},
        "story": {"type": "object", "properties": {key: {"type": "array", "items": {"type": "string"}, "minItems": 1} for key in ("intro", "ending")},
                  "required": ["intro", "ending"]},
        "worlds": {"type": "array", "minItems": 1, "items": {
            "type": "object", "properties": {
                **{key: {"type": "string"} for key in ("name", "background", "description", "story", "terrain", "hazard")},
                "enemies": {"type": "object", "properties": {key: CHARACTER for key in ("patrol", "hopper", "flyer")},
                            "required": ["patrol", "hopper", "flyer"]},
                "guardian": {"type": "object", "properties": {key: {"type": "string"} for key in ("name", "description", "taunt")},
                             "required": ["name", "description", "taunt"]},
                "levels": {"type": "array", "minItems": 1, "items": {
                    "type": "object", "properties": {
                        "name": {"type": "string"}, "intro": {"type": "string"},
                        "pattern": {"type": "string", "enum": ["mixed", "hills", "bridges", "towers", "treasure", "pits"]},
                        "enemy_kind": {"type": "string", "enum": ["patrol", "hopper", "flyer"]}},
                    "required": ["name", "intro", "pattern", "enemy_kind"]}}},
            "required": ["name", "background", "description", "story", "terrain", "hazard", "enemies", "guardian", "levels"]}},
        "copy": {"type": "object", "properties": {key: {"type": "string"} for key in ("start", "pause", "retry", "next", "title", "select", "victory", "game_over")},
                 "required": ["start", "pause", "retry", "next", "title", "select", "victory", "game_over"]},
        "asset_prompts": {"type": "object", "properties": {key: {"type": "string"} for key in ("splash", "story_intro", "ending")},
                          "required": ["splash", "story_intro", "ending"]}},
    "required": ["title", "premise", "aesthetic", "palette", "hero", "items", "story", "worlds", "copy", "asset_prompts"],
}

DUNGEON_PROMPT = """You are the lead designer of a complete, original side-view dungeon crawler: the hero explores
dungeons room by room in side view, runs and jumps, fights monsters with collected weapons, opens treasure chests,
finds the key that unlocks each level's exit door, captures ghosts and wears armor. Return ONLY one JSON object, no Markdown.
The user's prompt is the creative brief. Unless it asks otherwise, make it colorful, adventurous pixel art for all
ages: spooky but never gory. Invent ORIGINAL names, characters and places; never use characters, names or places
from existing games, films or brands.
Every game uses the same fixed mechanics: run, jump, a melee blade, a blaster that shoots bolts, a laser that pierces
every monster in a line, a throwable that bursts on impact, a spirit catcher whose beam is the only way to capture
ghosts, treasure chests, one key per level, healing potions, and three armor pieces (helmet, body armor, shield) that
absorb hits. Map the theme onto them (a magic wand can be the blaster). Never add swimming, puzzles, timers, switches or code.
Every "description" is a prompt for a pixel-art image model: one concrete subject, its shape, colors and materials,
one or two sentences, never any text or lettering. Weapons, armor and items are single objects shown on their own.
Schema:
{"title":"...","premise":"one sentence","aesthetic":"art direction for every image",
 "palette":["#rrggbb","#rrggbb","#rrggbb","#rrggbb","#rrggbb"],
 "hero":{"name":"...","description":"empty-handed hero, no weapon"},
 "items":{"collectible":{"name":"...","description":"small treasure, like a coin"},
          "treasure":{"name":"...","description":"precious gem or relic found in chests"},
          "chest":{"name":"...","description":"closed treasure chest"},
          "key":{"name":"...","description":"key that opens the exit door"},
          "potion":{"name":"...","description":"healing potion"}},
 "weapons":{"blade":{"name":"...","description":"melee weapon"},
            "blaster":{"name":"...","description":"ranged weapon that shoots bolts"},
            "laser":{"name":"...","description":"weapon that fires a piercing beam"},
            "throwable":{"name":"...","description":"object thrown in an arc that bursts"},
            "spirit":{"name":"...","description":"ghost-catching device with a nozzle that fires a spirit beam"}},
 "armor":{"helmet":{"name":"...","description":"..."},"body":{"name":"...","description":"body armor"},
          "shield":{"name":"...","description":"..."}},
 "story":{"intro":["3 short pages"],"ending":["2 or 3 short pages"]},
 "worlds":[{"name":"...","background":"#rrggbb dark backdrop color","description":"dungeon environment",
   "story":"one page introducing this dungeon and its guardian",
   "terrain":"stone or material of the floors and walls",
   "hazard":"a solid harmful object on the floor, such as spikes, thorns or crystals",
   "enemies":{"patrol":{"name":"...","description":"walking monster"},
              "hopper":{"name":"...","description":"jumping monster"},
              "flyer":{"name":"...","description":"flying monster"},
              "ghost":{"name":"...","description":"floating ghost that drifts through walls"}},
   "guardian":{"name":"...","description":"large boss monster","taunt":"one short spoken line without quotation marks"},
   "levels":[{"name":"...","intro":"one-line goal","pattern":"mixed|halls|crypt|traps|vaults|towers",
              "enemy_kind":"patrol|hopper|flyer|ghost"}]}],
 "copy":{"start":"start button","pause":"pause heading","retry":"retry button","next":"next level button",
         "title":"return to title button","select":"level select button","victory":"level complete heading",
         "game_over":"game over heading"},
 "asset_prompts":{"splash":"title screen scene with the hero","story_intro":"opening story scene",
                  "ending":"happy ending scene"}}
Rules: each dungeon has a different environment, terrain, hazard, four monsters and guardian,
and the dungeons grow more dramatic toward the finale. Level names are unique across the game
and mix all patterns. Story pages and world stories are at most 220 characters each.
"""

DUNGEON_SCHEMA = copy.deepcopy(PLANNER_SCHEMA)
DUNGEON_SCHEMA["properties"].update({
    "items": {"type": "object", "properties": {key: CHARACTER for key in ("collectible", "treasure", "chest", "key", "potion")},
              "required": ["collectible", "treasure", "chest", "key", "potion"]},
    "weapons": {"type": "object", "properties": {key: CHARACTER for key in ("blade", "blaster", "laser", "throwable", "spirit")},
                "required": ["blade", "blaster", "laser", "throwable", "spirit"]},
    "armor": {"type": "object", "properties": {key: CHARACTER for key in ("helmet", "body", "shield")}, "required": ["helmet", "body", "shield"]},
})
DUNGEON_SCHEMA["required"] += ["weapons", "armor"]
_world = DUNGEON_SCHEMA["properties"]["worlds"]["items"]["properties"]
_world["enemies"]["properties"]["ghost"] = CHARACTER
_world["enemies"]["required"].append("ghost")
_world["levels"]["items"]["properties"]["pattern"]["enum"] = ["mixed", "halls", "crypt", "traps", "vaults", "towers"]
_world["levels"]["items"]["properties"]["enemy_kind"]["enum"].append("ghost")
WEAPONS = ("blade", "blaster", "laser", "throwable", "spirit")
ARMOR = ("helmet", "body", "shield")

TOPDOWN_PROMPT = """You are the lead designer of a complete, original top-down dungeon crawler in the style of classic 8-bit home
computer games: the map is seen from above, the hero walks from room to room in eight directions, fights monsters with
collected weapons, opens treasure chests, finds the key that unlocks each level's exit door, captures ghosts and wears
armor. Return ONLY one JSON object, no Markdown.
The user's prompt is the creative brief. Unless it asks otherwise, make it colorful, adventurous pixel art for all
ages: spooky but never gory. Invent ORIGINAL names, characters and places; never use characters, names or places
from existing games, films or brands.
Every game uses the same fixed mechanics: walking in eight directions, a melee blade, a blaster that shoots bolts, a laser
that pierces every monster in a line, a throwable that bursts on impact, a spirit catcher whose beam is the only way to
capture ghosts, treasure chests, one key per level, healing potions, floor traps, and three armor pieces (helmet, body
armor, shield) that absorb hits. Map the theme onto them (a magic wand can be the blaster). Never add jumping, swimming,
puzzles, timers, switches or code.
Every "description" is a prompt for a pixel-art image model: one concrete subject, its shape, colors and materials,
one or two sentences, never any text or lettering. Weapons, armor and items are single objects shown on their own.
Schema:
{"title":"...","premise":"one sentence","aesthetic":"art direction for every image",
 "palette":["#rrggbb","#rrggbb","#rrggbb","#rrggbb","#rrggbb"],
 "hero":{"name":"...","description":"empty-handed hero, no weapon"},
 "items":{"collectible":{"name":"...","description":"small treasure, like a coin"},
          "treasure":{"name":"...","description":"precious gem or relic found in chests"},
          "chest":{"name":"...","description":"closed treasure chest"},
          "key":{"name":"...","description":"key that opens the exit door"},
          "potion":{"name":"...","description":"healing potion"}},
 "weapons":{"blade":{"name":"...","description":"melee weapon"},
            "blaster":{"name":"...","description":"ranged weapon that shoots bolts"},
            "laser":{"name":"...","description":"weapon that fires a piercing beam"},
            "throwable":{"name":"...","description":"object thrown that bursts"},
            "spirit":{"name":"...","description":"ghost-catching device with a nozzle that fires a spirit beam"}},
 "armor":{"helmet":{"name":"...","description":"..."},"body":{"name":"...","description":"body armor"},
          "shield":{"name":"...","description":"..."}},
 "story":{"intro":["3 short pages"],"ending":["2 or 3 short pages"]},
 "worlds":[{"name":"...","background":"#rrggbb dark backdrop color","description":"dungeon environment",
   "story":"one page introducing this dungeon and its guardian",
   "terrain":"stone or material of the floors and walls",
   "hazard":"a harmful floor trap, such as spikes, thorns or crystals",
   "enemies":{"patrol":{"name":"...","description":"walking monster"},
              "hopper":{"name":"...","description":"jumping monster"},
              "flyer":{"name":"...","description":"flying monster"},
              "ghost":{"name":"...","description":"floating ghost that drifts through walls"}},
   "guardian":{"name":"...","description":"large boss monster","taunt":"one short spoken line without quotation marks"},
   "levels":[{"name":"...","intro":"one-line goal","pattern":"mixed|halls|crypt|traps|vaults|maze",
              "enemy_kind":"patrol|hopper|flyer|ghost"}]}],
 "copy":{"start":"start button","pause":"pause heading","retry":"retry button","next":"next level button",
         "title":"return to title button","select":"level select button","victory":"level complete heading",
         "game_over":"game over heading"},
 "asset_prompts":{"splash":"title screen scene with the hero","story_intro":"opening story scene",
                  "ending":"happy ending scene"}}
Rules: each dungeon has a different environment, terrain, hazard, four monsters and guardian,
and the dungeons grow more dramatic toward the finale. Level names are unique across the game
and mix all patterns. Story pages and world stories are at most 220 characters each.
"""

TOPDOWN_SCHEMA = copy.deepcopy(DUNGEON_SCHEMA)
TOPDOWN_SCHEMA["properties"]["worlds"]["items"]["properties"]["levels"]["items"]["properties"]["pattern"]["enum"] = ["mixed", "halls", "crypt", "traps", "vaults", "maze"]

SHOOTER_PROMPT = """You are the lead designer of a complete, original vertical scrolling shooter: the player's craft flies up
the screen while the world scrolls down beneath it, shooting waves of enemies, collecting power-ups that make the craft
bigger and stronger, and fighting a giant guardian at the end of each world. Return ONLY one JSON object, no Markdown.
The user's prompt is the creative brief and decides the setting: the craft may be a starfighter, a propeller plane, a
dragon rider, a flying broom or anything else that flies and shoots. Unless it asks otherwise, make it colorful,
exciting arcade pixel art for all ages. Invent ORIGINAL names, characters and places; never use characters, names or
places from existing games, films or brands.
Every game uses the same fixed mechanics: a main shot that spreads wider with each power-up, a craft that grows in
two upgrade stages, helper options that fly beside the craft and shoot too, screen-clearing bombs, a one-hit shield
and medals to collect. Map the theme onto them (a dragon's fire breath is the shot). Never add landing, walking or puzzles.
Every "description" is a prompt for a pixel-art image model: one concrete subject, its shape, colors and materials,
one or two sentences, never any text or lettering. Crafts, enemies and guardians are seen from directly above.
Schema:
{"title":"...","premise":"one sentence","aesthetic":"art direction for every image",
 "palette":["#rrggbb","#rrggbb","#rrggbb","#rrggbb","#rrggbb"],
 "hero":{"name":"...","description":"the player's craft seen from directly above",
         "pilot":"the person who flies the craft","upgrade":"what the craft gains at its first upgrade",
         "final":"how the fully powered craft looks"},
 "items":{"collectible":{"name":"...","description":"small medal or gem"},
          "power":{"name":"...","description":"pickup that strengthens the shot"},
          "bomb":{"name":"...","description":"pickup that adds a screen-clearing bomb"},
          "shield":{"name":"...","description":"pickup that grants a one-hit shield"},
          "option":{"name":"...","description":"small helper drone or creature that flies beside the craft"},
          "projectile":{"name":"...","description":"the craft's shot"}},
 "story":{"intro":["3 short pages"],"ending":["2 or 3 short pages"]},
 "worlds":[{"name":"...","background":"#rrggbb backdrop color","description":"landscape seen from high above",
   "story":"one page introducing this world and its guardian",
   "enemies":{"fighter":{"name":"...","description":"small fast flying enemy"},
              "gunship":{"name":"...","description":"large armored flying enemy"},
              "turret":{"name":"...","description":"cannon or creature fixed on the ground"}},
   "guardian":{"name":"...","description":"giant boss","taunt":"one short spoken line without quotation marks"},
   "levels":[{"name":"...","intro":"one-line goal","pattern":"mixed|squadrons|armada|fortress|gauntlet|treasure",
              "enemy_kind":"fighter|gunship|turret"}]}],
 "copy":{"start":"start button","pause":"pause heading","retry":"retry button","next":"next level button",
         "title":"return to title button","select":"level select button","victory":"level complete heading",
         "game_over":"game over heading"},
 "asset_prompts":{"splash":"title screen scene with the craft","story_intro":"opening story scene",
                  "ending":"happy ending scene"}}
Rules: each world has a different landscape, three enemies and guardian, and the worlds grow more dramatic toward
the finale. Level names are unique across the game and mix all patterns. Story pages and world stories are at most
220 characters each.
"""

SHOOTER_SCHEMA = copy.deepcopy(PLANNER_SCHEMA)
SHOOTER_SCHEMA["properties"].update({
    "hero": {"type": "object", "properties": {key: {"type": "string"} for key in ("name", "description", "pilot", "upgrade", "final")},
             "required": ["name", "description", "pilot", "upgrade", "final"]},
    "items": {"type": "object", "properties": {key: CHARACTER for key in ("collectible", "power", "bomb", "shield", "option", "projectile")},
              "required": ["collectible", "power", "bomb", "shield", "option", "projectile"]},
})
_world = SHOOTER_SCHEMA["properties"]["worlds"]["items"]
del _world["properties"]["terrain"], _world["properties"]["hazard"]
_world["required"] = [key for key in _world["required"] if key not in ("terrain", "hazard")]
_world["properties"]["enemies"] = {"type": "object", "properties": {key: CHARACTER for key in ("fighter", "gunship", "turret")},
                                   "required": ["fighter", "gunship", "turret"]}
_world["properties"]["levels"]["items"]["properties"]["pattern"]["enum"] = ["mixed", "squadrons", "armada", "fortress", "gauntlet", "treasure"]
_world["properties"]["levels"]["items"]["properties"]["enemy_kind"]["enum"] = ["fighter", "gunship", "turret"]
# Item sheet frames after the four collectible spin frames, in this order.
ITEM_FRAMES = {"platformer": ("power", "protection", "projectile"), "dungeon": ("treasure", "key", "potion") + WEAPONS + ARMOR,
               "shooter": ("power", "bomb", "shield", "option", "projectile"), "topdown": ("treasure", "key", "potion") + WEAPONS + ARMOR}
PLANNERS = {"platformer": (PLANNER_PROMPT, PLANNER_SCHEMA), "dungeon": (DUNGEON_PROMPT, DUNGEON_SCHEMA), "shooter": (SHOOTER_PROMPT, SHOOTER_SCHEMA),
            "topdown": (TOPDOWN_PROMPT, TOPDOWN_SCHEMA)}
# Each game type's engine in web/engine, in load order after the shared core; an export bundles only its own.
ENGINES = {"platformer": ("core", "platformer"), "dungeon": ("core", "platformer", "dungeon"), "shooter": ("core", "shooter"),
           "topdown": ("core", "platformer", "dungeon", "topdown")}
BRAND = "Geekatplay Studio - Vladimir Chopine"


def start_ollama(host, port):
    """Start an installed Ollama when llm_url names its default port; True once it accepts connections."""
    program = shutil.which("ollama") or Path(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
    if port != 11434 or not Path(program).is_file():
        return False
    subprocess.Popen([str(program), "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=True)
    for _ in range(60):
        try:
            socket.create_connection((host, port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def ask_planner(config, system_prompt, brief, name, schema, temperature, seed):
    """One JSON reply from the local planner model; the request and the response stay on loopback."""
    url = config.get("llm_url", "http://127.0.0.1:11434/v1/chat/completions")
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1") or parsed.username or parsed.password:
        raise ValueError("llm_url must be a local HTTP endpoint at 127.0.0.1 or ::1.")
    if not config.get("llm_model"):
        raise ValueError("Set llm_model in config.json to an installed local model.")
    payload = {
        "model": config["llm_model"],
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": brief}],
        "temperature": temperature,
        "response_format": {"type": "json_schema", "json_schema": {"name": name, "schema": schema}},
        "max_tokens": config.get("llm_max_tokens", 16000),
        "stream": False,
        "seed": seed,
        # Ollama releases the planner's memory before the image models load; other servers ignore it.
        "keep_alive": 0,
    }
    # Ignore system proxy settings.
    opener = build_opener(ProxyHandler({}), LocalOnlyRedirects())
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    timeout = config.get("llm_timeout", 300)
    try:
        response = opener.open(request, timeout=timeout)
    except URLError as error:
        if not isinstance(error.reason, ConnectionRefusedError):
            raise
        if not start_ollama(parsed.hostname, parsed.port):
            raise RuntimeError(f"No local LLM is running at {url}. Start Ollama (or the server llm_url names) with {config['llm_model']}, then queue again.") from None
        response = opener.open(request, timeout=timeout)
    with response:
        result = json.load(response)
    content = result["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return content


def plan_game(prompt, config, genre="platformer"):
    if not prompt.strip():
        raise ValueError("Enter a game prompt.")
    system_prompt, schema = PLANNERS[genre]
    schema = copy.deepcopy(schema)
    counts = requested_counts(prompt)
    worlds = min(counts["worlds"], counts["levels"])
    concepts = min(8, -(-counts["levels"] // worlds))
    schema["properties"]["worlds"]["minItems"] = schema["properties"]["worlds"]["maxItems"] = worlds
    schema["properties"]["worlds"]["items"]["properties"]["levels"]["minItems"] = concepts
    brief = f"{prompt}\n\nPlan exactly {worlds} worlds with {concepts} level concepts in each world."
    for attempt in range(3):
        content = ask_planner(config, system_prompt, brief, "platform_game", schema, 0.8, config.get("seed", 42) + attempt)
        try:
            return validate_spec(json.loads(content), prompt, genre)
        except (json.JSONDecodeError, ValueError) as error:
            failure = error
    raise ValueError(f"Local planner {config['llm_model']} returned an unusable plan three times ({failure}). Choose a model with JSON schema support in config.json.")


NAMES_PROMPT = """You check the names of an original video game before release. The creative brief may name existing games,
films or brands, but only as a reference for the genre, gameplay and look: the game must never reuse their names.
Flag a name ONLY when it is the actual name of a specific, well-known character, creature, place, item, title or brand
from an existing game, film, show, book, toy or company, or a near copy of one with a letter or two changed. Descriptive
phrases and invented words are original even when they sound familiar; never flag them. Most games have no borrowed
names, and then the list is empty. For each flagged name give the existing work it comes from and a new original name
with the same tone. Return ONLY one JSON object:
{"renames":[{"name":"exact name from the list","source":"the existing work it comes from","replacement":"new name"}]}
"""
NAMES_SCHEMA = {"type": "object", "properties": {"renames": {"type": "array", "items": {"type": "object", "properties": {
    "name": {"type": "string"}, "source": {"type": "string"}, "replacement": {"type": "string"}}, "required": ["name", "source", "replacement"]}}},
    "required": ["renames"]}


def plan_names(value):
    """The title and every "name" in a plan."""
    if isinstance(value, dict):
        return {name for key, item in value.items() for name in ([item] if key in ("name", "title") and isinstance(item, str) else plan_names(item))}
    if isinstance(value, list):
        return {name for item in value for name in plan_names(item)}
    return set()


def review_names(spec, config):
    """Ask the planner model which names are borrowed from existing works; returns {borrowed: original replacement}."""
    names = sorted(plan_names(spec))
    brief = f"Creative brief: {spec['prompt']}\n\nNames:\n" + "\n".join(names)
    for attempt in range(3):
        try:
            renames = json.loads(ask_planner(config, NAMES_PROMPT, brief, "name_review", NAMES_SCHEMA, 0.2, config.get("seed", 42) + attempt))["renames"]
            # A flag without a named source is a guess, not a borrowed name.
            return {item["name"].strip(): item["replacement"].strip() for item in renames
                    if item["name"].strip() in names and item["source"].strip() and item["replacement"].strip() and item["replacement"].strip() not in names}
        except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
            failure = error
    raise ValueError(f"Local planner {config['llm_model']} could not review the game's names three times ({failure}).")


def rename(value, renames):
    """Replace whole-word occurrences of each borrowed name in every text of the plan except the user's brief and its setting values."""
    if isinstance(value, dict):
        return {key: item if key in ("prompt", "genre", "pattern", "enemy_kind") else rename(item, renames) for key, item in value.items()}
    if isinstance(value, list):
        return [rename(item, renames) for item in value]
    if isinstance(value, str):
        for old in sorted(renames, key=len, reverse=True):
            value = re.sub(rf"(?<!\w){re.escape(old)}(?!\w)", renames[old], value)
    return value


def _requested_number(prompt, noun):
    ending = r"(?:\s*\+|\s+or\s+more)?\s+(?:different\s+)?" + noun.rstrip("s") + r"s?\b"
    match = re.search(r"\b(\d[\d,]*)" + ending, prompt, re.IGNORECASE)
    if match:
        return max(1, int(match[1].replace(",", "")))
    numbers = {word: index for index, word in enumerate(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
               "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"))}
    numbers.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90})
    words = "|".join([*numbers, "hundred", "thousand"])
    # "and" only joins number words ("one hundred and five"); "enemies and levels" is not a count.
    match = re.search(r"\b((?:" + words + r")(?:[ -]+(?:" + words + r"|and))*)" + ending, prompt, re.IGNORECASE)
    if not match:
        return None
    total = group = 0
    for word in re.split(r"[ -]+", match[1].lower()):
        if word == "hundred":
            group = max(1, group) * 100
        elif word == "thousand":
            total += max(1, group) * 1000
            group = 0
        elif word != "and":
            group += numbers[word]
    return max(1, total + group)


def requested_counts(prompt):
    return {"levels": _requested_number(prompt, "levels") or 30,
            "worlds": _requested_number(prompt, "worlds") or _requested_number(prompt, "dungeons") or 5}


def _check(schema, value, path):
    expected = {"object": dict, "array": list, "string": str}[schema["type"]]
    if not isinstance(value, expected) or expected is str and not value.strip() or value not in schema.get("enum", [value]):
        raise ValueError(f"Local planner returned an invalid {path}; regenerate the game plan.")
    if expected is dict:
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"Local planner omitted {path}.{key}; regenerate the game plan.")
            _check(schema["properties"][key], value[key], f"{path}.{key}")
    elif expected is list:
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"Local planner returned too few {path} entries; regenerate the game plan.")
        for index, item in enumerate(value):
            _check(schema["items"], item, f"{path}[{index}]")


def _color(value, fallback):
    """Normalize planner colors to #rrggbb; an unreadable color falls back instead of failing the game."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", value.strip())
    if not match:
        return fallback
    digits = match[1] if len(match[1]) == 6 else "".join(digit * 2 for digit in match[1])
    return "#" + digits.lower()


def validate_spec(spec, prompt, genre="platformer"):
    _check(PLANNERS[genre][1], spec, "plan")
    spec["palette"] = [_color(color, fallback) for color, fallback in zip(spec["palette"], ["#2b3a67", "#4f9d4f", "#7b5cd6", "#f2c14e", "#e86a5a"] * 4)]
    for world in spec["worlds"]:
        world["background"] = _color(world["background"], "#6fb7e8")
        world["guardian"]["taunt"] = world["guardian"]["taunt"].strip(" \u00a0\"\u201c\u201d{},")
    spec["level_count"] = requested_counts(prompt)["levels"]
    spec["prompt"] = prompt
    spec["genre"] = genre
    return spec


ISOLATED = ("Draw only the character itself, isolated on a plain pure white background: "
            "no ground, floor, grass, plants, rocks, sand, water, lava, platform, island, shadow, effects or text.")
# A creature role would otherwise replace the person entirely, so the person wears a costume of it.
LIKENESS = ("It must clearly be the same human person as in the photo: copy their gender, age, face, skin tone, hair, headwear and facial features "
            "exactly as the photo shows them, adding nothing they do not have. Never turn them into an animal, a creature or a child.")


def portrait_tasks(task, reference, palette):
    """A character task redrawn from a portrait photo, plus a funny storyteller face of the same person.

    A shooter's craft keeps its design; the person becomes the face of its pilot."""
    if task["role"] == "ship":
        character, outfit = task, f"a costume inspired by: {task['subject']}"
    else:
        # The planned look (a creature, a childlike mood) overrides the photo, so the person keeps only the role and the game's colors.
        outfit = f"an adventure outfit as {'the brave hero' if task['role'] == 'hero' else 'the villain boss'} of the game. Colors: {', '.join(palette)}."
        character = {**task, "reference": reference, "subject": f"The same person from the reference, wearing {outfit}",
                     "prompt": f"Turn the person in the reference photo into ONE pixel art game sprite of that same person wearing {outfit} "
                               f"{LIKENESS} Shown {task['motion']}. Full body side view facing right, centered with a wide empty margin. {ISOLATED}"}
    face = {"id": f"face_{task['id']}", "role": "face", "size": [512, 512], "reference": reference,
            "prompt": f"Funny pixel art storyteller portrait of the person in the reference photo as a cartoon caricature: head and shoulders, "
                      f"talking with a huge grin and raised eyebrows, wearing {outfit} {LIKENESS} Facing the "
                      "viewer, centered with a wide empty margin, plain pure white background, no frame, no text."}
    return character, face


def asset_inventory(spec):
    style = f"{spec['aesthetic']} Colors: {', '.join(spec['palette'])}."
    hero = spec["hero"]["description"]

    def character(name, role, description, motion):
        return {"id": name, "role": role, "size": [512, 512], "motion": motion, "subject": f"{description}. {style}",
                "prompt": f"Pixel art game sprite of ONE character: {description}. Shown {motion}. {style} Full body side view facing right, "
                          f"centered with a wide empty margin. {ISOLATED}"}

    def thing(name, role, description, fit):
        return {"id": name, "role": role, "size": [512, 512], "fit": fit,
                "prompt": f"Pixel art game sprite of ONE {description}. Centered with a wide empty margin, "
                          f"plain pure white background, no shadow, no text. {style}"}

    def tile(name, description, fill=False):
        return {"id": name, "role": "tile", "size": [512, 512], "fill": fill,
                "prompt": f"Pixel art square game tile texture filling the entire frame edge to edge, flat front view "
                          f"without perspective: {description}. No text. {style}"}

    shooter, topdown = spec.get("genre") == "shooter", spec.get("genre") == "topdown"
    game_kind, actor = ("vertical scrolling shooter", "craft from the reference image flies") if shooter else (
        "top-down dungeon" if topdown else "side-scrolling", "character from the reference image appears")

    def scene(name, description, reference=None):
        if reference:
            description = f"The {actor} in this scene: {description}"
        task = {"id": name, "role": "scene", "size": [1024, 512],
                "prompt": f"Pixel art illustration for a {game_kind} game: {description}. No text, no lettering. {style}"}
        if reference:
            task["reference"] = reference
        return task

    # A top-down dungeon has the side-view dungeon's cast and items; only its map tiles are seen from above.
    items, dungeon = spec["items"], spec.get("genre") in ("dungeon", "topdown")
    if shooter:
        return shooter_inventory(spec, style, thing, scene)
    tasks = [character("hero", "hero", hero, f"standing upright, ready to run{', jump and fight, empty-handed' if dungeon else ' and jump'}"),
             scene("splash", spec["asset_prompts"]["splash"], "hero"),
             scene("story_intro", spec["asset_prompts"]["story_intro"], "hero"),
             scene("story_ending", spec["asset_prompts"]["ending"], "hero"),
             thing("collectible", "item", items["collectible"]["description"], [32, 32])]
    if dungeon:
        tasks += [thing(name, "item", items[name]["description"], [32, 32]) for name in ("treasure", "key", "potion")]
        tasks += [thing(name, "item", f"weapon item icon: {spec['weapons'][name]['description']}, shown on its own, side view", [32, 32])
                  for name in WEAPONS]
        tasks += [thing(name, "item", f"armor item icon: {spec['armor'][name]['description']}, shown on its own, front view", [32, 32])
                  for name in ARMOR]
        tasks += [thing("chest", "item", f"{items['chest']['description']}, closed, front view", [48, 40]),
                  {**thing("chest_open", "item", "the same treasure chest from the reference image, now OPEN with its lid raised "
                                                 "and glowing treasure inside, front view", [48, 40]), "reference": "chest"},
                  thing("flag", "item", f"glowing checkpoint lantern on a tall iron post for {spec['title']}", [32, 64]),
                  thing("exit", "item", "heavy dungeon exit door with iron bands and a big keyhole, front view", [64, 96])]
    else:
        tasks += [thing("power", "item", items["power"]["description"], [32, 32]),
                  thing("protection", "item", items["protection"]["description"], [32, 32]),
                  thing("projectile", "item", items["projectile"]["description"], [24, 24]),
                  thing("flag", "item", f"checkpoint banner flag on a tall pole for {spec['title']}", [32, 64]),
                  thing("exit", "item", f"magical exit gateway doorway for {spec['title']}, front view", [64, 96])]
    for index, world in enumerate(spec["worlds"]):
        enemies = world["enemies"]
        if topdown:
            # Tileset frames: wall face (where floor lies below a wall), floor, wall top.
            tasks += [
                {**scene(f"background_w{index}", f"wide panoramic view of {world['description']}, with arches, pillars, torches and "
                                                 "layered depth, no characters"), "role": "background"},
                scene(f"story_w{index}", world["story"], "hero"),
                tile(f"ground_w{index}", f"the vertical front face of a dungeon wall built of {world['terrain']}: fitted stone blocks with dark "
                                        "mortar lines and a lighter worn capstone edge along the top edge"),
                tile(f"platform_w{index}", f"a dungeon floor seen from directly above: {world['terrain']} flagstones with thin cracks, evenly lit"),
                tile(f"brick_w{index}", f"the flat top of a thick dungeon wall seen from directly above: rough dark {world['terrain']} capstones, "
                                       "much darker than the floor"),
            ]
        elif dungeon:
            tasks += [
                {**scene(f"background_w{index}", f"wide panoramic view of the inner back wall of {world['description']}, with arches, "
                                                 "pillars, torches and layered depth, no characters, no floor in the foreground"), "role": "background"},
                scene(f"story_w{index}", world["story"], "hero"),
                tile(f"ground_w{index}", f"side view cross-section of a dungeon floor block: {world['terrain']} as a thin worn floor surface "
                                        "along the top edge, solid stone filling everything below it", True),
                tile(f"platform_w{index}", f"one solid square stone ledge block made of {world['terrain']} with beveled edges and a worn top edge, "
                                          "filling the whole frame"),
                tile(f"brick_w{index}", f"dungeon wall masonry of {world['terrain']}: large fitted stone blocks with dark mortar lines"),
            ]
        else:
            tasks += [
                {**scene(f"background_w{index}", f"wide panoramic background of {world['description']}, distant scenery with layered "
                                                 "depth and open sky in the upper half, no characters, no foreground ground"), "role": "background"},
                scene(f"story_w{index}", world["story"], "hero"),
                tile(f"ground_w{index}", f"side view cross-section of a ground block: {world['terrain']} as a thin surface layer along the top edge, "
                                        "solid soil or stone filling everything below it", True),
                tile(f"platform_w{index}", f"one solid square building block made of {world['terrain']} with beveled edges and a bright top edge, "
                                          "filling the whole frame, no sky and no scenery"),
                tile(f"brick_w{index}", f"breakable brick block with clear bricks and mortar lines, colored to match {world['terrain']}"),
                tile(f"reward_w{index}", "shiny golden treasure block with a beveled border and a raised round gem emblem in the center"),
            ]
        tasks += [
            thing(f"hazard_w{index}", "item", f"compact cluster of three {world['hazard']} pointing upward, as tall as it is wide, side view", [32, 32]),
            character(f"patrol_w{index}", "enemy", enemies["patrol"]["description"], "walking on its feet"),
            character(f"hopper_w{index}", "enemy", enemies["hopper"]["description"], "hopping with springy legs"),
            character(f"flyer_w{index}", "enemy", enemies["flyer"]["description"], "flying with flapping wings"),
            character(f"guardian_w{index}", "guardian", world["guardian"]["description"], "as a large imposing boss, stomping forward"),
        ]
        if dungeon:
            tasks.append(character(f"ghost_w{index}", "enemy", enemies["ghost"]["description"], "floating and drifting with a wavy ghostly tail"))
    return tasks


def shooter_inventory(spec, style, thing, scene):
    """Top-down crafts in three upgrade stages, enemies and guardians, vertically scrolling backgrounds and pickups."""
    hero, items = spec["hero"], spec["items"]

    # "Nose pointing UP" was ignored (dragons came out head down); naming where the head and tail sit is followed.
    facing = "flying toward the top of the image: its head or front at the TOP edge, its tail or rear at the BOTTOM edge, its back toward the viewer"

    def ship(name, description, subject, fit, view=f"seen from directly above, {facing}"):
        return {"id": name, "role": "ship", "size": [512, 512], "fit": fit, "subject": f"{subject}. {style}",
                "prompt": f"Pixel art top-down game sprite of ONE {description}, {view}. "
                          f"Small and centered with a wide empty margin on every side, nothing touches the image edges. {style} {ISOLATED}"}

    # The pilot's planned look would fight a portrait photo, so the costume comes from the craft.
    pilot = f"a pilot's flying outfit matching this craft: {hero['description']}"

    def upgrade(name, change):
        return {**ship(name, "", pilot, [64, 64]), "reference": "hero",
                "prompt": f"The same craft from the reference image, upgraded: {change}. Seen from directly above, {facing}, "
                          f"bigger and more powerful, same colors and style. Centered with a wide empty margin on every side, nothing touches the image edges. {ISOLATED}"}

    tasks = [ship("hero", hero["description"], pilot, [64, 64]), upgrade("hero_2", hero["upgrade"]), upgrade("hero_3", hero["final"]),
             scene("splash", spec["asset_prompts"]["splash"], "hero"),
             scene("story_intro", spec["asset_prompts"]["story_intro"], "hero"),
             scene("story_ending", spec["asset_prompts"]["ending"], "hero"),
             thing("collectible", "item", items["collectible"]["description"], [32, 32]),
             thing("power", "item", items["power"]["description"], [32, 32]),
             thing("bomb", "item", items["bomb"]["description"], [32, 32]),
             thing("shield", "item", items["shield"]["description"], [32, 32]),
             thing("option", "item", f"{items['option']['description']}, seen from directly above, its front at the TOP edge", [32, 32]),
             thing("projectile", "item", f"{items['projectile']['description']}, flying straight UP, seen from above", [24, 24])]
    for index, world in enumerate(spec["worlds"]):
        enemies = world["enemies"]
        tasks += [
            {**scene(f"background_w{index}", f"top-down aerial view looking straight down at {world['description']}, the landscape fills the "
                                             "whole frame, no horizon, no sky, no characters, no aircraft"), "role": "background",
             "size": [512, 1024], "vertical": True},
            scene(f"story_w{index}", world["story"], "hero"),
            ship(f"fighter_w{index}", enemies["fighter"]["description"], enemies["fighter"]["description"], [48, 48]),
            ship(f"gunship_w{index}", enemies["gunship"]["description"], enemies["gunship"]["description"], [80, 80]),
            # Turrets stand still and are never flipped, so they need no heading (one pushed a fired beam into the border).
            ship(f"turret_w{index}", f"{enemies['turret']['description']}, fixed on the ground", enemies["turret"]["description"], [48, 48],
                 "seen from directly above"),
            ship(f"guardian_w{index}", f"giant boss: {world['guardian']['description']}", f"the commander of {world['guardian']['description']}", [192, 192]),
        ]
    return tasks


GROUND = 576
# Block rows leave 80 pixels of headroom over the 48-pixel hero, and the 108-pixel jump still bumps them.
BLOCKS = 416
SECTIONS = {
    "mixed": {"enemies": 2, "gap": 2, "blocks": 2, "pillars": 2, "plateau": 2, "hazard": 1, "bridge": 1, "terraces": 1, "moving": 1, "treasure": 1},
    "hills": {"plateau": 3, "pillars": 2, "enemies": 2, "blocks": 1, "hazard": 1},
    "bridges": {"bridge": 3, "moving": 2, "gap": 2, "enemies": 1, "blocks": 1},
    "towers": {"pillars": 3, "terraces": 2, "blocks": 1, "enemies": 1},
    "treasure": {"treasure": 3, "blocks": 2, "terraces": 1, "enemies": 1},
    "pits": {"gap": 3, "hazard": 2, "bridge": 1, "enemies": 1},
}


def build_level(rng, pattern, difficulty, primary, guardian):
    """Arrange fixed, jump-tested challenge sections; 32-pixel tiles with the ground surface at y=576."""
    heights, extra, coins, enemies, moving, powerups = {}, [], [], [], [], []
    kinds = ["patrol"] + ["hopper"] * (difficulty > 0.15) + ["flyer"] * (difficulty > 0.3)
    cursor = 0

    def flat(count, height=0):
        nonlocal cursor
        for column in range(cursor, cursor + count):
            heights[column] = height
        cursor += count

    def enemy(column, height=0):
        kind = primary if rng.random() < 0.6 else rng.choice(kinds)
        # Flyers cruise above the hero's head: walk under them or jump to stomp.
        enemies.append({"x": column * 32 + 16, "y": GROUND - 56 - height * 32 - 80 * (kind == "flyer"), "kind": kind})

    def coin_row(first, count, y):
        coins.extend({"x": (first + n) * 32 + 16, "y": y} for n in range(count))

    flat(12)
    if guardian:
        powerups.append({"x": 176, "y": 544, "kind": "projectile"})
    sections = 9 + round(difficulty * 7)
    weights = SECTIONS[pattern]
    checkpoint = None
    for section in range(sections):
        if section == sections // 2:
            flat(8)
            checkpoint = {"x": (cursor - 4) * 32, "y": GROUND - 32}
        kind = rng.choices(list(weights), list(weights.values()))[0]
        if kind == "enemies":
            flat(11)
            for n in range(1 + (difficulty > 0.35) + (difficulty > 0.75)):
                enemy(cursor - 10 + n * 4)
        elif kind == "gap":
            flat(2)
            width = 2 + (difficulty > 0.35) + (difficulty > 0.7)
            for n in range(width + 2):
                coins.append({"x": (cursor - 1 + n) * 32 + 16, "y": 488 - 24 * min(n, width + 1 - n)})
            cursor += width
            flat(3)
        elif kind == "blocks":
            flat(2)
            first = cursor
            flat(13)
            for n, block in enumerate(rng.choice((("brick", "reward", "brick", "power", "brick"),
                                                  ("reward", "brick", "reward", "brick", "reward"),
                                                  ("brick", "brick", "power", "brick", "brick")))):
                extra.append([(first + 2 + n) * 32, BLOCKS, block])
            if rng.random() < 0.5:
                coin_row(first + 2, 5, 528)
            enemy(first + 12)
        elif kind == "pillars":
            flat(3)
            for n in range(1 + (difficulty > 0.3)):
                flat(2, 2 + (rng.random() < difficulty * 0.6))
                coin_row(cursor - 2, 2, GROUND - 32 * heights[cursor - 1] - 24)
                flat(5)
                if n == 0:
                    enemy(cursor - 3)
        elif kind == "plateau":
            flat(2)
            height, length = 1 + (difficulty > 0.4 and rng.random() < 0.5), rng.randrange(6, 10)
            flat(length, height)
            coin_row(cursor - length + 1, length - 2, GROUND - 32 * height - 24)
            enemy(cursor - length // 2, height)
            flat(3)
        elif kind == "hazard":
            flat(3)
            width = 1 + (difficulty > 0.5)
            extra.extend([(cursor + n) * 32, GROUND - 32, "hazard"] for n in range(width))
            coin_row(cursor, width, 440)
            flat(width)
            flat(4)
        elif kind == "bridge":
            flat(2)
            width = 4 + (difficulty > 0.5)
            first = cursor
            cursor += width
            middle = first + width // 2 - 1
            extra.extend([[(middle + n) * 32, 512, "platform"] for n in range(2)])
            coin_row(middle, 2, 488)
            flat(3)
        elif kind == "terraces":
            flat(2)
            first = cursor
            flat(13)
            for n, y in enumerate((480, 416, 352)):
                extra.extend([(first + n * 3 + m) * 32, y, "platform"] for m in range(3))
                coin_row(first + n * 3, 3, y - 24)
            extra.append([(first + 7) * 32, 224, "reward"])
            if rng.random() < 0.3:
                powerups.append({"x": (first + 7) * 32 + 16, "y": 328, "kind": "protection"})
        elif kind == "moving":
            flat(2)
            moving.append({"x": cursor * 32 + 48, "y": 480, "width": 96, "range": 64, "speed": 50})
            cursor += 3
            flat(3)
        elif kind == "treasure":
            flat(2)
            first = cursor
            flat(10)
            coin_row(first + 1, 8, 528)
            extra.extend([(first + 3 + n * 2) * 32, BLOCKS, "reward" if n != 1 else "power"] for n in range(3))
        flat(2)
    if guardian:
        # Restock the projectile at the arena so a checkpoint respawn does not face the guardian unarmed.
        powerups.append({"x": (cursor + 1) * 32 + 16, "y": 544, "kind": "projectile"})
        flat(20)
        enemies.append({"x": (cursor - 8) * 32 + 16, "y": GROUND - 56, "kind": "guardian"})
        exit_column = cursor - 3
    else:
        flat(3)
        for step in range(1, 5):
            flat(1, step)
        flat(1, 4)
        flat(10)
        exit_column = cursor - 5
    tiles = [[column * 32, y, "ground"] for column, height in sorted(heights.items())
             for y in range(GROUND - 32 * height, GROUND + 64, 32)]
    return {"width": cursor * 32, "height": 640, "tiles": tiles + extra, "coins": coins, "enemies": enemies,
            "spawn": {"x": 80, "y": 480}, "checkpoint": checkpoint, "exit": {"x": exit_column * 32 + 16, "y": GROUND - 48},
            "powerups": powerups, "moving_platforms": moving}


ROOMS = {
    "mixed": {"hall": 2, "ledges": 2, "traps": 1, "crypt": 1, "vault": 1, "pillars": 1},
    "halls": {"hall": 3, "ledges": 1, "pillars": 1},
    "crypt": {"crypt": 3, "hall": 1, "ledges": 1},
    "traps": {"traps": 3, "pillars": 1, "hall": 1},
    "vaults": {"vault": 3, "hall": 1, "traps": 1},
    "towers": {"ledges": 3, "pillars": 2, "hall": 1},
}
# The ceiling reaches down to y=160 so it stays on screen; doorways between rooms are five tiles tall,
# so walls never block a walking or jumping hero.
CEILING = 160
DOOR_TOP = GROUND - 160


def build_dungeon_level(rng, pattern, difficulty, primary, guardian, level_index):
    """Side-view rooms behind a ceiling, joined by doorways; chests hold weapons, armor, potions, treasure and the exit key."""
    heights, extra, coins, enemies, chests, walls = {}, [], [], [], [], []
    kinds = ["patrol"] + ["hopper"] * (difficulty > 0.15) + ["flyer"] * (difficulty > 0.3)
    rooms = [rng.choices(list(ROOMS[pattern]), list(ROOMS[pattern].values()))[0] for _ in range(4 + round(difficulty * 5))]
    if primary == "ghost" and "crypt" not in rooms:
        rooms[rng.randrange(len(rooms))] = "crypt"
    ghosts = "crypt" in rooms
    cursor = 0

    def flat(count, height=0):
        nonlocal cursor
        for column in range(cursor, cursor + count):
            heights[column] = height
        cursor += count

    def enemy(column, kind=None, height=0):
        kind = kind or (primary if primary != "ghost" and rng.random() < 0.6 else rng.choice(kinds))
        y = GROUND - 140 if kind == "ghost" else GROUND - 56 - height * 32 - 80 * (kind == "flyer")
        enemies.append({"x": column * 32 + 16, "y": y, "kind": kind})

    def chest(column, contents, y=GROUND):
        chests.append({"x": column * 32 + 16, "y": y - 20, "contents": contents})

    def coin_row(first, count, y):
        coins.extend({"x": (first + n) * 32 + 16, "y": y} for n in range(count))

    def doorway():
        walls.append(cursor)
        flat(2)

    flat(2)
    first_weapon = ("blaster", "throwable", "laser")[level_index % 3] if level_index < 3 else rng.choice(("blaster", "throwable", "laser"))
    flat(14)
    chest(cursor - 7, f"weapon:{first_weapon}")
    if ghosts:
        chest(cursor - 3, "weapon:spirit")
    key_room = len(rooms) // 2 + rng.randrange(max(1, len(rooms) - len(rooms) // 2))
    armor = ARMOR[level_index % 3]
    checkpoint = None
    for number, room in enumerate(rooms):
        doorway()
        if number == len(rooms) // 2:
            flat(4)
            checkpoint = {"x": (cursor - 2) * 32, "y": GROUND - 32}
        first = cursor
        if room == "hall":
            flat(18)
            for n in range(1 + (difficulty > 0.35) + (difficulty > 0.7)):
                enemy(first + 6 + n * 5)
            coin_row(first + 2, 4, GROUND - 56)
        elif room == "ledges":
            flat(18)
            for n, y in enumerate((480, 384, 288)):
                extra.extend([(first + 3 + n * 4 + m) * 32, y, "platform"] for m in range(3))
                coin_row(first + 3 + n * 4, 3, y - 24)
            chest(first + 12, rng.choice(("treasure", "potion", f"armor:{armor}")), 288)
            enemy(first + 15)
        elif room == "traps":
            flat(3)
            for _ in range(2 + (difficulty > 0.5)):
                width = 1 + (difficulty > 0.4 and rng.random() < 0.5)
                extra.extend([(cursor + n) * 32, GROUND - 32, "hazard"] for n in range(width))
                coin_row(cursor, width, 440)
                flat(width)
                flat(5)
        elif room == "crypt":
            flat(18)
            for n in range(1 + (difficulty > 0.4)):
                enemy(first + 9 + n * 6, "ghost")
            coin_row(first + 3, 6, GROUND - 56)
        elif room == "vault":
            flat(16)
            chest(first + 5, "treasure")
            chest(first + 10, rng.choice(("potion", f"armor:{armor}")))
            coin_row(first + 4, 8, GROUND - 120)
            enemy(first + 13)
        elif room == "pillars":
            flat(3)
            for _ in range(2):
                flat(2, 2 + (rng.random() < difficulty * 0.6))
                coin_row(cursor - 2, 2, GROUND - 32 * heights[cursor - 1] - 24)
                flat(5)
            enemy(cursor - 3)
        if number == key_room and not guardian:
            flat(4)
            chest(cursor - 2, "key")
    doorway()
    if guardian:
        flat(24)
        enemies.append({"x": (cursor - 9) * 32 + 16, "y": GROUND - 56, "kind": "guardian"})
        exit_column = cursor - 3
    else:
        flat(12)
        exit_column = cursor - 4
    flat(2)
    tiles = [[column * 32, y, "ground"] for column, height in sorted(heights.items())
             for y in range(GROUND - 32 * height, GROUND + 64, 32)]
    tiles += [[column * 32, y, "wall"] for column in range(cursor) for y in range(0, CEILING, 32)]
    for column in [0, cursor - 2] + walls:
        bottom = GROUND if column in (0, cursor - 2) else DOOR_TOP
        tiles += [[(column + n) * 32, y, "wall"] for n in range(2) for y in range(CEILING, bottom, 32)]
    return {"width": cursor * 32, "height": 640, "tiles": tiles + extra, "coins": coins, "enemies": enemies, "chests": chests,
            "spawn": {"x": 112, "y": 480}, "checkpoint": checkpoint, "exit": {"x": exit_column * 32 + 16, "y": GROUND - 48},
            "locked": not guardian, "powerups": [], "moving_platforms": []}


CHAMBERS = {
    "mixed": {"hall": 2, "pillars": 1, "traps": 1, "crypt": 1, "vault": 1, "maze": 1},
    "halls": {"hall": 3, "pillars": 2, "vault": 1},
    "crypt": {"crypt": 3, "hall": 1, "pillars": 1},
    "traps": {"traps": 3, "pillars": 1, "hall": 1},
    "vaults": {"vault": 3, "hall": 1, "traps": 1},
    "maze": {"maze": 3, "pillars": 1, "hall": 1},
}
# Rooms are 13 x 9 floor tiles inside one-tile walls; doorways are the middle three tiles of a shared wall.
# Pillars, traps and wall stubs keep off the middle three rows and columns, so every doorway joins every other.
ROOM_W, ROOM_H = 13, 9
# Each quarter of a room: its 2 x 2 block of pillars or traps, and the corner tile beside it where a monster waits.
CORNERS = (((2, 1), (1, 1)), ((9, 1), (11, 1)), ((2, 6), (1, 7)), ((9, 6), (11, 7)))


def build_topdown_level(rng, pattern, difficulty, primary, guardian, level_index):
    """An overhead map of rooms joined by doorways: '#' wall, '.' floor, '^' floor trap. Positions are the feet of what stands there."""
    count = 4 + round(difficulty * 5)
    rooms, doors = [(0, 0)], set()
    while len(rooms) < count:
        gx, gy = rng.choice(rooms)
        dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
        room = (gx + dx, gy + dy)
        if room not in rooms and 0 <= room[0] < 4 and 0 <= room[1] < 3:
            rooms.append(room)
            doors.add(frozenset(((gx, gy), room)))
    for room in rooms[1:]:
        # A few extra doorways make loops, so a monster in one doorway does not seal the way on.
        for other in ((room[0] + 1, room[1]), (room[0], room[1] + 1)):
            if other in rooms and rng.random() < 0.25:
                doors.add(frozenset((room, other)))
    left, top = min(x for x, _ in rooms), min(y for _, y in rooms)
    rooms = [(x - left, y - top) for x, y in rooms]
    doors = {frozenset((a[0] - left, a[1] - top) for a in door) for door in doors}
    columns, rows = (max(x for x, _ in rooms) + 1) * (ROOM_W + 1) + 1, (max(y for _, y in rooms) + 1) * (ROOM_H + 1) + 1
    grid = [["#"] * columns for _ in range(rows)]
    origin = {room: (room[0] * (ROOM_W + 1) + 1, room[1] * (ROOM_H + 1) + 1) for room in rooms}
    for x, y in origin.values():
        for row in range(y, y + ROOM_H):
            grid[row][x:x + ROOM_W] = ["."] * ROOM_W
    for door in doors:
        a, b = sorted(door)
        x, y = origin[a]
        if a[0] != b[0]:
            for row in range(y + ROOM_H // 2 - 1, y + ROOM_H // 2 + 2):
                grid[row][x + ROOM_W] = "."
        else:
            for column in range(x + ROOM_W // 2 - 1, x + ROOM_W // 2 + 2):
                grid[y + ROOM_H][column] = "."
    # Rooms in order of their distance through doorways from the first; the exit is in the farthest.
    links = {room: [other for door in doors if room in door for other in door if other != room] for room in rooms}
    order, parent = [rooms[0]], {rooms[0]: None}
    for room in order:
        for other in sorted(links[room]):
            if other not in parent:
                parent[other] = room
                order.append(other)
    path, room = [], order[-1]
    while room:
        path.append(room)
        room = parent[room]
    path.reverse()
    point = lambda room, cx, cy: {"x": (origin[room][0] + cx) * 32 + 16, "y": (origin[room][1] + cy) * 32 + 16}
    coins, enemies, chests = [], [], []
    kinds = ["patrol"] + ["hopper"] * (difficulty > 0.15) + ["flyer"] * (difficulty > 0.3)

    def enemy(room, cx, cy, kind=None):
        kind = kind or (primary if primary != "ghost" and rng.random() < 0.6 else rng.choice(kinds))
        enemies.append({**point(room, cx, cy), "kind": kind})

    def chest(room, cx, cy, contents):
        chests.append({**point(room, cx, cy), "contents": contents})

    start, exit_room = rooms[0], path[-1]
    plans = {room: rng.choices(list(CHAMBERS[pattern]), list(CHAMBERS[pattern].values()))[0] for room in order[1:]}
    if primary == "ghost" and "crypt" not in plans.values():
        plans[rng.choice(order[1:])] = "crypt"
    plans[start] = "start"
    first_weapon = ("blaster", "throwable", "laser")[level_index % 3] if level_index < 3 else rng.choice(("blaster", "throwable", "laser"))
    chest(start, 3, 2, f"weapon:{first_weapon}")
    if "crypt" in plans.values():
        chest(start, 9, 2, "weapon:spirit")
    armor = ARMOR[level_index % 3]
    fights = 1 + (difficulty > 0.35) + (difficulty > 0.7)
    for room, plan in plans.items():
        corners = list(CORNERS)
        rng.shuffle(corners)
        ox, oy = origin[room]
        if plan in ("hall", "pillars", "maze"):
            for _, (cx, cy) in corners[:fights]:
                enemy(room, cx, cy)
            coins.extend(point(room, 4 + n, 4) for n in range(0, 5, 2))
        if plan == "pillars":
            for (cx, cy), _ in corners:
                for x, y in ((cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1)):
                    grid[oy + y][ox + x] = "#"
        elif plan == "maze":
            # Wall stubs reach in from the top and bottom walls beside the doorways.
            for cx, cy in rng.sample(((3, 0), (9, 0), (3, 6), (9, 6)), 3):
                for y in range(cy, cy + 3):
                    grid[oy + y][ox + cx] = "#"
        elif plan == "traps":
            for (cx, cy), _ in corners[:2 + (difficulty > 0.5)]:
                for x, y in ((cx, cy), (cx + 1, cy), (cx + 1, cy + 1)):
                    grid[oy + y][ox + x] = "^"
                coins.append(point(room, cx, cy + 1))
            enemy(room, 6, 4 + rng.choice((-2, 2)))
        elif plan == "crypt":
            for _, (cx, cy) in corners[:1 + (difficulty > 0.4)]:
                enemy(room, cx, cy, "ghost")
            coins.extend(point(room, 3 + n, 4) for n in range(0, 7, 2))
        elif plan == "vault":
            chest(room, 2, 2, "treasure")
            chest(room, 10, 6, rng.choice(("potion", f"armor:{armor}")))
            coins.extend(point(room, cx, cy) for cx in (3, 9) for cy in (6, 2))
            enemy(room, 10, 2)
    if not guardian:
        # The key waits in a room off the straight way to the exit when there is one.
        side = [room for room in order[1:] if room not in path] or path[1:-1] or [exit_room]
        chest(side[-1], 6, 2, "key")
    else:
        enemies.append({**point(exit_room, 6, 5), "kind": "guardian"})
    middle = order[len(order) // 2]
    return {"map": ["".join(row) for row in grid], "width": columns * 32, "height": rows * 32, "rooms": len(rooms),
            "coins": coins, "enemies": enemies, "chests": chests, "spawn": point(start, 6, 4), "checkpoint": point(middle, 6, 4),
            "exit": point(exit_room, 6, 0), "locked": not guardian, "guardian_hp": 10 + round(8 * difficulty) if guardian else 0}


WAVES = {
    "mixed": {"fighter": 3, "gunship": 1, "turret": 1},
    "squadrons": {"fighter": 5, "gunship": 1},
    "armada": {"gunship": 3, "fighter": 2},
    "fortress": {"turret": 3, "fighter": 1, "gunship": 1},
    "gauntlet": {"fighter": 3, "turret": 2, "gunship": 1},
    "treasure": {"fighter": 4, "gunship": 1},
}
FORMATIONS = {"fighter": ("line", "vee", "column", "sweep"), "gunship": ("hover",), "turret": ("ground",)}
SCROLL = 80


def build_shooter_level(rng, pattern, difficulty, primary, guardian):
    """Enemy waves along a vertical scroll. "at" is the distance scrolled in pixels, x a fraction of the playfield width."""
    length = 4000 + round(difficulty * 36) * 100
    spacing = (400 - 170 * difficulty) * (0.75 if pattern == "gauntlet" else 1)
    weights = WAVES[pattern]
    waves, at = [], 520
    while at < length - 360:
        kind = primary if rng.random() < 0.4 else rng.choices(list(weights), list(weights.values()))[0]
        formation = rng.choice(FORMATIONS[kind])
        count = {"fighter": 3 + round(difficulty * 3) + (formation == "column"), "gunship": 1 + (difficulty > 0.5), "turret": 2 + (difficulty > 0.4)}[kind]
        waves.append({"at": at, "kind": kind, "formation": formation, "x": round(rng.uniform(0.25, 0.75), 2), "count": count,
                      "fire": kind != "fighter" or rng.random() < difficulty})
        at += round(spacing * rng.uniform(0.85, 1.2))
    checkpoint = length // 200 * 100
    # A checkpoint start has a fresh craft, so power-ups follow the checkpoint too; the guardian arena restocks power and bombs.
    powerups = [{"at": 700, "kind": "power"}, {"at": length // 4, "kind": "power"}, {"at": length * 7 // 20, "kind": "option"},
                {"at": length * 2 // 5, "kind": rng.choice(("shield", "bomb"))}, {"at": checkpoint + 150, "kind": "power"},
                {"at": checkpoint + 350, "kind": "power"}, {"at": checkpoint + 550, "kind": "option"}, {"at": length * 4 // 5, "kind": "power"}]
    if guardian:
        powerups += [{"at": length - 600, "kind": "bomb"}, {"at": length - 400, "kind": "shield"}]
    for item in powerups:
        item["x"] = round(rng.uniform(0.3, 0.7), 2)
    medals = [{"at": at, "x": round(rng.uniform(0.2, 0.8), 2), "count": 5}
              for at in range(900, length - 300, 500 if pattern == "treasure" else 1100)]
    return {"length": length, "speed": SCROLL, "bullet_speed": 150 + round(70 * difficulty), "waves": waves,
            "powerups": sorted(powerups, key=lambda item: item["at"]), "medals": medals, "checkpoint": checkpoint,
            "boss_hp": 140 + round(180 * difficulty) if guardian else 0}


def build_campaign(spec, seed):
    game = copy.deepcopy(spec)
    game["seed"] = int(seed)
    game["version"] = 3
    game["gameplay_version"] = "1.1"
    count = int(game["level_count"])
    worlds = game["worlds"][:count]
    game["worlds"] = worlds
    per_world, remainder = divmod(count, len(worlds))
    index = 0
    for world_index, world in enumerate(worlds):
        concepts = world["levels"]
        levels = []
        world_level_count = per_world + (world_index < remainder)
        for local in range(world_level_count):
            level_seed = int(seed) + index * 104729
            concept = concepts[local % len(concepts)]
            guardian = local == world_level_count - 1
            difficulty = (world_index + local / world_level_count) / len(worlds)
            name = concept["name"]
            if local >= len(concepts):
                name = f"{name} — {local // len(concepts) + 1}"
            rng = random.Random(level_seed)
            if game.get("genre") == "dungeon":
                layout = build_dungeon_level(rng, concept["pattern"], difficulty, concept["enemy_kind"], guardian, index)
            elif game.get("genre") == "topdown":
                layout = build_topdown_level(rng, concept["pattern"], difficulty, concept["enemy_kind"], guardian, index)
            elif game.get("genre") == "shooter":
                layout = build_shooter_level(rng, concept["pattern"], difficulty, concept["enemy_kind"], guardian)
            else:
                layout = build_level(rng, concept["pattern"], difficulty, concept["enemy_kind"], guardian)
            levels.append({**concept, "name": name, "seed": level_seed, "guardian": guardian, **layout})
            index += 1
        world["levels"] = levels
    return game


def repair_failed_sections(game, validation):
    """Flatten the failed stretch of a level to plain ground, keeping guardians and the exit."""
    levels = [level for world in game["worlds"] for level in world["levels"]]
    repairs = []
    for result in validation.get("results", []):
        if result.get("passed") or not isinstance(result.get("level"), int):
            continue
        level_index = result["level"]
        level = levels[level_index]
        if "waves" in level:
            repairs += _repair_shooter(level_index, level, result.get("final", {}).get("distance", 0))
            continue
        if "map" in level:
            repairs += _repair_topdown(level_index, level, result.get("final", {}))
            continue
        x = min(level["width"] - 96, max(160, result.get("final", {}).get("x", 160)))
        start, end = max(0, int(x - 192) // 32 * 32), min(level["width"], int(x + 224) // 32 * 32)
        level["tiles"] = [tile for tile in level["tiles"] if not start <= tile[0] < end or tile[2] == "wall" or tile[2] == "ground" and tile[1] >= GROUND]
        ground = {(tile[0], tile[1]) for tile in level["tiles"] if tile[2] == "ground"}
        for column in range(start, end, 32):
            for y in (GROUND, GROUND + 32):
                if (column, y) not in ground:
                    level["tiles"].append([column, y, "ground"])
        level["enemies"] = [enemy for enemy in level["enemies"] if enemy["kind"] == "guardian" or not start <= enemy["x"] < end]
        level["moving_platforms"] = [platform for platform in level["moving_platforms"] if not start - 96 <= platform["x"] < end + 96]
        repairs.append({"level": level_index, "start": start, "end": end, "substitution": "grounded recovery section"})
    return repairs


def _repair_shooter(index, level, distance):
    """Thin the waves before the point where the craft was lost, or weaken a guardian that outlasted it."""
    if distance >= level["length"]:
        level["boss_hp"] = max(40, round(level["boss_hp"] * 0.7))
        return [{"level": index, "substitution": "weaker guardian"}]
    start, end = distance - 640, distance + 160
    removed = [wave for wave in level["waves"] if start <= wave["at"] < end] or [wave for wave in level["waves"] if wave["at"] < end][-1:]
    level["waves"] = [wave for wave in level["waves"] if wave not in removed]
    return [{"level": index, "start": start, "end": end, "substitution": "thinned enemy waves"}] if removed else []


def _repair_topdown(index, level, final):
    """Clear the monsters and floor traps around the place the hero was lost, or weaken a guardian that outlasted it."""
    x, y = final.get("x", level["spawn"]["x"]), final.get("y", level["spawn"]["y"])
    near = lambda px, py: abs(px - x) < 224 and abs(py - y) < 160
    enemies = [enemy for enemy in level["enemies"] if enemy["kind"] == "guardian" or not near(enemy["x"], enemy["y"])]
    rows = [[("." if cell == "^" and near(column * 32 + 16, row * 32 + 16) else cell) for column, cell in enumerate(line)] for row, line in enumerate(level["map"])]
    rows = ["".join(line) for line in rows]
    if len(enemies) == len(level["enemies"]) and rows == level["map"]:
        if not final.get("guardian"):
            return []
        level["guardian_hp"] = max(4, round(level["guardian_hp"] * 0.7))
        return [{"level": index, "substitution": "weaker guardian"}]
    level["enemies"], level["map"] = enemies, rows
    return [{"level": index, "x": x, "y": y, "substitution": "cleared monsters and traps"}]


ASSET_NAME = (r"(?:hero|hero_2|hero_3|items|flag|exit|chest|chest_open|splash|story_intro|story_ending|face_hero|"
              r"(?:background|story|tiles|patrol|hopper|flyer|ghost|fighter|gunship|turret|guardian|face_guardian)_w\d+)")
SOUNDS = ("jump", "coin", "hurt", "shot", "stomp", "power", "bump", "life", "victory")


def _tone(frequency, seconds, volume=3000, duty=0.5):
    count = int(22050 * seconds)
    samples = []
    for i in range(count):
        envelope = min(1, i / 60) * max(0, 1 - i / count) ** 0.6
        wave_value = 1 if frequency and (i * frequency / 22050) % 1 < duty else -1
        samples.append(int(volume * envelope * wave_value) if frequency else 0)
    return samples


def _sounds():
    """Original square-wave cues and a melody with bass, synthesized for every export (CC0)."""
    effects = {"jump": [(392, 0.05), (523, 0.05), (784, 0.07)], "coin": [(988, 0.05), (1319, 0.12)],
               "hurt": [(330, 0.08), (247, 0.08), (165, 0.14)], "shot": [(880, 0.03), (440, 0.05)],
               "stomp": [(196, 0.04), (392, 0.06)], "power": [(523, 0.06), (659, 0.06), (784, 0.06), (1047, 0.12)],
               "bump": [(147, 0.06)], "life": [(659, 0.07), (784, 0.07), (1319, 0.07), (1047, 0.07), (1175, 0.07), (1568, 0.15)],
               "victory": [(523, 0.12), (659, 0.12), (784, 0.12), (1047, 0.3)]}
    sounds = {name: sum((_tone(frequency, length) for frequency, length in notes), []) for name, notes in effects.items()}
    melody = [659, 0, 784, 659, 523, 587, 659, 0, 587, 523, 440, 0, 523, 587, 494, 0,
              659, 0, 784, 880, 784, 659, 587, 0, 523, 587, 659, 523, 440, 494, 523, 0]
    bass = [131, 196, 165, 196, 110, 165, 131, 165, 147, 220, 175, 220, 98, 147, 123, 147]
    lead = sum((_tone(note, 0.16, 1800, 0.25) for note in melody), [])
    low = sum((_tone(note, 0.32, 1400, 0.5) for note in bass), [])
    sounds["music"] = [a + b for a, b in zip(lead, low)]
    return sounds


def export_game(game, assets, destination, config, music=None):
    """Write the playable game; music maps track names to generated MP3 files, else one synthesized melody plays everywhere."""
    destination = Path(destination).resolve()
    archive_path = Path(str(destination) + ".zip")
    if not archive_path.resolve().is_relative_to(destination.parent):
        raise ValueError("The archive path escapes the export parent directory.")
    destination.mkdir(parents=True, exist_ok=True)
    if any(not re.fullmatch(ASSET_NAME, name) for name in assets):
        raise ValueError("Invalid asset identifier.")
    for name in ("hero", "items", "splash"):
        if name not in assets:
            raise ValueError(f"Missing generated {name} asset.")
    genre = game.get("genre", "platformer")
    engine_files = [ROOT / "web" / "engine" / f"{name}.js" for name in ENGINES[genre]]
    runtime_files = [ROOT / "web" / "index.html", ROOT / "vendor" / "phaser.min.js", ROOT / "vendor" / "PHASER-LICENSE.md", *engine_files]
    for source in runtime_files:
        if not source.is_file():
            raise FileNotFoundError(f"Missing bundled runtime file: {source.name}")
    export_files = ["index.html", "runtime.js", "game.json", "SERVING.txt", "vendor/phaser.min.js", "vendor/PHASER-LICENSE.md"]
    export_files += [f"assets/{name}.png" for name in sorted(assets)]
    bundled_font = ROOT / "vendor" / "DejaVuSans.ttf"
    if bundled_font.exists():
        export_files.extend(["vendor/DejaVuSans.ttf", "vendor/DEJAVU-LICENSE.txt"])
    export_files.extend(["validation.json", "replays.json", "manifest.json", "CREDITS.txt", "offline.js"])
    tracks = {f"music_{name}": f"audio/music_{name}.mp3" for name in music} if music else {"music": "audio/music.wav"}
    export_files.extend([*(f"audio/{name}.wav" for name in SOUNDS), *tracks.values()])
    for relative in export_files:
        if not (destination / relative).resolve().is_relative_to(destination):
            raise ValueError(f"Export path escapes the game directory: {relative}")
    (destination / "assets").mkdir(exist_ok=True)
    (destination / "vendor").mkdir(exist_ok=True)
    asset_paths = {}
    for name in sorted(assets):
        relative = f"assets/{name}.png"
        assets[name].save(destination / relative)
        asset_paths[name] = relative
    public_game = copy.deepcopy(game)
    public_game.pop("prompt", None)
    public_game.pop("validation", None)
    public_game.pop("replays", None)
    public_game.pop("asset_seeds", None)
    public_game["assets"] = asset_paths
    public_game["id"] = game.get("project_id") or hashlib.sha256(json.dumps(public_game, sort_keys=True).encode()).hexdigest()[:16]
    public_game["audio"] = {**{name: f"audio/{name}.wav" for name in SOUNDS}, **tracks}
    public_game["item_frames"] = {name: index for index, name in enumerate(ITEM_FRAMES[genre], 4)}
    (destination / "game.json").write_text(json.dumps(public_game, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copyfile(runtime_files[0], destination / "index.html")
    shutil.copyfile(runtime_files[1], destination / "vendor" / "phaser.min.js")
    shutil.copyfile(runtime_files[2], destination / "vendor" / "PHASER-LICENSE.md")
    # The game keeps its own copy of the engine it was built and tested with: the core plus its game type's engine.
    (destination / "runtime.js").write_text("\n".join(file.read_text(encoding="utf-8") for file in engine_files), encoding="utf-8")
    if bundled_font.exists():
        shutil.copyfile(bundled_font, destination / "vendor" / "DejaVuSans.ttf")
        shutil.copyfile(ROOT / "vendor" / "DEJAVU-LICENSE.txt", destination / "vendor" / "DEJAVU-LICENSE.txt")
    (destination / "audio").mkdir(exist_ok=True)
    for name, path in (music or {}).items():
        shutil.copyfile(path, destination / tracks[f"music_{name}"])
    for name, samples in _sounds().items():
        if name == "music" and music:
            continue
        with wave.open(str(destination / "audio" / f"{name}.wav"), "wb") as sound:
            sound.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            sound.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    # Browsers block game.json and audio requests from a double-clicked index.html, so the runtime reads this copy there.
    types = {".png": "image/png", ".wav": "audio/wav", ".mp3": "audio/mpeg"}
    files = {relative: f"data:{types[Path(relative).suffix]};base64,{base64.b64encode((destination / relative).read_bytes()).decode()}"
             for relative in [*asset_paths.values(), *public_game["audio"].values()]}
    (destination / "offline.js").write_text(f"window.RETRO_OFFLINE = {json.dumps({'game': public_game, 'files': files}, ensure_ascii=False)};\n", encoding="utf-8")
    validation = game.get("validation", {"status": "not_run", "failures": ["Runtime completion replays have not run."]})
    (destination / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    (destination / "replays.json").write_text(json.dumps(game.get("replays", {})), encoding="utf-8")
    manifest = {"format": 3, "generator": "0.4.0", "studio": BRAND, "runtime": "Phaser 3.90.0", "engine": {"type": genre, "files": list(ENGINES[genre])},
                "gameplay": game["gameplay_version"], "seed": game.get("seed"),
                "asset_seeds": game.get("asset_seeds", {}),
                "generation": {key: config[key] for key in ("diffusion_model", "text_encoder", "vae", "model_hashes", "llm_model", "steps", "seed") if key in config},
                "assets": {name: hashlib.sha256((destination / path).read_bytes()).hexdigest() for name, path in asset_paths.items()}}
    for key in ("diffusion_model", "text_encoder", "vae"):
        if key in manifest["generation"]:
            manifest["generation"][key] = Path(str(manifest["generation"][key]).replace("\\", "/")).name
    if music:
        manifest["generation"]["music_model"] = config["music_model"]
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (destination / "CREDITS.txt").write_text(f"Geekatplay Retro Game Maker · {BRAND} · geekatplay.com\n"
        "Phaser 3.90.0 — MIT; see vendor/PHASER-LICENSE.md.\n"
        "DejaVu Sans — Bitstream Vera/DejaVu; see vendor/DEJAVU-LICENSE.txt.\n"
        "Original synthesized audio cues: CC0. " + ("Music generated locally with ACE-Step 1.5; see manifest.json.\n" if music else "Synthesized melody: CC0.\n") +
        "Generated artwork: selected image model terms apply; see manifest.json.\n", encoding="utf-8")
    (destination / "SERVING.txt").write_text(
        f"Made with Geekatplay Retro Game Maker · {BRAND} · geekatplay.com\n"
        "To play on this computer, double-click index.html.\n"
        "To publish, upload this entire directory to any static web host. No build step is required.\n"
        "Local web server: python -m http.server 8000, then open http://127.0.0.1:8000\n", encoding="utf-8")
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative in export_files:
            info = zipfile.ZipInfo(relative)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, (destination / relative).read_bytes())
    return destination
