# Geekatplay Studio - Vladimir Chopine - geekatplay.com
from collections import deque
import math

import numpy as np
from PIL import Image, ImageDraw


def _remove_border_background(image):
    image = image.convert("RGBA")
    pixels = np.array(image)
    border = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    background = np.median(border[:, :3], axis=0)
    if (pixels[:, :, 3] < 255).any():
        light = pixels[:, :, 3] == 0
    else:
        light = np.abs(pixels[:, :, :3].astype(np.int16) - background).max(axis=2) < 45
    height, width = light.shape
    pending = deque([(x, 0) for x in range(width)] + [(x, height - 1) for x in range(width)]
                    + [(0, y) for y in range(height)] + [(width - 1, y) for y in range(height)])
    visited = np.zeros_like(light)
    while pending:
        x, y = pending.popleft()
        if x < 0 or y < 0 or x >= width or y >= height or visited[y, x] or not light[y, x]:
            continue
        visited[y, x] = True
        pending.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
    if (pixels[:, :, 3] == 255).all():
        # Flux softens outlines into a few pixels of pale fringe; peel the pale pixels touching the cleared background.
        pale = np.abs(pixels[:, :, :3].astype(np.int16) - background).max(axis=2) < 110
        for _ in range(4):
            edge = np.zeros_like(visited)
            edge[1:] |= visited[:-1]
            edge[:-1] |= visited[1:]
            edge[:, 1:] |= visited[:, :-1]
            edge[:, :-1] |= visited[:, 1:]
            visited |= edge & pale
    pixels[visited, 3] = 0
    return pixels, light


