# Geekatplay Studio - Vladimir Chopine - geekatplay.com
"""Workflow previews of every generation stage: story text, level maps, character sheets and art kits."""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import torch


ROOT = Path(__file__).resolve().parent
SIZE = (1280, 720)
HEADER = 44
FONT = ROOT / "vendor" / "DejaVuSans.ttf"
LEVEL_HEIGHT = 640
ENEMY_COLORS = {"patrol": "#e0533d", "hopper": "#9b59d0", "flyer": "#36b6d9", "ghost": "#d8f4ff", "guardian": "#8c1c13",
                "fighter": "#e0533d", "gunship": "#9b59d0", "turret": "#36b6d9"}
PLAYFIELD = 576
TILE_COLORS = {"ground": "#7a5532", "platform": "#c9a46b", "brick": "#b4532a", "reward": "#f2c14e", "power": "#f2c14e", "hazard": "#d23c3c", "wall": "#4b4f63"}
TILE_FRAMES = {"platform": 2, "brick": 3, "wall": 3, "reward": 4, "power": 4, "hazard": 6}


def font(size):
    return ImageFont.truetype(str(FONT), size)


def frame(image, title):
    """Fit an image under a title bar on the fixed preview canvas so every stage previews as one batch."""
    canvas = Image.new("RGB", SIZE, "#101727")
    draw = ImageDraw.Draw(canvas)
    draw.text((16, 10), title, fill="white", font=font(20))
    if image is not None:
        scale = min(SIZE[0] / image.width, (SIZE[1] - HEADER) / image.height)
        fitted = image.convert("RGBA").resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                                              Image.Resampling.NEAREST if scale >= 1 else Image.Resampling.LANCZOS)
        canvas.paste(fitted, ((SIZE[0] - fitted.width) // 2, HEADER + (SIZE[1] - HEADER - fitted.height) // 2), fitted)
    return canvas


def batch(images):
    return torch.from_numpy(np.stack([np.asarray(image.convert("RGB"), dtype=np.float32) / 255 for image in images]))


def story_text(spec):
    hero = spec["hero"]
    lines = [spec["title"].upper(), spec["premise"], "", f"Look: {spec['aesthetic']}", f"Palette: {', '.join(spec['palette'])}", "",
             f"HERO — {hero['name']}: {hero['description']}"]
    if "pilot" in hero:
        lines += [f"  Pilot: {hero['pilot']}", f"  Upgrade: {hero['upgrade']}", f"  Fully powered: {hero['final']}"]
    lines += ["", "ITEMS"]
    lines += [f"  {role}: {item['name']} — {item['description']}" for role, item in spec["items"].items()]
    for group in ("weapons", "armor"):
        if group in spec:
            lines += ["", group.upper()] + [f"  {role}: {item['name']} — {item['description']}" for role, item in spec[group].items()]
    lines += ["", "INTRO"] + [f"  {page}" for page in spec["story"]["intro"]]
    for index, world in enumerate(spec["worlds"], 1):
        lines += ["", f"WORLD {index} — {world['name']}", f"  {world['description']}", f"  Story: {world['story']}"]
        if "terrain" in world:
            lines.append(f"  Terrain: {world['terrain']} · Hazard: {world['hazard']}")
        lines += [f"  Enemy ({kind}): {enemy['name']} — {enemy['description']}" for kind, enemy in world["enemies"].items()]
        guardian = world["guardian"]
        lines += [f"  Guardian: {guardian['name']} — {guardian['description']}", f"  Taunt: {guardian['taunt']}"]
        lines += [f"  Level idea: {level['name']} ({level['pattern']}, {level['enemy_kind']}) — {level['intro']}" for level in world["levels"]]
    lines += ["", "ENDING"] + [f"  {page}" for page in spec["story"]["ending"]]
    lines += ["", "INTERFACE TEXT"] + [f"  {key}: {value}" for key, value in spec["copy"].items()]
    return "\n".join(lines)


def level_title(game, world_index, level_index, level):
    guardian = f", guardian {game['worlds'][world_index]['guardian']['name']}" if level["guardian"] else ""
    if "waves" in level:
        enemies = sum(wave["count"] for wave in level["waves"])
        return (f"World {world_index + 1}-{level_index + 1} · {level['name']} — {level['pattern']}, {level['length'] // level['speed']} seconds of flight, "
                f"{len(level['waves'])} waves, {enemies} enemies, {len(level['powerups'])} power-ups{guardian}")
    enemies = [enemy for enemy in level["enemies"] if enemy["kind"] != "guardian"]
    chests = f", {len(level['chests'])} chests" if "chests" in level else ""
    size = f"{level['rooms']} rooms" if "map" in level else f"{level['width'] // 32} columns"
    return (f"World {world_index + 1}-{level_index + 1} · {level['name']} — {level['pattern']}, {size}, "
            f"{len(enemies)} enemies, {len(level['coins'])} coins{chests}{guardian}")


def level_list(game):
    lines = []
    for world_index, world in enumerate(game["worlds"]):
        lines.append(f"WORLD {world_index + 1} — {world['name']}")
        lines += [f"  {level_title(game, world_index, index, level)}\n    {level['intro']}" for index, level in enumerate(world["levels"])]
    return "\n".join(lines)


def _paint_schematic(level, sky):
    image = Image.new("RGB", (level["width"], LEVEL_HEIGHT), sky)
    draw = ImageDraw.Draw(image)
    for x, y, kind in level["tiles"]:
        if kind == "hazard":
            draw.polygon([(x, y + 32), (x + 16, y + 4), (x + 32, y + 32)], fill=TILE_COLORS[kind])
        else:
            draw.rectangle((x, y, x + 31, y + 31), fill=TILE_COLORS[kind], outline="#2b1d10")
            if kind in ("reward", "power"):
                draw.text((x + 10, y + 4), "?", fill="#5a3a00", font=font(22))
    for platform in level["moving_platforms"]:
        x, y, half = platform["x"], platform["y"], platform["width"] // 2
        draw.rectangle((x - half, y - 8, x + half, y + 8), fill="#4f8fd6")
        draw.line((x - half - platform["range"], y, x + half + platform["range"], y), fill="#4f8fd6", width=2)
    for coin in level["coins"]:
        draw.ellipse((coin["x"] - 8, coin["y"] - 8, coin["x"] + 8, coin["y"] + 8), fill="#ffd84a", outline="#8a6a00")
    for chest in level.get("chests", []):
        draw.rectangle((chest["x"] - 20, chest["y"] - 16, chest["x"] + 20, chest["y"] + 20), fill="#a8642a", outline="#ffd84a", width=3)
    for item in level["powerups"]:
        draw.rounded_rectangle((item["x"] - 12, item["y"] - 12, item["x"] + 12, item["y"] + 12), 6, fill="#ff9d2e")
    for enemy in level["enemies"]:
        radius = 36 if enemy["kind"] == "guardian" else 16
        draw.ellipse((enemy["x"] - radius, enemy["y"] - radius, enemy["x"] + radius, enemy["y"] + radius), fill=ENEMY_COLORS[enemy["kind"]])
    for point, color in ((level["spawn"], "#3bd16f"), (level["checkpoint"], "#ffffff")):
        draw.line((point["x"], point["y"] - 40, point["x"], point["y"] + 30), fill=color, width=4)
        draw.polygon([(point["x"], point["y"] - 40), (point["x"] + 26, point["y"] - 30), (point["x"], point["y"] - 20)], fill=color)
    exit = level["exit"]
    draw.rectangle((exit["x"] - 24, exit["y"] - 48, exit["x"] + 24, exit["y"] + 48), fill="#2e2a5a", outline="#c9b8ff", width=3)
    return image


def _sprite(sheet, index, size):
    return sheet.crop((index * size, 0, (index + 1) * size, sheet.height))


def _paint_art(level, world_index, assets):
    background = assets[f"background_w{world_index}"]
    background = background.resize((round(background.width * LEVEL_HEIGHT / background.height), LEVEL_HEIGHT))
    image = Image.new("RGBA", (level["width"], LEVEL_HEIGHT))
    for x in range(0, level["width"], background.width):
        image.paste(background, (x, 0))
    tiles, items = assets[f"tiles_w{world_index}"], assets["items"]
    ground = {(x, y) for x, y, kind in level["tiles"] if kind == "ground"}
    for x, y, kind in level["tiles"]:
        index = (1 if (x, y - 32) in ground else 0) if kind == "ground" else TILE_FRAMES[kind]
        image.alpha_composite(_sprite(tiles, index, 32), (x, y))
    for platform in level["moving_platforms"]:
        for x in range(platform["x"] - platform["width"] // 2, platform["x"] + platform["width"] // 2, 32):
            image.alpha_composite(_sprite(tiles, 2, 32).crop((0, 0, 32, 16)), (x, platform["y"] - 8))
    for coin in level["coins"]:
        image.alpha_composite(_sprite(items, 0, 32), (coin["x"] - 16, coin["y"] - 16))
    for item in level["powerups"]:
        image.alpha_composite(_sprite(items, 4 if item["kind"] == "projectile" else 5, 32), (item["x"] - 16, item["y"] - 16))
    for chest in level.get("chests", []):
        image.alpha_composite(assets["chest"], (chest["x"] - 24, chest["y"] - 20))
    for point, name in ((level["checkpoint"], "flag"), (level["exit"], "exit")):
        sprite = assets[name]
        image.alpha_composite(sprite, (point["x"] - sprite.width // 2, point["y"] - sprite.height // 2))
    actors = [(level["spawn"], "hero", 1)] + [(enemy, f"{enemy['kind']}_w{world_index}", 1.5 if enemy["kind"] == "guardian" else 1) for enemy in level["enemies"]]
    for point, name, scale in actors:
        sprite = _sprite(assets[name], 0, 64)
        if scale != 1:
            sprite = sprite.resize((96, 96), Image.Resampling.NEAREST)
        image.alpha_composite(sprite.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if name != "hero" else sprite,
                              (point["x"] - sprite.width // 2, point["y"] - sprite.height // 2))
    return image


def _paint_shooter(level, world_index, sky, assets):
    """The scroll as one tall strip, start at the bottom: wave enemies, power-ups, medals, checkpoint and guardian."""
    top = 400
    height = level["length"] + top + 540
    image = Image.new("RGBA", (PLAYFIELD, height), sky)
    if assets:
        background = assets[f"background_w{world_index}"]
        background = background.resize((PLAYFIELD, round(background.height * PLAYFIELD / background.width)))
        for y in range(height, -background.height, -background.height):
            image.paste(background, (0, y - background.height))
    draw = ImageDraw.Draw(image)
    y = lambda at: height - 540 - at
    draw.line((0, y(level["checkpoint"]), PLAYFIELD, y(level["checkpoint"])), fill="#ffffff", width=4)

    def icon(name, x, at, size, color):
        if assets:
            sprite = assets[name]
            scale = size / max(sprite.size)
            sprite = sprite.resize((max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale))), Image.Resampling.NEAREST)
            image.alpha_composite(sprite.transpose(Image.Transpose.FLIP_TOP_BOTTOM) if name.split("_w")[0] in ENEMY_COLORS else sprite,
                                  (round(x - sprite.width / 2), round(y(at) - sprite.height / 2)))
        else:
            draw.ellipse((x - size / 2, y(at) - size / 2, x + size / 2, y(at) + size / 2), fill=color)

    for wave in level["waves"]:
        for n in range(wave["count"]):
            x = PLAYFIELD * min(0.92, max(0.08, wave["x"] + (n - (wave["count"] - 1) / 2) * 0.12))
            icon(f"{wave['kind']}_w{world_index}", x, wave["at"] + 50 * (wave["formation"] == "column") * n, 64 if wave["kind"] == "gunship" else 40, ENEMY_COLORS[wave["kind"]])
    items = assets and assets["items"]
    for item in level["powerups"]:
        if items:
            index = 4 + ("power", "bomb", "shield", "option").index(item["kind"])
            image.alpha_composite(_sprite(items, index, 32).resize((48, 48), Image.Resampling.NEAREST), (round(PLAYFIELD * item["x"]) - 24, y(item["at"]) - 24))
        else:
            draw.rounded_rectangle((PLAYFIELD * item["x"] - 14, y(item["at"]) - 14, PLAYFIELD * item["x"] + 14, y(item["at"]) + 14), 6, fill="#ff9d2e")
    for medal in level["medals"]:
        for n in range(medal["count"]):
            x, at = PLAYFIELD * medal["x"], medal["at"] + n * 40
            if items:
                image.alpha_composite(_sprite(items, 0, 32), (round(x) - 16, y(at) - 16))
            else:
                draw.ellipse((x - 8, y(at) - 8, x + 8, y(at) + 8), fill="#ffd84a")
    if level["guardian"]:
        icon(f"guardian_w{world_index}", PLAYFIELD / 2, level["length"] + 200, 192, ENEMY_COLORS["guardian"])
    icon("hero", PLAYFIELD / 2, 70, 64, "#3bd16f")
    return image


def _paint_topdown(level, world_index, assets):
    """The overhead map: wall faces where floor lies below a wall, wall tops elsewhere, floor traps, coins, chests and monsters.
    Rock that touches no floor is left to the backdrop, as in the game."""
    image = Image.new("RGBA", (level["width"], level["height"]), "#2a2f3d")
    draw = ImageDraw.Draw(image)
    tiles = assets and assets[f"tiles_w{world_index}"]
    rows = level["map"]
    wall = lambda x, y: not (0 <= y < len(rows) and 0 <= x < len(rows[0])) or rows[y][x] == "#"
    for y, row in enumerate(rows):
        for x, cell in enumerate(row):
            if all(wall(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                continue
            if cell == "#":
                below = wall(x, y + 1)
                frame, color = (3, "#4b4f63") if below else (0, "#7d6a55")
            else:
                frame, color = 2, "#b9b2a1"
            if tiles:
                image.alpha_composite(_sprite(tiles, frame, 32), (x * 32, y * 32))
            else:
                draw.rectangle((x * 32, y * 32, x * 32 + 31, y * 32 + 31), fill=color)
            if cell == "^":
                if tiles:
                    image.alpha_composite(_sprite(tiles, 6, 32), (x * 32, y * 32))
                else:
                    draw.polygon([(x * 32, y * 32 + 30), (x * 32 + 16, y * 32 + 4), (x * 32 + 32, y * 32 + 30)], fill=TILE_COLORS["hazard"])

    def place(name, point, color, radius):
        if assets:
            sprite = assets[name]
            if sprite.height == 64 and sprite.width > 64:
                sprite = _sprite(sprite, 0, 64)
            if radius > 20:
                sprite = sprite.resize((sprite.width * 3 // 2, sprite.height * 3 // 2), Image.Resampling.NEAREST)
            image.alpha_composite(sprite, (point["x"] - sprite.width // 2, point["y"] - sprite.height + 10))
        else:
            draw.ellipse((point["x"] - radius, point["y"] - radius, point["x"] + radius, point["y"] + radius), fill=color)

    for coin in level["coins"]:
        if assets:
            image.alpha_composite(_sprite(assets["items"], 0, 32), (coin["x"] - 16, coin["y"] - 16))
        else:
            draw.ellipse((coin["x"] - 8, coin["y"] - 8, coin["x"] + 8, coin["y"] + 8), fill="#ffd84a")
    place("exit", level["exit"], "#c9b8ff", 20)
    place("flag", level["checkpoint"], "#ffffff", 12)
    for chest in level["chests"]:
        place("chest", chest, "#a8642a", 14)
    for enemy in sorted(level["enemies"], key=lambda enemy: enemy["y"]):
        place(f"{enemy['kind']}_w{world_index}", enemy, ENEMY_COLORS[enemy["kind"]], 30 if enemy["kind"] == "guardian" else 14)
    place("hero", level["spawn"], "#3bd16f", 14)
    return image


def level_map(game, world_index, level_index, assets=None):
    """Draw a whole level wrapped into rows on one preview canvas, schematic or with its generated art."""
    level = game["worlds"][world_index]["levels"][level_index]
    if "waves" in level:
        # The tall shooter strip wraps into columns, read left to right and bottom to top.
        painted = _paint_shooter(level, world_index, game["worlds"][world_index]["background"], assets)
        rows = SIZE[1] - HEADER - 10
        scale = 0.25
        while math.ceil(painted.height * scale / rows) * (PLAYFIELD * scale + 10) > SIZE[0]:
            scale *= 0.9
        small = painted.resize((round(PLAYFIELD * scale), round(painted.height * scale)), Image.Resampling.LANCZOS)
        canvas = frame(None, level_title(game, world_index, level_index, level))
        for column in range(math.ceil(small.height / rows)):
            bottom = small.height - column * rows
            piece = small.crop((0, max(0, bottom - rows), small.width, bottom))
            canvas.paste(piece, (column * (small.width + 10), SIZE[1] - 5 - piece.height), piece)
        return canvas
    if "map" in level:
        return frame(_paint_topdown(level, world_index, assets), level_title(game, world_index, level_index, level))
    painted = _paint_art(level, world_index, assets) if assets else _paint_schematic(level, game["worlds"][world_index]["background"])
    scale, gap = 0.5, 10
    rows = lambda s: math.ceil(level["width"] * s / SIZE[0])
    while rows(scale) * (LEVEL_HEIGHT * scale + gap) > SIZE[1] - HEADER:
        scale *= 0.9
    small = painted.resize((max(1, round(level["width"] * scale)), round(LEVEL_HEIGHT * scale)), Image.Resampling.LANCZOS)
    canvas = frame(None, level_title(game, world_index, level_index, level))
    for row in range(rows(scale)):
        canvas.paste(small.crop((row * SIZE[0], 0, min((row + 1) * SIZE[0], small.width), small.height)), (0, HEADER + row * (small.height + gap)))
    return canvas


def character_sheet(title, concept, contact):
    canvas = frame(None, title)
    side = SIZE[1] - HEADER - 20
    concept = concept.convert("RGB").resize((min(side, 480), min(side, 480)), Image.Resampling.LANCZOS)
    canvas.paste(concept, (10, HEADER + 10))
    scale = min((SIZE[0] - concept.width - 30) / contact.width, side / contact.height, 1)
    contact = contact.resize((round(contact.width * scale), round(contact.height * scale)), Image.Resampling.NEAREST)
    canvas.paste(contact, (concept.width + 20, HEADER + 10))
    return canvas


def art_kit(title, world_index, assets, item_names, tile_names):
    """World tiles, items, checkpoint flag, exit and chests, enlarged on the world background."""
    canvas = frame(assets[f"background_w{world_index}"], title).convert("RGBA")
    draw = ImageDraw.Draw(canvas)
    tiles = [(index, name) for index, name in enumerate(tile_names) if name]
    items = [(0, "coin")] + list(enumerate(item_names, 4))
    sheets = [(assets[f"tiles_w{world_index}"], tiles, 70), (assets["items"], items, 290)] if tiles else [(assets["items"], items, 70)]
    for sheet, slots, top in sheets:
        size = min(128, 1200 // len(slots) - 24)
        for column, (index, name) in enumerate(slots):
            left = 40 + column * (size + 24)
            draw.rectangle((left - 6, top - 6, left + size + 6, top + size + 32), fill=(16, 23, 39, 190))
            canvas.alpha_composite(_sprite(sheet, index, 32).resize((size, size), Image.Resampling.NEAREST), (left, top))
            draw.text((left, top + size + 6), name, fill="white", font=font(min(18, size // 5)))
    extras = [name for name in ("flag", "exit", "chest", "chest_open") if name in assets]
    for column, name in enumerate(extras):
        left = 160 + column * 260
        sprite = assets[name]
        scale = min(150 / sprite.width, 150 / sprite.height)
        sprite = sprite.resize((round(sprite.width * scale), round(sprite.height * scale)), Image.Resampling.NEAREST)
        draw.rectangle((left - 8, 532, left + 220, 708), fill=(16, 23, 39, 190))
        canvas.alpha_composite(sprite, (left, 540))
        draw.text((left + 120, 682), name, fill="white", font=font(18))
    return canvas.convert("RGB")
