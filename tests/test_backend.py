# Geekatplay Studio - Vladimir Chopine - geekatplay.com
import copy
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend
import music
import previews


def character(name):
    return {"name": name, "description": f"{name} description"}


def game_spec(worlds=5):
    return {
        "title": "Dragon Trail", "premise": "Recover the eggs", "aesthetic": "Bright pixel art.",
        "palette": ["#112233", "#AABBCC", "#fff", "#445566", "not a color"],
        "hero": character("Ember"),
        "items": {key: character(key) for key in ("collectible", "power", "projectile", "protection")},
        "story": {"intro": ["One", "Two"], "ending": ["Done"]},
        "worlds": [{"name": f"World {index}", "background": "#112233", "description": "Glowing caves", "story": "A cave.",
                    "terrain": "rock", "hazard": "spikes", "enemies": {key: character(key) for key in ("patrol", "hopper", "flyer")},
                    "guardian": {"name": "Basalt", "description": "An armored dragon", "taunt": "Turn back!"},
                    "levels": [{"name": f"Level {index}-{n}", "intro": "Go", "pattern": pattern, "enemy_kind": "patrol"}
                               for n, pattern in enumerate(("mixed", "hills", "bridges", "towers", "treasure", "pits"))]}
                   for index in range(worlds)],
        "copy": {key: key for key in ("start", "pause", "retry", "next", "title", "select", "victory", "game_over")},
        "asset_prompts": {key: key for key in ("splash", "story_intro", "ending")},
    }


def campaign(prompt="Create a dragon game", seed=42, worlds=5):
    return backend.build_campaign(backend.validate_spec(game_spec(worlds), prompt), seed)