def _extract_poses(image, minimum_frames):
    pixels, light = _remove_border_background(image)
    height, width = light.shape
    solid = (pixels[:, :, 3] > 0) & ~light
    seen = np.zeros_like(solid)
    labels = np.zeros(solid.shape, dtype=np.int32)
    components = []
    component_id = 0
    for y, x in zip(*np.nonzero(solid)):
        if seen[y, x]:
            continue
        component_id += 1
        pending = [(int(x), int(y))]
        seen[y, x] = True
        points = []
        while pending:
            px, py = pending.pop()
            points.append((px, py))
            labels[py, px] = component_id
            for nx, ny in ((px - 1, py), (px + 1, py), (px, py - 1), (px, py + 1)):
                if 0 <= nx < width and 0 <= ny < height and solid[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    pending.append((nx, ny))
        if len(points) >= 16:
            xs, ys = zip(*points)
            components.append((len(points), (min(xs), min(ys), max(xs) + 1, max(ys) + 1), component_id))
    if not components:
        raise ValueError("Generated sprite frame 1 is empty; regenerate the artwork.")
    minimum = max(area for area, _, _ in components) * 0.2

    def cell(box):
        return (box[0] + box[2]) * 2 // width, (box[1] + box[3]) // height

    # Ground drawn under an airborne pose is a separate blob below a larger one in the same 4x2 cell, not a pose.
    def ground(area, box):
        return any(other > area and cell(above) == cell(box) and box[1] > (above[1] + above[3]) / 2
                   for other, above, _ in components)

    bounds = [(bounds, label) for area, bounds, label in components if area >= minimum and not ground(area, bounds)
              and bounds[0] > 0 and bounds[1] > 0 and bounds[2] < width and bounds[3] < height]
    if len(bounds) < minimum_frames:
        raise ValueError(f"Generated artwork contains only {len(bounds)} complete separated poses; need {minimum_frames}. Regenerate a sprite sheet, not a single character.")
    frame_count = min(8, len(bounds))
    rows = []
    for box, label in sorted(bounds, key=lambda item: (item[0][1] + item[0][3]) / 2):
        center = (box[1] + box[3]) / 2
        if not rows or center - rows[-1][0] > (box[3] - box[1]) * 0.6:
            rows.append((center, []))
        rows[-1][1].append((box, label))
    chosen = []
    for _, row in reversed(rows):
        chosen[0:0] = sorted(row, key=lambda item: item[0][0])[:frame_count - len(chosen)]
        if len(chosen) == frame_count:
            break
    frames = []
    for (left, top, right, bottom), label in chosen:
        frame = pixels[top:bottom, left:right].copy()
        region = labels[top:bottom, left:right]
        frame[(region != label) & (region != 0), 3] = 0
        frames.append(Image.fromarray(frame))
    return frames


def _animation_states(role):
    if role not in ("hero", "enemy", "guardian"):
        raise ValueError("Character role must be hero, enemy, or guardian.")
    states = {
        "idle": (4, 5, -1), "run": (8 if role == "hero" else 4, 12, -1),
        "jump": (2, 8, -1), "fall": (2, 8, -1), "hurt": (2, 9, 0),
        "defeat": (4 if role != "enemy" else 3, 7, 0), "attack": (4, 12, 0),
    }
    if role == "enemy":
        return {key: states[key] for key in ("run", "defeat")}
    if role == "guardian":
        return {key: states[key] for key in ("idle", "run", "attack", "hurt", "defeat")}
    return states


def state_prompts(role, motion=""):
    base = ("Create a pixel-art animation sprite sheet of the EXACT character in the reference image. "
            "Preserve its identity, silhouette, anatomy, costume, palette, head and torso proportions, and pixel-art style. "
            "Keep every reference appendage visible; never add new body parts or costume elements. "
            "Exactly EIGHT complete side-profile poses in FOUR equally spaced columns and TWO equally spaced rows. "
            "All characters face RIGHT. Identical camera and character scale in every cell; no zoom. "
            "Every full body fits inside its cell with generous padding. ")
    isolation = (" Draw only the character, on a pure WHITE background: no ground, floor, grass, plants, rocks, sand, water, "
                 "lava, platform, shadows, scenery, text, labels, grid lines, projectiles or detached effects.")
    actions = {
        "idle": ("Eight IDLE poses: two repeats of a four-frame breathing loop. Relaxed stance, feet planted, "
                 "subtle shoulder and head movement, a gentle blink and accessory settling. No walking."),
        "run": ("Eight successive RUNNING poses in one complete cycle: left foot forward contact, left foot "
                "weight bearing, left foot push off, airborne stride, right foot forward contact, right foot "
                "weight bearing, right foot push off, opposite airborne stride. Arms swing opposite the legs. "
                "Visibly different bent knees and foot positions; not eight identical standing characters."),
        "jump": ("EVERY pose shows an AIRBORNE JUMP with both knees bent and both feet tucked up beneath the "
                 "body, arms raised for momentum. First pose has arms bent upward; second pose reaches arms "
                 "higher and tucks knees further. Repeat this alternating pair four times for eight poses. "
                 "Keep every reference appendage visible. No standing or walking."),
        "fall": ("Eight FALLING poses in four alternating pairs. First pose: descending with legs extended "
                 "below torso and arms spread for balance. Second pose: preparing to land with knees bending "
                 "and arms raised. Repeat that pair four times. No running or grounded standing poses."),
        "hurt": ("EVERY pose shows a HURT reaction: eyes squeezed shut, head tilted BACK away from impact, "
                 "shoulders flinching, arms crossed protectively over the belly. Alternate between a strong "
                 "backward flinch and a smaller recovering flinch for eight poses. No neutral idle or walking "
                 "poses. Intact body and appendages, no injuries or blood."),
        "defeat": ("Eight successive DEFEAT poses: upright and dazed, staggering backward, knees buckling, "
                   "leaning backward, crouching off balance, falling onto one side, landing on the ground, "
                   "then lying still with eyes closed. Intact anatomy throughout. Keep the entire lying body "
                   "inside its cell. Cartoon defeat, no injuries or blood."),
        "attack": ("Eight poses showing two repeats of a FOUR-frame projectile ATTACK cycle. Prepare with "
                   "mouth closed and arms bent; lean forward with mouth opening; extend the head and arms "
                   "with mouth fully open; recover upright and close mouth. Bottom row repeats those four "
                   "stages. Feet planted. No fire, beams, smoke, weapons, or separate effects."),
    }
    if role != "hero":
        actions["run"] = (f"Eight successive poses of one complete looping movement cycle: {motion}. "
                          "Legs, wings, tail and body visibly change position from pose to pose; "
                          "not eight identical standing characters.")
    return {state: base + actions[state] + isolation for state in _animation_states(role)}


RUN_MOTION = 0.25
# Bump when the run-sheet rules change so cached run sheets are generated and checked again.
RUN_VERSION = 2
RUN_CLEANUP = ("This image is a rough pixel-art sprite sheet: eight running poses of one character in a 4x2 grid, with crudely "
               "drawn legs. Redraw it as a clean, polished pixel-art sprite sheet: keep the same eight cells, the same character and "
               "EXACTLY the same leg, knee and foot position in every cell, so the legs form a running cycle. Fix the joins so the "
               "legs grow naturally out of the body, and give the legs and feet proper shading and dark outlines like the rest of the "
               "character. Same identity, costume, colors and style. All face RIGHT, same size. Pure white background, no shadows, "
               "ground or text.")


def _dominant(colors):
    colors = colors[colors.sum(1) >= np.percentile(colors.sum(1), 20)]
    bins = colors // 24 * 24
    values, counts = np.unique(bins, axis=0, return_counts=True)
    return tuple(int(v) for v in colors[(bins == values[counts.argmax()]).all(1)].mean(0))


def run_cycle_guide(subject):
    """Rough eight-pose run sheet: the character's own upper body over legs redrawn in a run cycle in its own colors.

    Reference-conditioned sheets copy the reference pose, so the leg cycle is drawn here and the image model only cleans it up."""
    pixels = np.asarray(subject.convert("RGBA"))
    alpha = pixels[:, :, 3] > 0
    height, width = alpha.shape
    hip = int(height * 0.68)
    leg = pixels[hip:][alpha[hip:]][:, :3].astype(int)
    brightness = leg.sum(1)
    outline = tuple(int(v) for v in np.median(leg[brightness <= np.percentile(brightness, 12)], 0))
    middle, foot_top = hip + (height - hip) // 2, height - (height - hip) // 3
    pants = _dominant(pixels[hip:middle][alpha[hip:middle]][:, :3].astype(int))
    shoe = _dominant(pixels[foot_top:][alpha[foot_top:]][:, :3].astype(int))
    leg_width = max(6, int(width * 0.13))
    leg_length = height - hip
    upper = subject.crop((0, 0, width, hip + leg_width // 2))
    hip_x = int(np.flatnonzero(alpha[hip]).mean()) if alpha[hip].any() else width // 2
    scale = min(200 / height, 220 / width)
    sheet = Image.new("RGBA", (1024, 512), "white")
    for index in range(8):
        cell = Image.new("RGBA", (width + 2 * leg_length, height + leg_length))
        draw = ImageDraw.Draw(cell)
        phase = 2 * math.pi * index / 8
        bob = int(leg_length * 0.08 * abs(math.sin(phase)))
        joint = (leg_length + hip_x, hip + bob)
        for offset, shade in ((math.pi, 0.72), (0, 1.0)):
            swing = phase + offset
            thigh = 40 * math.cos(swing)
            shin = thigh - (12 + 80 * max(0.0, -math.sin(swing)))
            knee = (joint[0] + leg_length * 0.5 * math.sin(math.radians(thigh)), joint[1] + leg_length * 0.5 * math.cos(math.radians(thigh)))
            ankle = (knee[0] + leg_length * 0.5 * math.sin(math.radians(shin)), knee[1] + leg_length * 0.5 * math.cos(math.radians(shin)))
            for color, line in ((outline, leg_width + max(4, leg_width // 4)), (tuple(int(v * shade) for v in pants), leg_width)):
                draw.line([joint, knee, ankle], fill=color + (255,), width=line, joint="curve")
            foot = (ankle[0] - leg_width * 0.5, ankle[1] - leg_width * 0.45, ankle[0] + leg_width * 1.1, ankle[1] + leg_width * 0.35)
            draw.ellipse((foot[0] - 2, foot[1] - 2, foot[2] + 2, foot[3] + 2), fill=outline + (255,))
            draw.ellipse(foot, fill=tuple(int(v * shade) for v in shoe) + (255,))
            if offset:
                cell.alpha_composite(upper, (leg_length, bob))
        cell = cell.crop(cell.getbbox())
        cell = cell.resize((round(cell.width * scale), round(cell.height * scale)), Image.Resampling.NEAREST)
        sheet.alpha_composite(cell, ((index % 4) * 256 + 128 - cell.width // 2, (index // 4) * 256 + 236 - cell.height))
    return sheet.convert("RGB")


def squash_cycle(sheet, role):
    """Fallback for a hopper or flyer whose generated cycle barely moves: its own poses on a squash-and-stretch beat."""
    frames = _extract_poses(sheet, _animation_states(role)["run"][0])
    scale = min(1, 200 / max(frame.height for frame in frames), 210 / max(frame.width for frame in frames))
    result = Image.new("RGBA", (1024, 512), "white")
    for index in range(8):
        frame = frames[index % len(frames)]
        beat = math.sin(2 * math.pi * index / 8)
        frame = frame.resize((max(1, round(frame.width * scale * (1 - 0.1 * beat))), max(1, round(frame.height * scale * (1 + 0.14 * beat)))),
                             Image.Resampling.NEAREST)
        result.alpha_composite(frame, ((index % 4) * 256 + 128 - frame.width // 2, (index // 4) * 256 + 246 - frame.height))
    return result.convert("RGB")


def run_motion(sheet, role, lower=0.35):
    """Mean silhouette change between consecutive run frames, measured on the lower part of each frame (1.0 = whole frame)."""
    count = _animation_states(role)["run"][0]
    masks = []
    for frame in _extract_poses(sheet, count)[:count]:
        alpha = np.asarray(frame)[:, :, 3] > 0
        ys, xs = np.nonzero(alpha)
        top = ys.max() - int((ys.max() - ys.min()) * lower)
        mask = Image.fromarray(alpha[top:ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8) * 255).resize((32, 16))
        masks.append(np.asarray(mask) > 127)
    return float(np.mean([1 - (a & b).sum() / max(1, (a | b).sum()) for a, b in zip(masks, masks[1:] + masks[:1])]))


def pack_character_states(sheets, role="hero"):
    states = _animation_states(role)
    missing = set(states) - set(sheets)
    if missing:
        raise ValueError(f"Missing {role} animation sheets: {', '.join(sorted(missing))}.")
    poses = {}
    for state, (count, _, _) in states.items():
        extracted = _extract_poses(sheets[state], count)
        if state == "defeat":
            poses[state] = extracted[-count:]
        else:
            # A shorter run keeps evenly spaced poses so it still covers the whole stride.
            poses[state] = extracted[::max(1, len(extracted) // count)][:count] if state == "run" else extracted[:count]
    scale = min(56 / max(frame.width for frames in poses.values() for frame in frames),
                58 / max(frame.height for frames in poses.values() for frame in frames))
    atlas = Image.new("RGBA", (sum(value[0] for value in states.values()) * 64, 64))
    metadata = {
        "frame_width": 64, "frame_height": 64, "pivot": [32, 62],
        "body": ({"width": 26, "height": 48, "offset_x": 19, "offset_y": 16} if role == "hero"
                 else {"width": 32, "height": 38, "offset_x": 16, "offset_y": 26}),
        "states": {}, "method": "flux2-reference-v1", "review_required": True,
    }
    index = 0
    for state, (_, fps, repeat) in states.items():
        indices = []
        for frame in poses[state]:
            frame = frame.resize((max(1, round(frame.width * scale)), max(1, round(frame.height * scale))), Image.Resampling.NEAREST)
            atlas.alpha_composite(frame, (index * 64 + (64 - frame.width) // 2, 62 - frame.height))
            indices.append(index)
            index += 1
        metadata["states"][state] = {"frames": indices, "fps": fps, "repeat": repeat}
    return atlas, metadata


def validate_state_sheet(image, role, state):
    states = _animation_states(role)
    if state not in states:
        raise ValueError(f"Unsupported {role} animation state: {state}.")
    try:
        _extract_poses(image, states[state][0])
    except ValueError as error:
        raise ValueError(f"{role} {state} animation: {error}") from error


def save_character_previews(atlas, metadata, destination):
    """Save each state as a looping GIF and a labeled body-overlay contact sheet."""
    destination.mkdir(parents=True, exist_ok=True)
    rows = len(metadata["states"])
    contact = Image.new("RGB", (8 * 96, rows * 96), "#172033")
    draw = ImageDraw.Draw(contact)
    body = metadata["body"]
    for row, (state, animation) in enumerate(metadata["states"].items()):
        previews = []
        for column, index in enumerate(animation["frames"]):
            frame = atlas.crop((index * 64, 0, (index + 1) * 64, 64))
            overlay = ImageDraw.Draw(frame)
            overlay.rectangle((body["offset_x"], body["offset_y"], body["offset_x"] + body["width"] - 1, body["offset_y"] + body["height"] - 1), outline="#70e9ff")
            preview = Image.new("RGB", (192, 192), "#172033")
            preview.paste(frame.resize((192, 192), Image.Resampling.NEAREST), mask=frame.getchannel("A").resize((192, 192), Image.Resampling.NEAREST))
            previews.append(preview)
            contact.paste(preview.resize((72, 72), Image.Resampling.NEAREST), (column * 96 + 12, row * 96 + 20))
        draw.text((4, row * 96 + 3), state, fill="white")
        previews[0].save(destination / f"{state}.gif", save_all=True, append_images=previews[1:], duration=round(1000 / animation["fps"]), loop=0)
    contact.save(destination / "contact.png")


def _reduce(image, size, colors=24):
    return image.convert("RGB").resize(size, Image.Resampling.BOX).quantize(colors).convert("RGBA")


def isolate_subject(image):
    """Crop a generated object from its plain background; reject subjects cut off by the frame."""
    pixels, _ = _remove_border_background(image)
    ys, xs = np.nonzero(pixels[:, :, 3])
    if not len(xs):
        raise ValueError("Generated object is empty; regenerate it.")
    height, width = pixels.shape[:2]
    if xs.min() == 0 or ys.min() == 0 or xs.max() == width - 1 or ys.max() == height - 1:
        raise ValueError("Generated object touches the image border; regenerate it.")
    return Image.fromarray(pixels).crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


def base_width(subject):
    """Widest solid run along the subject's bottom rows, as a fraction of its width.

    Feet leave gaps there; a patch of ground or a drop shadow under the character does not."""
    alpha = np.asarray(subject.convert("RGBA"))[:, :, 3] > 0
    bottom = alpha[-max(2, alpha.shape[0] // 30):].any(0)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], bottom.astype(np.int8), [0]))))
    return float((edges[1::2] - edges[::2]).max(initial=0) / alpha.shape[1])


def face_sprite(image, size=96):
    """A storyteller bust on a transparent square; unlike isolate_subject, the shoulders may run off the bottom edge."""
    subject = Image.fromarray(_remove_border_background(image)[0])
    box = subject.getbbox()
    if box is None:
        raise ValueError("Generated face is empty; regenerate it.")
    return fit_sprite(subject.crop(box), size, size)


def fit_sprite(subject, width, height):
    """Scale an isolated subject into a bottom-anchored transparent canvas with hard pixel edges."""
    scale = min((width - 2) / subject.width, (height - 2) / subject.height)
    size = (max(1, round(subject.width * scale)), max(1, round(subject.height * scale)))
    pixels = np.asarray(subject.convert("RGBA")).astype(np.float32)
    pixels[:, :, :3] *= pixels[:, :, 3:] / 255
    resample = Image.Resampling.BOX if scale < 1 else Image.Resampling.NEAREST
    small = np.asarray(Image.fromarray(pixels.round().astype(np.uint8)).resize(size, resample)).astype(np.float32)
    alpha = small[:, :, 3:]
    small[:, :, :3] = np.clip(small[:, :, :3] * 255 / np.maximum(alpha, 1), 0, 255)
    small[:, :, 3] = np.where(alpha[:, :, 0] >= 128, 255, 0)
    canvas = Image.new("RGBA", (width, height))
    canvas.alpha_composite(Image.fromarray(small.astype(np.uint8)), ((width - size[0]) // 2, height - size[1]))
    return canvas


def build_tile(image, fill=False):
    """A 32x32 terrain tile; ground tiles add a second 32x32 fill tile from the lower texture."""
    tile = _reduce(image, (32, 32))
    if not fill:
        return tile
    lower = _reduce(image.crop((0, image.height // 2, image.width, image.height)), (32, 16))
    ground = Image.new("RGBA", (32, 64))
    ground.paste(tile, (0, 0))
    ground.paste(lower, (0, 32))
    ground.paste(lower, (0, 48))
    return ground


def seamless_background(image, vertical=False):
    """Mirror a scene so horizontal parallax, or a shooter's vertical scroll, repeats without a seam."""
    image = image.convert("RGB")
    if vertical:
        tall = Image.new("RGB", (image.width, image.height * 2))
        tall.paste(image, (0, 0))
        tall.paste(image.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, image.height))
        return tall
    wide = Image.new("RGB", (image.width * 2, image.height))
    wide.paste(image, (0, 0))
    wide.paste(image.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (image.width, 0))
    return wide


def build_tileset(ground, platform, brick, reward, hazard):
    """Frames: ground top, ground fill, platform, brick, reward, used reward, hazard."""
    used = Image.fromarray((np.asarray(reward.convert("LA").convert("RGBA")) * np.array([0.55, 0.55, 0.6, 1])).astype(np.uint8))
    sheet = Image.new("RGBA", (7 * 32, 32))
    for index, frame in enumerate((ground.crop((0, 0, 32, 32)), ground.crop((0, 32, 32, 64)), platform, brick, reward, used, hazard)):
        sheet.alpha_composite(frame, (index * 32, 0))
    return sheet


def build_items(collectible, *items):
    """Frames: four collectible spin frames, then each item in order (see backend.ITEM_FRAMES)."""
    sheet = Image.new("RGBA", ((4 + len(items)) * 32, 32))
    box = collectible.getbbox() or (0, 0, 32, 32)
    subject = collectible.crop(box)
    for index, squash in enumerate((1, 0.6, 0.2, 0.6)):
        frame = subject.resize((max(1, round(subject.width * squash)), subject.height), Image.Resampling.NEAREST)
        if index == 3:
            frame = frame.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        sheet.alpha_composite(frame, (index * 32 + (32 - frame.width) // 2, box[1]))
    for index, frame in enumerate(items, 4):
        sheet.alpha_composite(frame, (index * 32, 0))
    return sheet
