# Geekatplay Studio - Vladimir Chopine - geekatplay.com
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

from PIL import Image, ImageOps
import torch

import comfy.model_management
import comfy.utils
from comfy_extras.nodes_audio import load as load_audio
import folder_paths
from comfy_api.latest import io

from .art import (RUN_CLEANUP, RUN_MOTION, RUN_VERSION, base_width, build_items, build_tile, build_tileset, face_sprite, fit_sprite, isolate_subject, pack_character_states,
                  run_cycle_guide, run_motion, save_character_previews, seamless_background, squash_cycle, state_prompts, validate_state_sheet)
from .backend import (BRAND, ITEM_FRAMES, NAMES_PROMPT, PLANNERS, asset_inventory, build_campaign, export_game, name_project, plan_game, portrait_tasks, project_directory,
                      rename, repair_failed_sections, review_names, save_png, saved_project, validate_spec, write_json)
from .generation import ImageRenderer, MusicRenderer, model_files
from .music import music_tracks, save_mp3, seamless_loop
from .previews import art_kit, batch, character_sheet, frame, level_list, level_map, story_text


ROOT = Path(__file__).resolve().parent
# Animated characters get state sheets; a shooter's top-down crafts ("ship") are single sprites animated by the runtime.
ANIMATED = ("hero", "enemy", "guardian")
CHARACTERS = ANIMATED + ("ship",)
# Ground walkers get their run cycle from a drawn leg guide; hoppers and flyers keep the prompted cycle.
WALKERS = ("hero", "patrol_w", "guardian_w")
ATTEMPTS = 4


def project_identity(prompt, config, genre):
    values = [prompt, config["llm_model"], config["llm_url"], config.get("seed", 42)]
    if genre != "platformer":
        values.append(genre)
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


def project_settings(prompt, seed, level_count, genre, style, project_id):
    """Prompt, config, genre, level count and identifier of the game to build; a pasted project ID continues that saved game."""
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    identity = project_id.strip().lower()
    if not identity:
        prompt = styled(prompt, style)
        if seed >= 0:
            config["seed"] = seed
        return prompt, config, genre, level_count, project_identity(prompt, config, genre)
    spec, settings = saved_project(folder_paths.get_output_directory(), identity)
    genre = spec.get("genre", "platformer")
    if "seed" in settings:
        config["seed"] = settings["seed"]
    elif project_identity(spec["prompt"], config, genre) != identity:
        raise ValueError(f"Game project {identity} predates saved project settings, and its seed or LLM settings differ from config.json. "
                         "Queue it once with its original prompt and settings; from then on its ID continues it.")
    return spec["prompt"], config, genre, level_count or settings.get("level_count", 0), identity


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def process_asset(task, raw):
    role = task["role"]
    if role == "tile":
        return build_tile(raw, task["fill"])
    if role in ("item", "ship"):
        return fit_sprite(isolate_subject(raw), *task["fit"])
    if role == "background":
        return seamless_background(raw, task.get("vertical", False))
    if role == "face":
        return face_sprite(raw)
    return raw.convert("RGB")


def portrait_image(image):
    """First image of a portrait batch, at most 1024 px on its longest side so the reference latent stays small."""
    portrait = Image.fromarray((image[0].cpu().numpy().clip(0, 1) * 255).astype("uint8")).convert("RGB")
    portrait.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return portrait


def local_file(base, relative):
    file = base / relative
    if not file.resolve().is_relative_to(base.resolve()):
        raise ValueError("A project file escapes its project directory.")
    return file


def run_tool(script, arguments, log_path):
    """Run a local Node tool, cancelling it when the ComfyUI job is interrupted; returns the exit code."""
    node = shutil.which("node")
    if node is None:
        return None
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen([node, str(ROOT / "tools" / script), *map(str, arguments)],
                                   stdin=subprocess.PIPE, stdout=log, stderr=log,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while process.poll() is None:
                comfy.model_management.throw_exception_if_processing_interrupted()
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                try:
                    process.communicate(input=b"cancel\n", timeout=10)
                except subprocess.TimeoutExpired:
                    if hasattr(subprocess, "CREATE_NO_WINDOW"):
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=log, stderr=log,
                                       creationflags=subprocess.CREATE_NO_WINDOW, check=False)
                    else:
                        process.kill()
                    process.wait(timeout=10)
    return process.returncode