class PlanTests(unittest.TestCase):
    def test_requested_campaign_counts(self):
        self.assertEqual(backend.requested_counts("Create a dragon game"), {"levels": 30, "worlds": 5})
        self.assertEqual(backend.requested_counts("125 different levels across seven worlds"), {"levels": 125, "worlds": 7})
        self.assertEqual(backend.requested_counts("a crawler with 12 levels in 3 dungeons"), {"levels": 12, "worlds": 3})
        self.assertEqual(backend.requested_counts("one hundred and five levels in twenty-two worlds"), {"levels": 105, "worlds": 22})
        self.assertEqual(backend.requested_counts("a game with funny enemies and levels, castles and dungeons"), {"levels": 30, "worlds": 5})
        self.assertEqual(backend.validate_spec(game_spec(), "Create 145 levels")["level_count"], 145)

    def test_colors_are_normalized_and_missing_content_is_named(self):
        spec = backend.validate_spec(game_spec(), "dragons")
        self.assertEqual(spec["palette"], ["#112233", "#aabbcc", "#ffffff", "#445566", "#e86a5a"])
        leaked = game_spec()
        leaked["worlds"][0]["guardian"]["taunt"] = "“Prove your worth!”},   "
        self.assertEqual(backend.validate_spec(leaked, "dragons")["worlds"][0]["guardian"]["taunt"], "Prove your worth!")
        for path, change in (("taunt", lambda s: s["worlds"][0]["guardian"].pop("taunt")),
                             ("enemies", lambda s: s["worlds"][1].pop("enemies")),
                             ("pattern", lambda s: s["worlds"][0]["levels"][0].update(pattern="maze"))):
            spec = game_spec()
            change(spec)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, path if path != "pattern" else "levels"):
                backend.validate_spec(spec, "dragons")

    def test_inventory_covers_every_role_and_conditions_scenes_on_the_hero(self):
        inventory = backend.asset_inventory(backend.validate_spec(game_spec(2), "dragons"))
        names = [task["id"] for task in inventory]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(names[0], "hero")
        for name in ("splash", "story_intro", "story_ending", "collectible", "power", "protection", "projectile", "flag", "exit",
                     "background_w1", "story_w1", "ground_w1", "platform_w1", "brick_w1", "reward_w1", "hazard_w1",
                     "patrol_w1", "hopper_w1", "flyer_w1", "guardian_w1"):
            self.assertIn(name, names)
        for task in inventory:
            if task["role"] == "scene" and task["id"] != "background_w0":
                self.assertEqual(task["reference"], "hero")
            if task["role"] in ("hero", "enemy", "guardian"):
                self.assertIn("motion", task)

    def test_portrait_redraws_the_character_and_adds_an_exportable_face(self):
        hero = backend.asset_inventory(backend.validate_spec(game_spec(2), "dragons"))[0]
        character, face = backend.portrait_tasks(hero, "portrait_hero", ["#112233", "#445566"])
        self.assertEqual((character["id"], character["role"], character["motion"], character["reference"]), ("hero", "hero", hero["motion"], "portrait_hero"))
        self.assertIn("reference photo", character["prompt"])
        for text in (character["prompt"], character["subject"], face["prompt"]):
            self.assertNotIn(hero["subject"], text)
            self.assertIn("brave hero of the game. Colors: #112233, #445566.", text)
        self.assertEqual((face["id"], face["role"], face["reference"]), ("face_hero", "face", "portrait_hero"))
        for name in ("face_hero", "face_guardian_w3"):
            self.assertRegex(name, f"^{backend.ASSET_NAME}$")

    def test_unsafe_llm_endpoints_never_open_a_connection(self):
        with patch.object(backend, "build_opener") as opener:
            for url in ("https://127.0.0.1", "http://example.com", "http://127.0.0.1.example.com", "http://user@127.0.0.1"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    backend.plan_game("Dragons", {"llm_model": "test", "llm_url": url})
            opener.assert_not_called()

    def test_redirects_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "redirect"):
            backend.LocalOnlyRedirects().redirect_request(None, None, 302, "", {}, "https://example.com")

    def test_borrowed_names_are_replaced_everywhere_except_the_brief(self):
        spec = backend.validate_spec(game_spec(1), "A plumber game like the classics")
        spec["worlds"][0]["guardian"]["name"] = "Glaceon"
        spec["worlds"][0]["guardian"]["taunt"] = "Glaceon freezes you!"
        spec["story"]["ending"] = ["Glaceon's ice melts.", "The Glaceonite cheers."]
        spec["prompt"] = "Make it like Glaceon"
        names = backend.plan_names(spec)
        self.assertIn(spec["title"], names)
        self.assertIn("Glaceon", names)
        reply = {"renames": [{"name": "Glaceon", "source": "a creature collecting game", "replacement": "Frostcoil"},
                             {"name": "Not a plan name", "source": "a film", "replacement": "Other"},
                             {"name": spec["hero"]["name"], "source": "a film", "replacement": spec["title"]},
                             {"name": spec["worlds"][0]["name"], "source": " ", "replacement": "Guessed"}]}
        with patch.object(backend, "ask_planner", return_value=json.dumps(reply)) as ask:
            renames = backend.review_names(spec, {"llm_model": "test"})
        self.assertIn("Glaceon", ask.call_args.args[2])
        self.assertEqual(renames, {"Glaceon": "Frostcoil"})
        renamed = backend.rename(spec, renames)
        self.assertEqual(renamed["worlds"][0]["guardian"]["name"], "Frostcoil")
        self.assertEqual(renamed["worlds"][0]["guardian"]["taunt"], "Frostcoil freezes you!")
        self.assertEqual(renamed["story"]["ending"], ["Frostcoil's ice melts.", "The Glaceonite cheers."])
        self.assertEqual(renamed["prompt"], "Make it like Glaceon")
        level = spec["worlds"][0]["levels"][0]
        level["name"] = level["pattern"]
        renamed = backend.rename(spec, {level["pattern"]: "Spires"})
        self.assertEqual(renamed["worlds"][0]["levels"][0]["name"], "Spires")
        self.assertEqual(renamed["worlds"][0]["levels"][0]["pattern"], level["pattern"])

    def test_an_unreadable_name_review_fails_clearly(self):
        with patch.object(backend, "ask_planner", return_value="not json"), self.assertRaisesRegex(ValueError, "review the game's names"):
            backend.review_names(backend.validate_spec(game_spec(1), "Dragons"), {"llm_model": "test"})


