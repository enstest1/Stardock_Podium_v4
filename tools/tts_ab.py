"""Listening files for EXP-TTS.

1. The same episode excerpt (intro + first scenes, fully mixed) voiced by
   Kokoro and by XTTS v2 (XTTS clones each Kokoro voice from a 12 s reference).
2. One A/B reel of the benchmark lines: spoken label, Kokoro, label, XTTS.

Usage: python tools/tts_ab.py [episode_id] [--until "Scene 3"]
Writes experiments/tts/<date>/listen/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episode_id", nargs="?", default="ep_cb2f5351")
    ap.add_argument("--until", default="Scene 3")
    args = ap.parse_args()
    import soundfile as sf
    import audio_dialin
    import audio_mix
    from audio_timeline import build_timeline
    from tts_engine import get_kokoro_engine, get_xtts_engine

    date = dt.date.today().isoformat()
    bench = ROOT / "experiments" / "tts" / date
    out = bench / "listen"
    out.mkdir(parents=True, exist_ok=True)
    kok, xtts = get_kokoro_engine(), get_xtts_engine()
    from tts_benchmark import REF_TEXT

    script, line_audio, resolve, intro, outro = audio_dialin._episode_inputs(args.episode_id)
    tl_k = build_timeline(script, line_audio, resolve, intro=intro, outro=outro)
    end = next(c["start"] for c in tl_k["chapters"] if c["title"] == args.until)
    wanted = {c.get("line_id") for c in tl_k["clips"]
              if c["bus"] == "dialogue" and c.get("line_id") and c["start"] < end}

    # XTTS version of every spoken line in the window
    tmp = Path(tempfile.mkdtemp(prefix="xtts_lines_"))
    refs = {}
    meta_dir = ROOT / "episodes" / args.episode_id / "audio" / "lines"
    text_of = {l.get("line_id"): l["content"] for s in script["scenes"] for l in s["lines"]}
    line_x = dict(line_audio)
    try:
        for lid in sorted(wanted):
            meta = json.loads((meta_dir / f"{lid}.json").read_text(encoding="utf-8"))
            v = meta["voice"]
            if v not in refs:
                refs[v] = str(tmp / f"ref_{len(refs)}.wav")
                kok.synth(text=REF_TEXT, speaker_wav=v, language="en", output_path=refs[v])
            p = tmp / f"{lid}.wav"
            text = text_of[lid].replace('"', "").replace("...", "…").strip()
            xtts.synth(text=text, speaker_wav=refs[v], language="en", output_path=str(p))
            line_x[lid] = {**line_audio[lid], "path": str(p), "duration": sf.info(str(p)).duration}
            print("xtts", lid[:8], flush=True)
        # the show intro narration is shared by both versions (it is not a script line)
        tl_x = build_timeline(script, line_x, resolve, intro=intro, outro=outro)
        end_x = next(c["start"] for c in tl_x["chapters"] if c["title"] == args.until)
        for name, tl, e in (("episode_opening_KOKORO", tl_k, end), ("episode_opening_XTTS", tl_x, end_x)):
            audio_dialin._render_excerpt(audio_dialin.crop(tl, 0.0, e), out / f"{name}.mp3",
                                         "balanced", -16.0, name)
            print("wrote", name, round(e, 1), "s", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # A/B reel from the benchmark clips
    res = json.loads((bench / "results.json").read_text(encoding="utf-8"))
    sr = 24000
    lab = {}
    for word, say in (("k", "Kokoro."), ("x", "X T T S.")):
        p = out / f"_label_{word}.wav"
        kok.synth(text=say, speaker_wav="bm_lewis", language="en", output_path=str(p))
        lab[word] = p
    import librosa

    def ld(p):
        y, _ = librosa.load(str(p), sr=sr, mono=True)
        return y / max(1e-6, float(np.sqrt(np.mean(y ** 2)))) * 0.08

    gap = lambda s: np.zeros(int(sr * s), dtype=np.float32)
    parts = []
    for r in [r for r in res["rows"] if r["engine"] == "kokoro"]:
        xf = bench / r["file"].replace("kokoro_", "xtts_", 1)
        if not xf.exists():
            continue
        parts += [ld(lab["k"]) * 0.6, gap(0.3), ld(bench / r["file"]), gap(0.7),
                  ld(lab["x"]) * 0.6, gap(0.3), ld(xf), gap(1.6)]
    wav = out / "_ab.wav"
    sf.write(wav, np.clip(np.concatenate(parts), -1, 1), sr)
    audio_mix.master(str(wav), str(out / "AB_reel_kokoro_then_xtts.mp3"), target=-16.0)
    for p in list(lab.values()) + [wav]:
        p.unlink(missing_ok=True)
    print("done", out)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    main()