def validate_routes(destination, base):
    code = run_tool("validate_game.cjs", [destination], local_file(base, "validation.log"))
    if code is None:
        return {"passed": False, "failures": ["Install Node.js 22+ and Chrome/Chromium to run local completion replays."]}, {}
    report = destination / "validation.json"
    replay = destination / "replays.json"
    if code not in (0, 1) or not report.exists():
        return {"passed": False, "failures": ["Runtime validation could not finish; see validation.log."]}, {}
    result = json.loads(report.read_text(encoding="utf-8"))
    if "content_hash" not in result:
        return {"passed": False, "failures": ["Runtime validation could not finish; see validation.log."]}, {}
    return result, json.loads(replay.read_text(encoding="utf-8"))


Plan = io.Custom("RETRO_PLAN")
Campaign = io.Custom("RETRO_CAMPAIGN")
Assets = io.Custom("RETRO_ASSETS")
Music = io.Custom("RETRO_MUSIC")
GENRES = ("platformer", "dungeon", "shooter", "topdown")
# Setting and art direction added to the prompt; "from prompt" leaves the prompt as written.
STYLES = {"from prompt": "", "fantasy": "high fantasy with magic, dragons, castles and enchanted lands",
          "sci-fi": "science fiction with starships, alien worlds, robots and lasers",
          "realistic": "realistic real-world vehicles, machines, animals and places with natural colors and detailed shading",
          "cartoon": "bouncy cartoon with silly characters, big eyes and bold outlines",
          "steampunk": "steampunk with brass machines, airships, gears and steam",
          "spooky": "friendly spooky with haunted places, ghosts and glowing pumpkins, never gory",
          "underwater": "underwater with coral reefs, sea creatures, submarines and sunken ruins"}


def styled(prompt, style):
    return f"{prompt.strip()}\n\nSetting and art style: {STYLES[style]}." if STYLES.get(style) else prompt


CATEGORY = f"{BRAND}/Retro Game Maker"


