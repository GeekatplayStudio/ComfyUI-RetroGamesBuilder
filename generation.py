# Geekatplay Studio - Vladimir Chopine - geekatplay.com
from pathlib import Path

import numpy as np
from PIL import Image
import torch

import folder_paths
import nodes as native
from comfy_extras.nodes_ace import EmptyAceStep15LatentAudio, TextEncodeAceStepAudio15
from comfy_extras.nodes_audio import vae_decode_audio
from comfy_extras.nodes_custom_sampler import BasicGuider, KSamplerSelect, RandomNoise, SamplerCustomAdvanced
from comfy_extras.nodes_edit_model import ReferenceLatent
from comfy_extras.nodes_flux import EmptyFlux2LatentImage, Flux2Scheduler
from comfy_extras.nodes_model_advanced import ModelSamplingAuraFlow

from .music import SECONDS


def model_files(config):
    files = {}
    for folder, key in (("diffusion_models", "diffusion_model"), ("text_encoders", "text_encoder"), ("vae", "vae")):
        file = Path(folder_paths.get_full_path_or_raise(folder, config[key])).resolve()
        if not any(file.is_relative_to(Path(root).resolve()) for root in folder_paths.get_folder_paths(folder)):
            raise ValueError(f"Select a model inside a configured ComfyUI {folder} directory.")
        files[folder] = file
    return files


class ImageRenderer:
    """Flux.2 Klein text-to-image, optionally conditioned on a reference image for consistent characters."""

    def __init__(self, config):
        self.steps = config.get("steps", 4)
        self.model = native.UNETLoader().load_unet(config["diffusion_model"], "default")[0]
        self.clip = native.CLIPLoader().load_clip(config["text_encoder"], "flux2")[0]
        self.vae = native.VAELoader().load_vae(config["vae"])[0]

    def render(self, caption, seed, width, height, reference=None):
        positive = native.CLIPTextEncode().encode(self.clip, caption)[0]
        if reference is not None:
            pixels = torch.from_numpy(np.asarray(reference.convert("RGB")).copy().astype(np.float32) / 255)[None]
            positive = ReferenceLatent.execute(positive, native.VAEEncode().encode(self.vae, pixels)[0])[0]
        latent = EmptyFlux2LatentImage.execute(width, height, 1)[0]
        noise = RandomNoise.execute(seed)[0]
        guider = BasicGuider.execute(self.model, positive)[0]
        sampler = KSamplerSelect.execute("euler")[0]
        sigmas = Flux2Scheduler.execute(self.steps, width, height)[0]
        sampled = SamplerCustomAdvanced.execute(noise, guider, sampler, sigmas, latent)[0]
        decoded = native.VAEDecode().decode(self.vae, sampled)[0]
        return Image.fromarray((decoded[0].detach().cpu().numpy().clip(0, 1) * 255).astype(np.uint8))


class MusicRenderer:
    def __init__(self, config):
        self.steps, self.cfg = config.get("music_steps", 40), config.get("music_cfg", 5.0)
        model = native.UNETLoader().load_unet(config["music_model"], "default")[0]
        self.model = ModelSamplingAuraFlow().patch_aura(model, 3.0)[0]
        self.clip = native.DualCLIPLoader().load_clip(*config["music_text_encoders"], "ace")[0]
        self.vae = native.VAELoader().load_vae(config["music_vae"])[0]

    def render(self, track, seed):
        positive = TextEncodeAceStepAudio15.execute(self.clip, track["tags"], "[Instrumental]", seed, track["bpm"], SECONDS, "4", "en",
                                                    track["keyscale"], True, 2.0, 0.85, 0.9, 0, 0.0)[0]
        negative = native.ConditioningZeroOut().zero_out(positive)[0]
        latent = EmptyAceStep15LatentAudio.execute(SECONDS, 1)[0]
        sampled = native.common_ksampler(self.model, seed, self.steps, self.cfg, "euler", "simple", positive, negative, latent)[0]
        audio = vae_decode_audio(self.vae, sampled)
        return audio["waveform"][0].float().cpu().numpy(), audio["sample_rate"]
