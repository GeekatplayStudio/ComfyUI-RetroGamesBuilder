# Geekatplay Studio - Vladimir Chopine - geekatplay.com
import importlib.util
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw


spec = importlib.util.spec_from_file_location("retro_art", Path(__file__).parents[1] / "art.py")
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)


def sheet(height=44, background="white"):
    image = Image.new("RGB", (256, 128), background)
    draw = ImageDraw.Draw(image)
    for index in range(8):
        x, y = index % 4 * 64, index // 4 * 64
        draw.rectangle((x + 20, y + 55 - height, x + 43, y + 55), fill=(40 + index * 15, 30, 90))
    return image


class PoseExtractionTests(unittest.TestCase):
    def test_backgrounds_mirror_into_a_seamless_loop_in_the_scroll_direction(self):
        image = Image.new("RGB", (4, 6))
        image.putpixel((0, 0), (255, 0, 0))
        tall = art.seamless_background(image, vertical=True)
        self.assertEqual((tall.size, tall.getpixel((0, 11)), tall.getpixel((0, 0))), ((4, 12), (255, 0, 0), (255, 0, 0)))
        wide = art.seamless_background(image)
        self.assertEqual((wide.size, wide.getpixel((7, 0))), ((8, 6), (255, 0, 0)))

    def test_frame_order_and_boundary_transparency(self):
        frames = art._extract_poses(sheet(), 8)
        self.assertEqual([frame.getpixel((10, 20))[:3] for frame in frames], [(40 + index * 15, 30, 90) for index in range(8)])

    def test_empty_and_insufficient_sheets_are_reported(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            art._extract_poses(Image.new("RGB", (256, 128), "white"), 8)
        image = Image.new("RGB", (384, 80), (134, 134, 134))
        draw = ImageDraw.Draw(image)
        for index in range(6):
            draw.rectangle((index * 64 + 16, 12, index * 64 + 48, 65), fill=(40, 20, 80))
        with self.assertRaisesRegex(ValueError, "only 6 complete separated poses"):
            art._extract_poses(image, 8)

    def test_faint_ground_shadow_does_not_seal_opaque_matte_between_legs(self):
        image = Image.new("RGB", (256, 128), "white")
        draw = ImageDraw.Draw(image)
        for index in range(8):
            x, y = index % 4 * 64, index // 4 * 64
            draw.rectangle((x + 18, y + 49, x + 46, y + 52), fill=(220, 220, 220))
            draw.rectangle((x + 20, y + 10, x + 44, y + 22), fill=(40, 30, 90))
            draw.rectangle((x + 20, y + 20, x + 26, y + 50), fill=(40, 30, 90))
            draw.rectangle((x + 38, y + 20, x + 44, y + 50), fill=(40, 30, 90))
        frame = art._extract_poses(image, 8)[0]
        self.assertEqual(frame.getpixel((12, frame.height - 3))[3], 0)

    def test_ground_drawn_under_airborne_poses_is_not_a_pose(self):
        image = sheet(30)
        draw = ImageDraw.Draw(image)
        for index in range(8):
            x, y = index % 4 * 64, index // 4 * 64
            draw.rectangle((x + 8, y + 58, x + 56, y + 61), fill=(60, 160, 40))
        frames = art._extract_poses(image, 8)
        self.assertEqual([frame.getpixel((10, 10))[:3] for frame in frames], [(40 + index * 15, 30, 90) for index in range(8)])


class ReferenceAnimationTests(unittest.TestCase):
    def test_state_atlas_uses_shared_scale_and_required_frame_counts(self):
        sheets = {state: sheet(24 if state == "hurt" else 44) for state in art.state_prompts("hero")}
        atlas, metadata = art.pack_character_states(sheets)
        self.assertEqual(atlas.size, (26 * 64, 64))
        self.assertEqual({key: len(value["frames"]) for key, value in metadata["states"].items()},
                         {"idle": 4, "run": 8, "jump": 2, "fall": 2, "hurt": 2, "defeat": 4, "attack": 4})
        bounds = {}
        for state, animation in metadata["states"].items():
            index = animation["frames"][0]
            bounds[state] = atlas.crop((index * 64, 0, (index + 1) * 64, 64)).getbbox()
            self.assertEqual(bounds[state][3], 62)
        self.assertLess(bounds["hurt"][3] - bounds["hurt"][1], bounds["run"][3] - bounds["run"][1])

    def test_enemy_and_guardian_states_and_motion_prompt(self):
        self.assertEqual(list(art.state_prompts("enemy", "flapping wings")), ["run", "defeat"])
        self.assertIn("flapping wings", art.state_prompts("enemy", "flapping wings")["run"])
        self.assertEqual(list(art.state_prompts("guardian", "stomping")), ["idle", "run", "attack", "hurt", "defeat"])

    def test_missing_state_and_insufficient_poses_are_reported(self):
        with self.assertRaisesRegex(ValueError, "Missing hero animation sheets"):
            art.pack_character_states({"run": sheet()})
        with self.assertRaisesRegex(ValueError, "hero jump animation:.*empty"):
            art.validate_state_sheet(Image.new("RGB", (256, 128), "white"), "hero", "jump")
        self.assertIsNone(art.validate_state_sheet(sheet(), "hero", "run"))

    def test_run_guide_strides_while_copied_poses_are_rejected(self):
        character = Image.new("RGBA", (120, 160))
        draw = ImageDraw.Draw(character)
        draw.ellipse((10, 0, 110, 110), fill=(140, 60, 220, 255), outline=(0, 0, 0, 255), width=4)
        draw.rectangle((30, 100, 50, 150), fill=(120, 50, 200, 255))
        draw.rectangle((70, 100, 90, 150), fill=(120, 50, 200, 255))
        draw.rectangle((25, 145, 55, 159), fill=(240, 110, 10, 255))
        draw.rectangle((65, 145, 95, 159), fill=(240, 110, 10, 255))
        guide = art.run_cycle_guide(character)
        self.assertEqual(guide.size, (1024, 512))
        self.assertEqual(len(art._extract_poses(guide, 8)), 8)
        self.assertGreater(art.run_motion(guide, "hero"), art.RUN_MOTION)
        copies = Image.new("RGB", (1024, 512), "white")
        for index in range(8):
            copies.paste(character.resize((60, 80)), (index % 4 * 256 + 98, index // 4 * 256 + 150), character.resize((60, 80)))
        self.assertLess(art.run_motion(copies, "hero"), art.RUN_MOTION)
        bounce = art._extract_poses(art.squash_cycle(copies, "enemy"), 8)
        self.assertGreater(max(frame.height for frame in bounce) - min(frame.height for frame in bounce), 10)
        sheets = {state: sheet() for state in ("run", "defeat")}
        _, metadata = art.pack_character_states(sheets, "enemy")
        self.assertEqual(len(metadata["states"]["run"]["frames"]), 4)

    def test_ground_under_a_character_is_measured_but_separate_feet_are_not(self):
        character = Image.new("RGB", (300, 300), "white")
        draw = ImageDraw.Draw(character)
        draw.ellipse((90, 40, 210, 200), fill=(140, 60, 220))
        draw.rectangle((110, 190, 130, 250), fill=(120, 50, 200))
        draw.rectangle((170, 190, 190, 250), fill=(120, 50, 200))
        self.assertLess(art.base_width(art.isolate_subject(character)), 0.6)
        draw.rectangle((60, 245, 240, 256), fill=(60, 160, 40))
        self.assertGreater(art.base_width(art.isolate_subject(character)), 0.9)

    def test_state_previews_have_body_overlay(self):
        atlas, metadata = art.pack_character_states({state: sheet() for state in art.state_prompts("enemy", "walking")}, "enemy")
        with tempfile.TemporaryDirectory() as directory:
            art.save_character_previews(atlas, metadata, Path(directory))
            self.assertTrue((Path(directory) / "contact.png").is_file())
            with Image.open(Path(directory) / "run.gif") as preview:
                self.assertGreater(preview.n_frames, 1)


class EnvironmentArtTests(unittest.TestCase):
    @staticmethod
    def item(box=(100, 120, 400, 420)):
        image = Image.new("RGB", (512, 512), "white")
        ImageDraw.Draw(image).ellipse(box, fill=(230, 180, 30), outline=(40, 20, 0), width=12)
        return image

    def test_isolated_sprite_is_bottom_anchored_with_hard_alpha_and_no_white_fringe(self):
        sprite = art.fit_sprite(art.isolate_subject(self.item()), 32, 32)
        self.assertEqual(sprite.size, (32, 32))
        pixels = np.asarray(sprite)
        self.assertEqual(set(np.unique(pixels[:, :, 3])), {0, 255})
        self.assertEqual(sprite.getbbox()[3], 32)
        self.assertFalse(((pixels[:, :, 3] == 255) & (pixels[:, :, :3].min(axis=2) > 200)).any())

    def test_storyteller_bust_may_run_off_the_bottom_edge(self):
        bust = Image.new("RGB", (512, 512), "white")
        draw = ImageDraw.Draw(bust)
        draw.ellipse((160, 60, 352, 300), fill=(230, 180, 140), outline=(40, 20, 0), width=8)
        draw.rectangle((110, 290, 402, 511), fill=(60, 90, 200))
        face = art.face_sprite(bust)
        self.assertEqual(face.size, (96, 96))
        self.assertEqual(face.getbbox()[3], 96)
        self.assertEqual(face.getpixel((2, 2))[3], 0)
        with self.assertRaisesRegex(ValueError, "empty"):
            art.face_sprite(Image.new("RGB", (512, 512), "white"))

    def test_empty_or_cut_off_objects_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            art.isolate_subject(Image.new("RGB", (512, 512), "white"))
        with self.assertRaisesRegex(ValueError, "border"):
            art.isolate_subject(self.item((-50, 120, 300, 420)))

    def test_tiles_tileset_and_items_layout(self):
        texture = Image.new("RGB", (512, 512), (90, 160, 60))
        ImageDraw.Draw(texture).rectangle((0, 256, 511, 511), fill=(120, 80, 40))
        ground = art.build_tile(texture, True)
        self.assertEqual(ground.size, (32, 64))
        self.assertEqual(ground.getpixel((5, 5))[:3], (90, 160, 60))
        self.assertEqual(ground.getpixel((5, 40))[:3], (120, 80, 40))
        plain = art.build_tile(texture)
        tileset = art.build_tileset(ground, plain, plain, plain, Image.new("RGBA", (32, 32)))
        self.assertEqual(tileset.size, (224, 32))
        self.assertLess(sum(tileset.getpixel((5 * 32 + 5, 5))[:3]), sum(tileset.getpixel((4 * 32 + 5, 5))[:3]))
        coin = art.fit_sprite(art.isolate_subject(self.item()), 32, 32)
        items = art.build_items(coin, coin, coin, coin)
        self.assertEqual(items.size, (224, 32))
        widths = [items.crop((index * 32, 0, index * 32 + 32, 32)).getbbox() for index in range(4)]
        self.assertGreater(widths[0][2] - widths[0][0], widths[2][2] - widths[2][0])

    def test_background_repeats_without_a_seam(self):
        image = Image.new("RGB", (64, 32))
        ImageDraw.Draw(image).rectangle((0, 0, 20, 31), fill="red")
        wide = art.seamless_background(image)
        self.assertEqual(wide.size, (128, 32))
        self.assertEqual(wide.getpixel((0, 5)), wide.getpixel((127, 5)))
        self.assertEqual(wide.getpixel((63, 5)), wide.getpixel((64, 5)))


if __name__ == "__main__":
    unittest.main()