def model_meta(cache, config):
    models = model_files(config)
    stamp = [[folder, file.name, file.stat().st_size, file.stat().st_mtime_ns] for folder, file in models.items()]
    path = local_file(cache, "model.json")
    meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if meta.get("stamp") != stamp:
        hashes = {}
        for folder, file_path in models.items():
            with file_path.open("rb") as file:
                checksum = hashlib.sha256()
                for block in iter(lambda: file.read(8 * 1024 * 1024), b""):
                    checksum.update(block)
                hashes[folder] = checksum.hexdigest()
        meta = {"stamp": stamp, "sha256": hashes}
        write_json(path, meta)
    return meta


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def generate_assets(plan, tasks, references):
    """Render, retry and post-process the given inventory tasks, reusing every cached render that still matches."""
    config, cache = plan["config"], Path(plan["base"]) / "source"
    revisions = read_json(local_file(cache, "revisions.json"))
    records_path = local_file(cache, "assets.json")
    records = read_json(records_path)
    model_stamp = model_meta(cache, config)["stamp"]
    rig_version = file_hash(ROOT / "art.py")
    renderer_version = file_hash(ROOT / "generation.py")
    steps = config.get("steps", 4)
    progress = comfy.utils.ProgressBar(len(tasks))
    renderer = []

    def render(caption, seed, size, reference=None):
        comfy.model_management.throw_exception_if_processing_interrupted()
        if not renderer:
            renderer.append(ImageRenderer(config))
        return renderer[0].render(caption, seed % 2**64, *size, reference=reference)

    def save_record(name, record):
        records[name] = record
        write_json(records_path, records)

    assets, animations = {}, {}
    try:
        for index, task in enumerate(tasks):
            name, role = task["id"], task["role"]
            record = records.get(name, {})
            raw_path = local_file(cache, f"raw_{name}.png")
            image_path = local_file(cache, f"{name}.png")
            reference_path = Path(references[task["reference"]]) if "reference" in task else None
            image_seed = config.get("seed", 42) + int(digest([name, revisions.get(name)])[:8], 16)
            render_key = digest([task, model_stamp, steps, image_seed, revisions.get(name), renderer_version,
                                 file_hash(reference_path) if reference_path else None])
            fresh = record.get("render_key") == render_key and raw_path.exists()
            for attempt in range(ATTEMPTS):
                if not fresh:
                    reference = None
                    if reference_path:
                        with Image.open(reference_path) as source:
                            reference = source.copy()
                    save_png(render(task["prompt"], image_seed + attempt, task["size"], reference), raw_path)
                    record = {"render_key": render_key, "seed": (image_seed + attempt) % 2**64, "role": role}
                    save_record(name, record)
                with Image.open(raw_path) as source:
                    raw = source.copy()
                if role == "item" and attempt == ATTEMPTS - 1:
                    # An item the frame still cuts on the last try (a hanging chain, a long spike row) keeps the cut edge instead of failing the run.
                    raw = raw.convert("RGB")
                    raw = ImageOps.expand(raw, 16, fill=raw.getpixel((0, 0)))
                    save_png(raw, raw_path)
                try:
                    # A character or item cut by the image border is rendered again (wide wingspans and spike rows often reach it).
                    subject = isolate_subject(raw) if role in CHARACTERS or role == "item" else None
                    # Every animation sheet copies the concept, so a concept standing on ground or a shadow is rendered again.
                    if role in ANIMATED and base_width(subject) > 0.6 and not fresh and attempt < ATTEMPTS - 1:
                        continue
                    break
                except ValueError as error:
                    if attempt == ATTEMPTS - 1:
                        raise ValueError(f"{name}: {error}") from error
                    fresh = False
            source_hash = file_hash(raw_path)
            prompts = state_prompts(role, task["motion"]) if role in ANIMATED else {}
            state_revision = digest({state: revisions.get(f"{name}/{state}") for state in prompts})
            if record.get("rig_version") != rig_version or record.get("source_hash") != source_hash or record.get("state_revision") != state_revision or not image_path.exists():
                if role in ANIMATED:
                    sheets = {}
                    keys = record.setdefault("state_keys", {})
                    for state, caption in prompts.items():
                        sheet_path = local_file(cache, f"raw_{name}_{state}.png")
                        revision = revisions.get(f"{name}/{state}")
                        state_seed = image_seed + int(digest([state, revision])[:8], 16)
                        reference, guide, best = raw, None, None
                        if state == "run" and name.startswith(WALKERS):
                            reference = guide = run_cycle_guide(isolate_subject(raw))
                            caption = RUN_CLEANUP
                        else:
                            caption = task["subject"] + " " + caption
                        state_key = digest([source_hash, caption, state_seed, model_stamp, renderer_version, steps, revision,
                                            RUN_VERSION if state == "run" else None])
                        for retry in range(ATTEMPTS):
                            cached = keys.get(state) == state_key and sheet_path.exists() and retry == 0
                            if cached:
                                with Image.open(sheet_path) as saved:
                                    sheet = saved.copy()
                            else:
                                sheet = render(caption, state_seed + retry, (1024, 512), reference)
                                save_png(sheet, sheet_path)
                                keys.pop(state, None)
                            try:
                                validate_state_sheet(sheet, role, state)
                            except ValueError:
                                if retry < ATTEMPTS - 1:
                                    continue
                                if best is None and guide is None:
                                    save_record(name, record)
                                    raise
                                sheet = None
                            # A run sheet whose frames barely differ plays as a frozen slide; retry it, then fall back.
                            if state == "run" and not cached and sheet is not None:
                                motion = run_motion(sheet, role, 0.35 if guide else 1.0)
                                if motion < RUN_MOTION:
                                    best = max(best or (motion, sheet), (motion, sheet), key=lambda item: item[0])
                                    if retry < ATTEMPTS - 1:
                                        continue
                                    sheet = None
                            if sheet is None:
                                sheet = guide or squash_cycle(best[1], role)
                                save_png(sheet, sheet_path)
                            keys[state] = state_key
                            if not cached:
                                record.setdefault("state_seeds", {})[state] = (state_seed + retry) % 2**64
                            save_record(name, record)
                            sheets[state] = sheet
                            break
                    image, metadata = pack_character_states(sheets, role)
                    record["animation"] = metadata
                    save_character_previews(image, metadata, local_file(cache, f"previews/{name}"))
                else:
                    try:
                        image = process_asset(task, raw)
                    except ValueError as error:
                        raise ValueError(f"{name}: {error} Use the Regenerate control for this asset.") from error
                save_png(image, image_path)
                record.update(rig_version=rig_version, source_hash=source_hash, state_revision=state_revision)
                save_record(name, record)
            with Image.open(image_path) as image:
                assets[name] = image.copy()
            if "animation" in record:
                animations[name] = record["animation"]
            progress.update_absolute(index + 1)
    finally:
        renderer.clear()
    return assets, animations