class PlannerServerTests(unittest.TestCase):
    def test_a_missing_llm_server_fails_clearly(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config = {"llm_url": f"http://127.0.0.1:{port}/v1/chat/completions", "llm_model": "gemma3:12b"}
        with patch.object(backend, "start_ollama", return_value=False) as start, self.assertRaisesRegex(RuntimeError, "No local LLM is running"):
            backend.ask_planner(config, "system", "brief", "test", {}, 0.5, 1)
        start.assert_called_once_with("127.0.0.1", port)

    def test_ollama_starts_only_for_its_own_port(self):
        with patch.object(backend.subprocess, "Popen") as popen:
            self.assertFalse(backend.start_ollama("127.0.0.1", 1234))
        popen.assert_not_called()


class CampaignTests(unittest.TestCase):
    def test_default_campaign_has_thirty_levels_and_a_guardian_closing_each_world(self):
        game = campaign()
        self.assertEqual([len(world["levels"]) for world in game["worlds"]], [6] * 5)
        for world in game["worlds"]:
            for index, level in enumerate(world["levels"]):
                guardians = [enemy for enemy in level["enemies"] if enemy["kind"] == "guardian"]
                self.assertEqual(len(guardians), int(index == 5))
                self.assertEqual(level["guardian"], index == 5)
                if guardians:
                    self.assertTrue(any(item["kind"] == "projectile" and level["checkpoint"]["x"] < item["x"] < guardians[0]["x"]
                                        for item in level["powerups"]))

    def test_levels_are_playable_by_construction(self):
        """Every gap and step fits the fixed jump: 108 pixels high, about 5 tiles wide at walking speed."""
        for level in (level for world in campaign()["worlds"] for level in world["levels"]):
            with self.subTest(level=level["name"]):
                columns = level["width"] // 32
                heights = {}
                for x, y, kind in level["tiles"]:
                    if kind == "ground":
                        heights[x // 32] = max(heights.get(x // 32, 0), (576 - y) // 32)
                pits = [column for column in range(columns) if column not in heights]
                runs, run = [], 0
                for column in range(columns):
                    run = run + 1 if column in pits else 0
                    runs.append(run)
                self.assertLessEqual(max(runs), 5)
                for column in range(1, columns):
                    if column in heights and column - 1 in heights:
                        self.assertLessEqual(heights[column] - heights[column - 1], 3)
                for name in ("spawn", "checkpoint", "exit"):
                    column = int(level[name]["x"]) // 32
                    self.assertEqual(heights.get(column), 0, name)
                for x, y, kind in level["tiles"]:
                    if kind == "hazard":
                        self.assertEqual(y, 544)
                        self.assertEqual(heights.get(x // 32), 0)
                    if kind in ("brick", "reward", "power"):
                        self.assertIn(y, (416, 224) if kind == "reward" else (416,))

    def test_large_campaign_is_deterministic_and_varied(self):
        spec = backend.validate_spec(game_spec(), "Create 125 levels")
        original = copy.deepcopy(spec)
        first = backend.build_campaign(spec, 42)
        self.assertEqual(spec, original)
        self.assertEqual(first, backend.build_campaign(spec, 42))
        self.assertNotEqual(first, backend.build_campaign(spec, 43))
        levels = [level for world in first["worlds"] for level in world["levels"]]
        self.assertEqual(len(levels), 125)
        self.assertEqual(len({json.dumps(level["tiles"]) for level in levels}), 125)
        self.assertEqual(len({level["name"] for level in levels}), 125)

    def test_later_worlds_are_harder(self):
        levels = [level for world in campaign()["worlds"] for level in world["levels"]]
        early, late = levels[:6], levels[-6:]
        self.assertGreater(sum(level["width"] for level in late), sum(level["width"] for level in early))
        self.assertGreater(sum(len(level["enemies"]) for level in late), sum(len(level["enemies"]) for level in early))

    def test_failed_route_repairs_only_its_section_and_preserves_guardians(self):
        game = campaign()
        original = copy.deepcopy(game)
        level = game["worlds"][0]["levels"][5]
        x = level["width"] // 2
        before = copy.deepcopy(level)
        repairs = backend.repair_failed_sections(game, {"results": [
            {"level": 0, "passed": True}, {"level": 5, "passed": False, "final": {"x": x}}]})
        self.assertEqual(len(repairs), 1)
        start, end = repairs[0]["start"], repairs[0]["end"]
        self.assertLessEqual(end - start, 416)
        self.assertEqual(game["worlds"][0]["levels"][0], original["worlds"][0]["levels"][0])
        self.assertEqual(sorted(tile for tile in level["tiles"] if not start <= tile[0] < end),
                         sorted(tile for tile in before["tiles"] if not start <= tile[0] < end))
        inside = [tile for tile in level["tiles"] if start <= tile[0] < end]
        self.assertEqual(sorted(inside), sorted([column, y, "ground"] for column in range(start, end, 32) for y in (576, 608)))
        self.assertEqual([enemy for enemy in level["enemies"] if enemy["kind"] == "guardian"],
                         [enemy for enemy in before["enemies"] if enemy["kind"] == "guardian"])


class ExportTests(unittest.TestCase):
    @staticmethod
    def images():
        image = Image.new("RGBA", (64, 64))
        return {key: image for key in ("hero", "items", "flag", "exit", "splash", "story_intro", "story_ending",
                                       "background_w0", "story_w0", "tiles_w0", "patrol_w0", "hopper_w0", "flyer_w0", "guardian_w0")}

    def test_export_rejects_asset_identifiers_that_escape_the_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "game"
            for key in ("../outside", "hero/../../outside", "C:/outside", "background_w0/other"):
                with self.subTest(asset=key), self.assertRaisesRegex(ValueError, "asset identifier"):
                    backend.export_game(campaign(worlds=1), {**self.images(), key: self.images()["hero"]}, target, {})
            self.assertFalse((Path(directory) / "outside.png").exists())

    def test_export_is_portable_and_can_rebuild_without_removing_user_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = root / "source"
            (runtime / "web" / "engine").mkdir(parents=True)
            (runtime / "vendor").mkdir()
            for file in ("web/index.html", "vendor/phaser.min.js", "vendor/PHASER-LICENSE.md", *(f"web/engine/{name}.js" for name in ("core", "platformer", "dungeon", "shooter"))):
                (runtime / file).write_text(file, encoding="utf-8")
            target = root / "game"
            target.mkdir()
            (target / "keep.txt").write_text("User file", encoding="utf-8")
            packages = []
            with patch.object(backend, "ROOT", runtime):
                for _ in range(2):
                    self.assertEqual(backend.export_game(campaign(worlds=1), self.images(), target, {}), target)
                    packages.append(Path(str(target) + ".zip").read_bytes())
            self.assertEqual(packages[0], packages[1])
            self.assertTrue((target / "keep.txt").is_file())
            with zipfile.ZipFile(str(target) + ".zip") as archive:
                names = archive.namelist()
                for name in ("vendor/PHASER-LICENSE.md", "assets/hero.png", "assets/tiles_w0.png", "audio/music.wav", "audio/stomp.wav"):
                    self.assertIn(name, names)
                self.assertNotIn("keep.txt", names)
                self.assertNotIn("prompt", json.loads(archive.read("game.json")))
                offline = archive.read("offline.js").decode()
            bundle = json.loads(offline.strip().removeprefix("window.RETRO_OFFLINE = ").removesuffix(";"))
            self.assertEqual(bundle["game"], json.loads((target / "game.json").read_text(encoding="utf-8")))
            self.assertTrue(bundle["files"]["assets/hero.png"].startswith("data:image/png;base64,"))
            self.assertTrue(bundle["files"]["audio/coin.wav"].startswith("data:audio/wav;base64,"))
            # The game stores the engine of its own type: the core and the platformer engine, nothing else.
            self.assertEqual((target / "runtime.js").read_text(encoding="utf-8"), "web/engine/core.js\nweb/engine/platformer.js")
            self.assertEqual(json.loads((target / "manifest.json").read_text(encoding="utf-8"))["engine"], {"type": "platformer", "files": ["core", "platformer"]})


class EngineTests(unittest.TestCase):
    def test_every_game_type_has_an_engine_after_the_shared_core(self):
        self.assertEqual(set(backend.ENGINES), set(backend.PLANNERS))
        for genre, files in backend.ENGINES.items():
            with self.subTest(genre=genre):
                self.assertEqual(files[0], "core")
                for name in files:
                    self.assertTrue((backend.ROOT / "web" / "engine" / f"{name}.js").is_file())
                self.assertIn(f"Retro.engines.{genre} =", (backend.ROOT / "web" / "engine" / f"{files[-1]}.js").read_text(encoding="utf-8"))


class ProjectFolderTests(unittest.TestCase):
    def test_project_folder_takes_the_game_title_and_is_found_by_its_identifier(self):
        with tempfile.TemporaryDirectory() as directory:
            identity, other = "0123456789abcdef", "fedcba9876543210"
            base = backend.project_directory(directory, identity)
            (base / "source").mkdir(parents=True)
            base = backend.name_project(base, identity, 'Dragon\'s "Ascent": Part 2/3.', {"seed": 7, "level_count": 12})
            self.assertEqual(base.name, "Dragon's Ascent Part 23")
            self.assertTrue((base / "source").is_dir())
            with self.assertRaises(ValueError):
                backend.saved_project(directory, identity)
            backend.write_json(base / "source" / "plan.json", {"title": "Dragon's Ascent", "prompt": "dragons", "genre": "shooter"})
            spec, settings = backend.saved_project(directory, identity)
            self.assertEqual((spec["prompt"], spec["genre"]), ("dragons", "shooter"))
            self.assertEqual((settings["id"], settings["seed"], settings["level_count"]), (identity, 7, 12))
            self.assertEqual(backend.project_directory(directory, identity), base)
            (Path(directory) / "retro_games" / "broken").mkdir()
            (Path(directory) / "retro_games" / "broken" / "project.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(backend.project_directory(directory, identity), base)
            self.assertEqual(backend.name_project(base, identity, "Renamed", {}), base)
            second = backend.project_directory(directory, other)
            second.mkdir()
            self.assertEqual(backend.name_project(second, other, "Dragon's Ascent Part 23", {}).name, "Dragon's Ascent Part 23 2")
            reserved = backend.project_directory(directory, "aaaaaaaaaaaaaaaa")
            reserved.mkdir()
            self.assertEqual(backend.name_project(reserved, "aaaaaaaaaaaaaaaa", "con", {}).name, "con game")
            with self.assertRaises(ValueError):
                backend.project_directory(directory, "../escape")


def dungeon_spec(worlds=5):
    spec = game_spec(worlds)
    spec["items"] = {key: character(key) for key in ("collectible", "treasure", "chest", "key", "potion")}
    spec["weapons"] = {key: character(key) for key in reversed(backend.WEAPONS)}
    spec["armor"] = {key: character(key) for key in backend.ARMOR}
    for world in spec["worlds"]:
        world["enemies"]["ghost"] = character("ghost")
        world["levels"] = [{"name": f"{world['name']} {n}", "intro": "Go", "pattern": pattern, "enemy_kind": kind}
                           for n, (pattern, kind) in enumerate(zip(("mixed", "halls", "crypt", "traps", "vaults", "towers"),
                                                                   ("patrol", "hopper", "ghost", "flyer", "patrol", "ghost")))]
    return spec


def dungeon(prompt="Create a haunted castle crawler", seed=42, worlds=5):
    return backend.build_campaign(backend.validate_spec(dungeon_spec(worlds), prompt, "dungeon"), seed)


class DungeonTests(unittest.TestCase):
    def test_plan_requires_weapons_armor_and_ghosts(self):
        spec = backend.validate_spec(dungeon_spec(), "castle", "dungeon")
        self.assertEqual(spec["genre"], "dungeon")
        for path, change in (("weapons", lambda s: s.pop("weapons")), ("ghost", lambda s: s["worlds"][0]["enemies"].pop("ghost")),
                             ("levels", lambda s: s["worlds"][0]["levels"][0].update(pattern="pits"))):
            broken = dungeon_spec()
            change(broken)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, path):
                backend.validate_spec(broken, "castle", "dungeon")
        with self.assertRaisesRegex(ValueError, "items"):
            backend.validate_spec(dungeon_spec(), "castle")

    def test_inventory_has_weapons_armor_chests_and_ghosts_in_item_sheet_order(self):
        inventory = backend.asset_inventory(backend.validate_spec(dungeon_spec(2), "castle", "dungeon"))
        names = [task["id"] for task in inventory]
        self.assertEqual(len(names), len(set(names)))
        items = [name for name in names if name in backend.ITEM_FRAMES["dungeon"]]
        self.assertEqual(items, list(backend.ITEM_FRAMES["dungeon"]))
        for name in ("chest", "chest_open", "ghost_w1", "brick_w1", "hazard_w1", "guardian_w1"):
            self.assertIn(name, names)
        self.assertNotIn("reward_w0", names)
        self.assertNotIn("power", names)
        self.assertEqual(next(task for task in inventory if task["id"] == "chest_open")["reference"], "chest")
        self.assertLess(names.index("chest"), names.index("chest_open"))

    def test_levels_hold_a_reachable_key_weapons_and_open_doorways(self):
        game = dungeon()
        for index, level in enumerate(level for world in game["worlds"] for level in world["levels"]):
            with self.subTest(level=level["name"]):
                contents = [chest["contents"] for chest in level["chests"]]
                self.assertTrue(contents[0].startswith("weapon:"))
                self.assertEqual(level["locked"], not level["guardian"])
                keys = [chest for chest in level["chests"] if chest["contents"] == "key"]
                self.assertEqual(len(keys), int(level["locked"]))
                if keys:
                    self.assertEqual(keys[0]["y"], 556)
                    self.assertLess(keys[0]["x"], level["exit"]["x"])
                ghosts = [enemy["x"] for enemy in level["enemies"] if enemy["kind"] == "ghost"]
                if ghosts:
                    spirit = next(chest for chest in level["chests"] if chest["contents"] == "weapon:spirit")
                    self.assertLess(spirit["x"], min(ghosts))
                walls = {(x, y) for x, y, kind in level["tiles"] if kind == "wall"}
                inner = [x for x, y in walls if y == backend.CEILING and 64 <= x < level["width"] - 64]
                self.assertTrue(inner)
                for x in inner:
                    self.assertFalse(any((x, y) in walls for y in range(backend.DOOR_TOP, 576, 32)), x)
                self.assertTrue(all((x, 0) in walls for x in range(0, level["width"], 32)))
        self.assertEqual([chest["contents"] for chest in game["worlds"][0]["levels"][0]["chests"]][0], "weapon:blaster")

    def test_repair_keeps_walls_and_chests(self):
        game = dungeon(worlds=1)
        level = game["worlds"][0]["levels"][1]
        before = copy.deepcopy(level)
        backend.repair_failed_sections(game, {"results": [{"level": 1, "passed": False, "final": {"x": level["width"] // 2}}]})
        self.assertEqual([tile for tile in level["tiles"] if tile[2] == "wall"], [tile for tile in before["tiles"] if tile[2] == "wall"])
        self.assertEqual(level["chests"], before["chests"])


def topdown_spec(worlds=5):
    spec = dungeon_spec(worlds)
    for world in spec["worlds"]:
        for level in world["levels"]:
            level["pattern"] = level["pattern"].replace("towers", "maze")
    return spec


def topdown(prompt="Create an overhead castle crawler", seed=42, worlds=5):
    return backend.build_campaign(backend.validate_spec(topdown_spec(worlds), prompt, "topdown"), seed)


def floor_reached(level):
    """Floor cells a walker reaches from the spawn; traps and walls stop it."""
    start = (level["spawn"]["x"] // 32, level["spawn"]["y"] // 32)
    seen, queue = {start}, [start]
    for x, y in queue:
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) not in seen and 0 <= ny < len(level["map"]) and 0 <= nx < len(level["map"][0]) and level["map"][ny][nx] == ".":
                seen.add((nx, ny))
                queue.append((nx, ny))
    return seen


class TopDownTests(unittest.TestCase):
    def test_plan_takes_maze_rooms_and_keeps_the_dungeon_cast(self):
        spec = backend.validate_spec(topdown_spec(), "castle", "topdown")
        self.assertEqual(spec["genre"], "topdown")
        with self.assertRaisesRegex(ValueError, "levels"):
            backend.validate_spec(dungeon_spec(), "castle", "topdown")

    def test_inventory_draws_overhead_tiles_and_the_animated_dungeon_cast(self):
        inventory = backend.asset_inventory(backend.validate_spec(topdown_spec(2), "castle", "topdown"))
        tasks = {task["id"]: task for task in inventory}
        self.assertEqual([task["id"] for task in inventory if task["id"] in backend.ITEM_FRAMES["topdown"]], list(backend.ITEM_FRAMES["topdown"]))
        self.assertEqual({tasks[name]["role"] for name in ("hero", "patrol_w1", "ghost_w1")} | {tasks["guardian_w0"]["role"]}, {"hero", "enemy", "guardian"})
        self.assertIn("seen from directly above", tasks["platform_w1"]["prompt"])
        self.assertIn("seen from directly above", tasks["brick_w1"]["prompt"])
        self.assertIn("front face", tasks["ground_w1"]["prompt"])
        self.assertIn("top-down dungeon game", tasks["splash"]["prompt"])
        self.assertIn("chest_open", tasks)

    def test_every_room_chest_monster_and_the_exit_can_be_reached(self):
        game = topdown()
        self.assertEqual(game, topdown())
        levels = [level for world in game["worlds"] for level in world["levels"]]
        self.assertEqual(len(levels), 30)
        for level in levels:
            with self.subTest(level=level["name"]):
                reached = floor_reached(level)
                cell = lambda point: (point["x"] // 32, point["y"] // 32)
                for point in [level["checkpoint"], level["exit"], *level["chests"], *(enemy for enemy in level["enemies"] if enemy["kind"] != "ghost")]:
                    self.assertIn(cell(point), reached, point)
                self.assertTrue(level["chests"][0]["contents"].startswith("weapon:"))
                self.assertEqual(sum(chest["contents"] == "key" for chest in level["chests"]), int(level["locked"]))
                self.assertEqual(level["locked"], not level["guardian"])
                self.assertEqual(any(enemy["kind"] == "guardian" for enemy in level["enemies"]), level["guardian"])
                self.assertEqual(level["guardian_hp"] > 0, level["guardian"])
                if any(enemy["kind"] == "ghost" for enemy in level["enemies"]):
                    self.assertIn("weapon:spirit", [chest["contents"] for chest in level["chests"]])
                self.assertEqual(len(level["map"]) * 32, level["height"])
                self.assertTrue(all(len(row) * 32 == level["width"] and row[0] == row[-1] == "#" for row in level["map"]))
        self.assertGreater(levels[-1]["rooms"], levels[0]["rooms"])

    def test_repair_clears_the_loss_site_or_weakens_the_guardian(self):
        game = topdown(worlds=1)
        levels = game["worlds"][0]["levels"]
        level = next(level for level in levels if not level["guardian"] and len(level["enemies"]) > 2)
        boss = levels[-1]
        enemy, hp = next(enemy for enemy in level["enemies"]), boss["guardian_hp"]
        lost = {"x": enemy["x"], "y": enemy["y"]}
        repairs = backend.repair_failed_sections(game, {"results": [{"level": levels.index(level), "passed": False, "final": lost},
                                                                    {"level": len(levels) - 1, "passed": False, "final": {"x": 16, "y": 16, "guardian": True}}]})
        self.assertEqual([repair["substitution"] for repair in repairs], ["cleared monsters and traps", "weaker guardian"])
        self.assertNotIn(enemy, level["enemies"])
        self.assertLess(boss["guardian_hp"], hp)

    def test_level_previews_fit_the_canvas(self):
        game = topdown(worlds=1)
        art = {"hero": Image.new("RGBA", (448, 64)), "items": Image.new("RGBA", (19 * 32, 32)), "flag": Image.new("RGBA", (32, 64)),
               "exit": Image.new("RGBA", (64, 96)), "chest": Image.new("RGBA", (48, 40)), "tiles_w0": Image.new("RGBA", (224, 32)),
               **{f"{kind}_w0": Image.new("RGBA", (256, 64)) for kind in ("patrol", "hopper", "flyer", "ghost", "guardian")}}
        for assets in (None, art):
            self.assertEqual(previews.level_map(game, 0, 5, assets).size, previews.SIZE)
        self.assertIn("rooms", previews.level_list(game))


def shooter_spec(worlds=5):
    spec = game_spec(worlds)
    spec["hero"] = {"name": "Comet", "description": "a silver jet", "pilot": "a brave pilot", "upgrade": "twin wing cannons", "final": "golden wings"}
    spec["items"] = {key: character(key) for key in ("collectible", "power", "bomb", "shield", "option", "projectile")}
    for world in spec["worlds"]:
        del world["terrain"], world["hazard"]
        world["enemies"] = {key: character(key) for key in ("fighter", "gunship", "turret")}
        world["levels"] = [{"name": f"{world['name']} {n}", "intro": "Fly", "pattern": pattern, "enemy_kind": kind}
                           for n, (pattern, kind) in enumerate(zip(("mixed", "squadrons", "armada", "fortress", "gauntlet", "treasure"),
                                                                   ("fighter", "gunship", "turret", "fighter", "gunship", "turret")))]
    return spec


def shooter(prompt="Create a sky shooter", seed=42, worlds=5):
    return backend.build_campaign(backend.validate_spec(shooter_spec(worlds), prompt, "shooter"), seed)


class ShooterTests(unittest.TestCase):
    def test_plan_requires_craft_upgrades_pickups_and_flying_enemies(self):
        backend.validate_spec(shooter_spec(), "sky", "shooter")
        for path in (("hero", "upgrade"), ("items", "bomb")):
            spec = shooter_spec()
            del spec[path[0]][path[1]]
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, ".".join(path)):
                backend.validate_spec(spec, "sky", "shooter")

    def test_inventory_draws_top_down_crafts_with_upgrades_and_vertical_backgrounds(self):
        tasks = {task["id"]: task for task in backend.asset_inventory(backend.validate_spec(shooter_spec(2), "sky", "shooter"))}
        self.assertEqual({tasks[name]["reference"] for name in ("hero_2", "hero_3", "splash", "story_w0")}, {"hero"})
        self.assertEqual({task["role"] for name, task in tasks.items() if name.startswith(("hero", "fighter", "gunship", "turret", "guardian"))}, {"ship"})
        self.assertTrue(all("from directly above" in tasks[name]["prompt"] for name in ("hero", "hero_2", "fighter_w1", "guardian_w0")))
        self.assertEqual((tasks["background_w1"]["size"], tasks["background_w1"]["vertical"]), ([512, 1024], True))
        self.assertIn("vertical scrolling shooter", tasks["splash"]["prompt"])
        packed = set(backend.ITEM_FRAMES["shooter"]) | {"collectible"}
        for name in tasks:
            if name not in packed:
                self.assertRegex(name, f"^{backend.ASSET_NAME}$")
        self.assertFalse(any(name.startswith(("tiles", "ground", "flag", "exit")) for name in tasks))

    def test_portrait_keeps_the_craft_and_adds_the_pilot_face(self):
        hero = next(task for task in backend.asset_inventory(backend.validate_spec(shooter_spec(1), "sky", "shooter")) if task["id"] == "hero")
        craft, face = backend.portrait_tasks(hero, "portrait_hero", ["#112233"])
        self.assertIs(craft, hero)
        self.assertEqual((face["id"], face["reference"]), ("face_hero", "portrait_hero"))
        self.assertIn("flying outfit matching this craft: a silver jet", face["prompt"])

    def test_stages_scroll_through_waves_power_ups_and_a_guardian(self):
        game = shooter()
        self.assertEqual(game, shooter())
        levels = [level for world in game["worlds"] for level in world["levels"]]
        self.assertEqual(len(levels), 30)
        for world in game["worlds"]:
            self.assertEqual([level["guardian"] for level in world["levels"]], [False] * 5 + [True])
        for level in levels:
            self.assertEqual([wave["at"] for wave in level["waves"]], sorted(wave["at"] for wave in level["waves"]))
            self.assertTrue(all(0 < wave["at"] < level["length"] and 0 <= wave["x"] <= 1 for wave in level["waves"]))
            self.assertGreaterEqual(len(level["waves"]), 8)
            # A checkpoint start still finds power-ups ahead of it.
            self.assertGreaterEqual(sum(item["kind"] == "power" and item["at"] > level["checkpoint"] for item in level["powerups"]), 2)
            self.assertEqual(level["boss_hp"] > 0, level["guardian"])
        self.assertGreater(levels[-1]["length"], levels[0]["length"])
        self.assertGreater(levels[-1]["bullet_speed"], levels[0]["bullet_speed"])

    def test_repair_thins_waves_before_the_loss_or_weakens_the_guardian(self):
        game = shooter(worlds=1)
        levels = game["worlds"][0]["levels"]
        level, boss = levels[0], levels[-1]
        waves, hp = len(level["waves"]), boss["boss_hp"]
        lost = level["waves"][4]["at"] + 100
        repairs = backend.repair_failed_sections(game, {"results": [{"level": 0, "passed": False, "final": {"distance": lost}},
                                                                    {"level": len(levels) - 1, "passed": False, "final": {"distance": boss["length"]}}]})
        self.assertEqual([repair["substitution"] for repair in repairs], ["thinned enemy waves", "weaker guardian"])
        self.assertLess(len(level["waves"]), waves)
        self.assertFalse(any(lost - 640 <= wave["at"] < lost + 160 for wave in level["waves"]))
        self.assertLess(boss["boss_hp"], hp)

    def test_stage_previews_fit_the_canvas(self):
        game = shooter(worlds=1)
        art = {"background_w0": Image.new("RGB", (512, 2048), "#335577"), "items": Image.new("RGBA", (9 * 32, 32), "white"), "hero": Image.new("RGBA", (64, 64), "green"),
               **{f"{kind}_w0": Image.new("RGBA", (size, size), "red") for kind, size in (("fighter", 48), ("gunship", 80), ("turret", 48), ("guardian", 192))}}
        for assets in (None, art):
            self.assertEqual(previews.level_map(game, 0, 5, assets).size, previews.SIZE)
        self.assertIn("waves", previews.level_list(game))
        self.assertIn("Pilot: a brave pilot", previews.story_text(game))


class MusicTests(unittest.TestCase):
    def test_every_world_gets_its_own_track(self):
        spec = backend.validate_spec(dungeon_spec(), "castle with 12 levels in 3 worlds", "dungeon")
        spec["worlds"] = spec["worlds"][:3]
        tracks = music.music_tracks(spec, "dungeon")
        self.assertEqual([track["id"] for track in tracks], ["title", "w0", "w1", "w2", "guardian", "ending"])
        self.assertEqual(len({(track["bpm"], track["keyscale"]) for track in tracks[1:4]}), 3)
        self.assertTrue(all("dungeon" in track["tags"] and "no vocals" in track["tags"] for track in tracks))

    def test_loop_point_is_continuous(self):
        rate = 1000
        time = np.arange(rate * 10) / rate
        waveform = np.stack([np.sin(2 * np.pi * 3 * time + phase) for phase in (0, 1)]).astype(np.float32)
        loop = music.seamless_loop(waveform, rate, overlap=1.0)
        step = np.abs(np.diff(loop, axis=1)).max()
        self.assertLessEqual(np.abs(loop[:, 0] - loop[:, -1]).max(), step * 1.5)
        self.assertLessEqual(np.abs(loop).max(), 0.951)

    def test_export_copies_tracks_and_maps_them(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            track = root / "title.mp3"
            track.write_bytes(b"mp3")
            target = root / "game"
            game = dungeon(worlds=1)
            images = {**ExportTests.images(), "chest": Image.new("RGBA", (48, 40)), "chest_open": Image.new("RGBA", (48, 40)),
                      "ghost_w0": Image.new("RGBA", (64, 64))}
            backend.export_game(game, images, target, {"music_model": "ace.safetensors"}, {"title": str(track), "w0": str(track)})
            public = json.loads((target / "game.json").read_text(encoding="utf-8"))
            self.assertEqual(public["audio"]["music_title"], "audio/music_title.mp3")
            self.assertNotIn("music", public["audio"])
            self.assertEqual(public["item_frames"]["blade"], 7)
            self.assertEqual((target / "audio" / "music_w0.mp3").read_bytes(), b"mp3")
            self.assertFalse((target / "audio" / "music.wav").exists())


if __name__ == "__main__":
    unittest.main()


class PreviewTests(unittest.TestCase):
    def test_every_stage_previews_on_one_canvas_size(self):
        game = campaign()
        spec = backend.validate_spec(game_spec(), "dragons")
        story = previews.story_text(spec)
        for text in ("DRAGON TRAIL", "WORLD 5 — World 4", "Taunt: Turn back!", "INTERFACE TEXT"):
            self.assertIn(text, story)
        self.assertEqual(previews.level_list(game).count("\n  World "), 30)
        widest = max((level for world in game["worlds"] for level in world["levels"]), key=lambda level: level["width"])
        world = next(index for index, world in enumerate(game["worlds"]) if widest in world["levels"])
        art = {"hero": Image.new("RGBA", (448, 64)), "items": Image.new("RGBA", (224, 32)), "flag": Image.new("RGBA", (32, 64)),
               "exit": Image.new("RGBA", (64, 96)), f"background_w{world}": Image.new("RGBA", (2048, 512)), f"tiles_w{world}": Image.new("RGBA", (224, 32))}
        art.update({f"{kind}_w{world}": Image.new("RGBA", (128, 64)) for kind in ("patrol", "hopper", "flyer", "guardian")})
        index = game["worlds"][world]["levels"].index(widest)
        images = [previews.level_map(game, world, index), previews.level_map(game, world, index, art), previews.frame(Image.new("RGB", (1024, 512)), "scene")]
        self.assertEqual({image.size for image in images}, {previews.SIZE})
        self.assertEqual(tuple(previews.batch(images).shape), (3, 720, 1280, 3))
