# Geekatplay Studio - Vladimir Chopine - geekatplay.com
"""Game soundtrack: one ACE-Step 1.5 instrumental per title, world, guardian fight and ending, made seamless for looping."""
from pathlib import Path
import tempfile

import av
import numpy as np


MOODS = {"platformer": "cheerful upbeat platform adventure", "dungeon": "mysterious dark fantasy dungeon adventure",
         "shooter": "fast high-energy arcade shoot-em-up action"}
# Each world gets its own instrumentation, tempo and key so no two levels sound alike.
STYLES = (("bright chiptune synth lead, punchy drums, bouncy bass", 132, "C major"),
          ("pizzicato strings, marimba, light percussion", 116, "G major"),
          ("retro synthwave arpeggios, gated drums", 124, "A minor"),
          ("folk flute, acoustic guitar, hand drums", 108, "D major"),
          ("electric guitar riffs, rock drums", 140, "E minor"),
          ("music box, glockenspiel, soft pads", 96, "F major"),
          ("brass section, timpani, marching snare", 120, "Bb major"),
          ("harpsichord, cello, ticking percussion", 104, "D minor"),
          ("funky slap bass, clavinet, breakbeat", 112, "E major"),
          ("choir pads, organ, slow heavy drums", 88, "C minor"))
SECONDS = 75


def music_tracks(spec, genre):
    mood = MOODS[genre]

    def track(name, subject, style, bpm, key):
        return {"id": name, "bpm": bpm, "keyscale": key,
                "tags": f"instrumental video game music, {subject}, {mood}, {style}, catchy memorable looping melody, no vocals"}

    tracks = [track("title", f"main title theme for {spec['title']}", "heroic orchestral fanfare with retro synths", 120, "C major")]
    for index, world in enumerate(spec["worlds"][:spec["level_count"]]):
        tracks.append(track(f"w{index}", f"level theme for {world['name']}, {world['description']}", *STYLES[index % len(STYLES)]))
    tracks.append(track("guardian", "intense boss battle", "driving drums, aggressive bass, dramatic strings", 150, "E minor"))
    tracks.append(track("ending", "triumphant ending and credits theme", "warm orchestral strings and bells", 96, "F major"))
    return tracks


def seamless_loop(waveform, rate, overlap=2.0):
    """Drop the outro, crossfade the tail into the head so the loop point is continuous, and level the volume."""
    waveform = waveform[:, :-int(rate * 3)]
    count = int(rate * overlap)
    fade = np.linspace(0, 1, count, dtype=np.float32)
    loop = waveform[:, :-count].copy()
    loop[:, :count] = waveform[:, :count] * fade + waveform[:, -count:] * (1 - fade)
    rms, peak = float(np.sqrt(np.mean(loop ** 2))), float(np.abs(loop).max())
    return loop * min(0.18 / max(rms, 1e-6), 0.95 / max(peak, 1e-6))


def save_mp3(waveform, rate, path):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.stem}.", suffix=".mp3", delete=False) as file:
        temporary = Path(file.name)
    container = av.open(str(temporary), mode="w", format="mp3")
    stream = container.add_stream("libmp3lame", rate=rate, layout="stereo" if waveform.shape[0] == 2 else "mono")
    stream.bit_rate = 160000
    frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(waveform.T.reshape(1, -1), dtype=np.float32), format="flt",
                                       layout=stream.layout.name)
    frame.sample_rate = rate
    container.mux(stream.encode(frame))
    container.mux(stream.encode(None))
    container.close()
    temporary.replace(path)