def asset_label(spec, name):
    if name.startswith("hero"):
        return f"Hero · {spec['hero']['name']}" + {"hero_2": " (upgraded)", "hero_3": " (fully powered)"}.get(name, "")
    kind, world = name.rsplit("_w", 1)
    world_spec = spec["worlds"][int(world)]
    character = world_spec["guardian"] if kind == "guardian" else world_spec["enemies"].get(kind, {"name": world_spec["name"]})
    return f"World {int(world) + 1} {kind} · {character['name']}"


class RetroPlan(io.ComfyNode):
    @classmethod
    def fingerprint_inputs(cls, prompt="", seed=-1, level_count=0, genre="platformer", style="from prompt", project_id=""):
        prompt, config, genre, level_count, identity = project_settings(prompt, seed, level_count, genre, style, project_id)
        revisions = project_directory(folder_paths.get_output_directory(), identity) / "source" / "revisions.json"
        files = list(ROOT.glob("*.py")) + list((ROOT / "web").rglob("*")) + list((ROOT / "tools").glob("*.cjs")) + list((ROOT / "vendor").glob("*"))
        files.extend(model_files(config).values())
        stamps = [(str(file), file.stat().st_size, file.stat().st_mtime_ns) for file in files if file.is_file()]
        return digest([config, level_count, genre, sorted(stamps), revisions.read_text(encoding="utf-8") if revisions.exists() else None])

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroPlan", display_name=f"1 · Story & Game Plan · {BRAND}", category=CATEGORY,
            description="The local LLM writes the story, worlds, characters, items and interface text for the game.",
            inputs=[io.String.Input("prompt", multiline=True, default="Create a scroller game about dragons."),
                    io.Int.Input("seed", optional=True, default=-1, min=-1, max=2**64-1, control_after_generate=False, advanced=True,
                                 tooltip="-1 uses config.json. A new seed creates a separate game project."),
                    io.Int.Input("level_count", optional=True, default=0, min=0, advanced=True,
                                 tooltip="0 uses the prompt/default 30. Other positive counts build that many levels."),
                    io.Combo.Input("genre", options=GENRES, default="platformer", optional=True,
                                   tooltip="platformer: run-and-jump worlds. dungeon: side-view dungeon rooms with weapons, chests, keys, ghosts and armor. "
                                           "shooter: vertical scrolling shooter; the craft grows with power-ups, launches bombs and fights a guardian per world. "
                                           "topdown: overhead dungeon rooms walked in eight directions, with the dungeon's weapons, chests, keys, ghosts and armor."),
                    io.Combo.Input("style", options=list(STYLES), default="from prompt", optional=True,
                                   tooltip="Setting and art style for the story, characters, art and music. from prompt: only your prompt decides."),
                    io.String.Input("project_id", optional=True, default="",
                                    tooltip="Continue a saved game: paste the PROJECT ID from the top of the story preview. "
                                            "The game keeps its own prompt, seed, genre and style (level_count above 0 still sets the level count), and only what is missing is generated.")],
            outputs=[Plan.Output(display_name="plan"), io.String.Output(display_name="story")],
        )

    @classmethod
    def execute(cls, prompt, seed=-1, level_count=0, genre="platformer", style="from prompt", project_id=""):
        if not project_id.strip():
            if genre not in GENRES:
                raise ValueError(f"Choose a genre: {', '.join(GENRES)}.")
            if style not in STYLES:
                raise ValueError(f"Choose a style: {', '.join(STYLES)}.")
            if not prompt.strip():
                raise ValueError("Describe the game you want to create.")
        prompt, config, genre, level_count, identity = project_settings(prompt, seed, level_count, genre, style, project_id)
        base = project_directory(folder_paths.get_output_directory(), identity)
        cache = local_file(base, "source")
        cache.mkdir(parents=True, exist_ok=True)
        revisions = read_json(local_file(cache, "revisions.json"))
        plan_path = local_file(cache, "plan.json")
        plan_meta = local_file(cache, "plan-meta.json")
        plan_key = digest([prompt, config["llm_model"], *PLANNERS[genre], revisions.get("plan")])
        meta = read_json(plan_meta)
        if plan_path.exists() and meta.get("key") == plan_key:
            spec = validate_spec(json.loads(plan_path.read_text(encoding="utf-8")), prompt, genre)
        else:
            spec = plan_game(prompt, config, genre)
            meta = {"key": plan_key}
        # A brief that names an existing game sets the genre and look; the review swaps any borrowed name for an original one.
        names_key = digest([NAMES_PROMPT, config["llm_model"]])
        if meta.get("names") != names_key:
            renames = review_names(spec, config)
            spec = rename(spec, renames)
            meta = {"key": plan_key, "names": names_key, "renamed": renames}
            write_json(plan_path, spec)
            write_json(plan_meta, meta)
        if level_count > 0:
            spec["level_count"] = level_count
        base = name_project(base, identity, spec["title"], {"seed": config.get("seed", 42), "level_count": level_count})
        cache = local_file(base, "source")
        inventory = asset_inventory({**spec, "worlds": spec["worlds"][:spec["level_count"]]})
        write_json(local_file(cache, "inventory.json"), inventory)
        plan = {"prompt": prompt, "config": config, "identity": identity, "base": str(base), "spec": spec, "inventory": inventory,
                "resumed": bool(project_id.strip())}
        story = f"PROJECT ID: {identity}\nPaste it into project_id on this node to continue this game later.\n\n{story_text(spec)}"
        return io.NodeOutput(plan, story)


class RetroLevels(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroLevels", display_name=f"2 · Level Design · {BRAND}", category=CATEGORY,
            description="Builds every level from the plan: terrain, gaps, blocks, enemies, coins, checkpoints, guardians and exits.",
            inputs=[Plan.Input("plan")],
            outputs=[Campaign.Output(display_name="campaign"), io.Image.Output(display_name="level_maps"), io.String.Output(display_name="level_list")],
        )

    @classmethod
    def execute(cls, plan):
        game = build_campaign(plan["spec"], plan["config"].get("seed", 42))
        game["project_id"] = plan["identity"]
        maps = [level_map(game, world, level) for world in range(len(game["worlds"])) for level in range(len(game["worlds"][world]["levels"]))]
        return io.NodeOutput(game, batch(maps), level_list(game))


class RetroCharacters(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroCharacters", display_name=f"3 · Characters & Animation · {BRAND}", category=CATEGORY,
            description="Renders the hero, enemies and guardians, then their animation states from each character's own render. "
                        "Portraits turn people into the hero or guardians, plus funny pixel-art faces that tell the story.",
            inputs=[Plan.Input("plan"),
                    io.Image.Input("hero_portrait", optional=True,
                                   tooltip="A photo or drawing of a person. The hero becomes a pixel-art version of them, and their funny face tells the story."),
                    io.Autogrow.Input("guardian_portraits", optional=True,
                                      template=io.Autogrow.TemplatePrefix(io.Image.Input("guardian", optional=True), prefix="guardian", min=0, max=100),
                                      tooltip="Portraits for the guardians in world order: guardian0 is world 1's guardian. Each also gets a storyteller face.")],
            outputs=[Assets.Output(display_name="characters"), io.Image.Output(display_name="character_sheets")],
        )

    @classmethod
    def execute(cls, plan, hero_portrait=None, guardian_portraits=None):
        cache = Path(plan["base"]) / "source"
        portraits = {"hero": hero_portrait, **{f"guardian_w{name.removeprefix('guardian')}": image for name, image in (guardian_portraits or {}).items()}}
        tasks, references = [], {"hero": str(local_file(cache, "raw_hero.png"))}
        for task in plan["inventory"]:
            if task["role"] not in CHARACTERS:
                continue
            reference = f"portrait_{task['id']}"
            path = local_file(cache, f"{reference}.png")
            if portraits.get(task["id"]) is not None:
                save_png(portrait_image(portraits[task["id"]]), path)
            elif not (plan["resumed"] and path.exists()):
                # A resumed game keeps the photos it was started with; a normal run without a photo draws the planned character.
                tasks.append(task)
                continue
            references[reference] = str(path)
            tasks.extend(portrait_tasks(task, reference, plan["spec"]["palette"]))
        assets, animations = generate_assets(plan, tasks, references)
        sheets = []
        for task in tasks:
            if task["role"] == "face":
                sheets.append(frame(assets[task["id"]], f"{asset_label(plan['spec'], task['id'].removeprefix('face_'))} — storyteller face"))
                continue
            if task["role"] == "ship":
                sprite = assets[task["id"]]
                with Image.open(local_file(cache, f"raw_{task['id']}.png")) as concept:
                    sheets.append(character_sheet(f"{asset_label(plan['spec'], task['id'])} — concept and game sprite", concept,
                                                  sprite.resize((sprite.width * 4, sprite.height * 4), Image.Resampling.NEAREST)))
                continue
            with Image.open(local_file(cache, f"raw_{task['id']}.png")) as concept, Image.open(local_file(cache, f"previews/{task['id']}/contact.png")) as contact:
                sheets.append(character_sheet(f"{asset_label(plan['spec'], task['id'])} — concept and animation states", concept, contact))
        package = {"assets": assets, "animations": animations, "references": {"hero": references["hero"]}}
        return io.NodeOutput(package, batch(sheets))


class RetroArt(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroArt", display_name=f"4 · World Art & Story Scenes · {BRAND}", category=CATEGORY,
            description="Renders the title splash, story scenes, world backgrounds, tiles and items; scenes show the hero from step 3.",
            inputs=[Plan.Input("plan"), Assets.Input("characters")],
            outputs=[Assets.Output(display_name="art"), io.Image.Output(display_name="scenes"), io.Image.Output(display_name="art_kits")],
        )

    @classmethod
    def execute(cls, plan, characters):
        tasks = [task for task in plan["inventory"] if task["role"] not in CHARACTERS]
        cache = Path(plan["base"]) / "source"
        assets, _ = generate_assets(plan, tasks, {**characters["references"], "chest": str(local_file(cache, "raw_chest.png"))})
        spec = plan["spec"]
        titles = {"splash": f"Title splash · {spec['title']}", "story_intro": "Intro story scene", "story_ending": "Ending story scene"}
        scenes = []
        for task in tasks:
            if task["role"] in ("scene", "background"):
                name = task["id"]
                if name not in titles:
                    kind, world = name.rsplit("_w", 1)
                    titles[name] = f"World {int(world) + 1} {'story scene' if kind == 'story' else 'background'} · {spec['worlds'][int(world)]['name']}"
                with Image.open(local_file(cache, f"raw_{name}.png")) as raw:
                    scenes.append(frame(raw, titles[name]))
        worlds = len({task["id"].rsplit("_w", 1)[1] for task in tasks if task["role"] == "background"})
        # Shooter worlds have no terrain tiles.
        for index in range(worlds) if spec["genre"] != "shooter" else ():
            ground, platform, brick, hazard = (assets.pop(f"{kind}_w{index}") for kind in ("ground", "platform", "brick", "hazard"))
            # Dungeons have no reward blocks; their wall masonry fills the brick and reward frames.
            assets[f"tiles_w{index}"] = build_tileset(ground, platform, brick, assets.pop(f"reward_w{index}", brick), hazard)
        assets["items"] = build_items(assets.pop("collectible"), *(assets.pop(name) for name in ITEM_FRAMES[spec["genre"]]))
        tile_names = {"dungeon": ("floor", "fill", "ledge", "wall", "", "", "hazard"), "topdown": ("wall face", "", "floor", "wall top", "", "", "hazard"),
                      "shooter": ()}.get(
            spec["genre"], ("ground", "fill", "platform", "brick", "reward", "used", "hazard"))
        kits = [art_kit(f"World {index + 1} art kit · {spec['worlds'][index]['name']}", index, assets, ITEM_FRAMES[spec["genre"]], tile_names)
                for index in range(worlds)]
        return io.NodeOutput({"assets": assets}, batch(scenes), batch(kits))


class RetroMusic(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroMusic", display_name=f"5 · Music · {BRAND}", category=CATEGORY,
            description="Composes looping instrumentals with ACE-Step 1.5: a title theme, one theme per world, a guardian fight and an ending.",
            inputs=[Plan.Input("plan")],
            outputs=[Music.Output(display_name="music"), io.Audio.Output(display_name="soundtrack"), io.String.Output(display_name="track_list")],
        )

    @classmethod
    def execute(cls, plan):
        config, cache = plan["config"], Path(plan["base"]) / "source"
        files = [folder_paths.get_full_path_or_raise("diffusion_models", config["music_model"]), folder_paths.get_full_path_or_raise("vae", config["music_vae"]),
                 *(folder_paths.get_full_path_or_raise("text_encoders", name) for name in config["music_text_encoders"])]
        stamp = [[Path(file).name, Path(file).stat().st_size, Path(file).stat().st_mtime_ns] for file in files]
        settings = [stamp, file_hash(ROOT / "music.py"), config.get("music_steps"), config.get("music_cfg")]
        records_path = local_file(cache, "music.json")
        records = read_json(records_path)
        # A top-down dungeon plays the dungeon's music; music.py stays unchanged because its hash keys every saved track.
        tracks = music_tracks(plan["spec"], {"topdown": "dungeon"}.get(plan["spec"]["genre"], plan["spec"]["genre"]))
        progress = comfy.utils.ProgressBar(len(tracks))
        renderer, paths, previews, lines = None, {}, [], []
        for index, track in enumerate(tracks):
            path = local_file(cache, f"music_{track['id']}.mp3")
            seed = (config.get("seed", 42) + int(digest(["music", track["id"]])[:8], 16)) % 2**64
            key = digest([track, seed, settings])
            if records.get(track["id"]) != key or not path.exists():
                comfy.model_management.throw_exception_if_processing_interrupted()
                renderer = renderer or MusicRenderer(config)
                waveform, rate = renderer.render(track, seed)
                save_mp3(seamless_loop(waveform, rate), rate, path)
                records[track["id"]] = key
                write_json(records_path, records)
            paths[track["id"]] = str(path)
            waveform, rate = load_audio(str(path))
            # The preview plays the opening 20 seconds of every track with a short fade between them.
            clip = waveform[:, :rate * 20].clone()
            clip[:, -rate:] *= torch.linspace(1, 0, rate)
            previews += [clip, clip.new_zeros(clip.shape[0], rate // 2)]
            lines.append(f"{track['id']}: {track['bpm']} bpm, {track['keyscale']} — {track['tags']}")
            progress.update_absolute(index + 1)
        soundtrack = {"waveform": torch.cat(previews, dim=1)[None], "sample_rate": rate}
        return io.NodeOutput({"tracks": paths}, soundtrack, "\n".join(lines))


class RetroExport(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="GeekatplayRetroExport", display_name=f"6 · Build, Test & Export Game · {BRAND}", category=CATEGORY,
            description="Assembles the game, plays every level with a bot (repairing failed sections), tours the interface and exports it.",
            inputs=[Plan.Input("plan"), Campaign.Input("campaign"), Assets.Input("characters"), Assets.Input("art"),
                    Music.Input("music", optional=True, tooltip="Tracks from step 5. Without them the game plays one synthesized melody.")],
            outputs=[io.String.Output(display_name="game_directory"), io.String.Output(display_name="report"),
                     io.Image.Output(display_name="levels"), io.Image.Output(display_name="interface")],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, plan, campaign, characters, art, music=None):
        tracks = music["tracks"] if music else None
        started = time.monotonic()
        base = Path(plan["base"])
        cache = local_file(base, "source")
        config = {**plan["config"], "model_hashes": model_meta(cache, plan["config"])["sha256"]}
        game = copy.deepcopy(campaign)
        assets = {**characters["assets"], **art["assets"]}
        records = read_json(local_file(cache, "assets.json"))
        game["animation"] = characters["animations"]
        game["asset_seeds"] = {name: {"seed": record["seed"], "states": record.get("state_seeds", {})} for name, record in records.items()}
        game["status"] = "draft"
        game["validation"] = {"passed": False, "route_replays": "not_run"}
        destination = export_game(game, assets, local_file(base, "game"), config, tracks)
        tour = "not run"
        shots = local_file(base, "interface")
        shutil.rmtree(shots, ignore_errors=True)
        if config.get("validate", True):
            validation, replays = validate_routes(destination, base)
            repairs = []
            for attempt in range(5):
                if validation.get("passed"):
                    break
                changes = repair_failed_sections(game, validation)
                if not changes:
                    break
                repairs.extend({**change, "attempt": attempt + 1} for change in changes)
                destination = export_game(game, assets, destination, config, tracks)
                validation, replays = validate_routes(destination, base)
            validation["repairs"] = repairs
            game["validation"] = validation
            game["replays"] = replays
            if validation.get("passed"):
                game["status"] = "ready"
            destination = export_game(game, assets, destination, config, tracks)
            code = run_tool("test_runtime.cjs", [destination, shots], local_file(base, "interface.log"))
            # Without Node.js nothing ran and no log was written.
            tour = "passed" if code == 0 else "failed; see interface.log" if code is not None else "not run"
        results = game["validation"].get("results", [])
        routes = f"{sum(result['passed'] for result in results)}/{len(results)} route replays passed" if results else "route replays not run"
        spec = plan["spec"]
        cast = "3 craft upgrade stages" if spec.get("genre") == "shooter" else f"{len(game['animation'])} animated characters"
        report = (f"{'Ready' if game['status'] == 'ready' else 'Draft'}: {spec['title']} — {spec['level_count']} levels in {len(game['worlds'])} worlds, "
                  f"{cast}, {len(tracks) if tracks else 'no generated'} music tracks; {routes}{'' if game['status'] == 'ready' else '; inspect validation.json'}; "
                  f"interface tour {tour}. Review the character previews before publishing.")
        write_json(local_file(base, "generation.json"), {"prompt": plan["prompt"], "config": config, "report": report,
                   "seconds": time.monotonic() - started, "project_id": plan["identity"], "assets": list(records)})
        levels = [level_map(game, world, level, assets) for world in range(len(game["worlds"])) for level in range(len(game["worlds"][world]["levels"]))]
        screens = []
        for path in sorted(shots.glob("*.png")):
            with Image.open(path) as screen:
                screens.append(frame(screen, f"Interface · {path.stem.split('-', 1)[1].replace('-', ' ')}"))
        if not screens:
            screens.append(frame(None, f"Interface tour {tour}"))
        return io.NodeOutput(str(destination), report, batch(levels), batch(screens),
                             ui={"retro": [{"project": plan["identity"], "title": spec["title"], "report": report}]})
