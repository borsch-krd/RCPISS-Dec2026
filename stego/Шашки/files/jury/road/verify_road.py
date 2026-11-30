"""Audit the actual encoded pictures, not the animation or metadata event times.

Python 3.10+, Pillow, NumPy, ffmpeg and ffprobe. Pass an MP4 and --out report.json.
Keep road-fixture.json and road-glyphs.npz next to this script.
"""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image


def video_signature(movie, ffmpeg, ffprobe):
    data = json.loads(subprocess.check_output([
        ffprobe, "-v", "error", "-select_streams", "v:0", "-show_packets", "-show_entries",
        "stream=codec_name,width,height,avg_frame_rate,time_base:packet=pts,duration", "-of", "json", str(movie),
    ]))
    stream = data["streams"][0]
    time_base = Fraction(stream["time_base"])
    timings = sorted((time_base * int(p["pts"]), time_base * int(p["duration"])) for p in data["packets"])
    time_bytes = "".join(f"{start},{length}\n" for start, length in timings).encode("ascii")
    video_hash = subprocess.check_output([
        ffmpeg, "-nostdin", "-v", "error", "-i", str(movie), "-map", "0:v:0", "-c", "copy",
        "-f", "hash", "-hash", "sha256", "pipe:1",
    ], text=True).strip().split("=")[-1]
    return dict(codec=stream["codec_name"], width=stream["width"], height=stream["height"],
                fps=stream["avg_frame_rate"], frames=len(timings), compressed_video_sha256=video_hash,
                frame_timing_sha256=hashlib.sha256(time_bytes).hexdigest())


def normalized(image):
    values = np.asarray(image, dtype=np.float64)
    values -= values.mean()
    return values / max(.001, np.linalg.norm(values))


def classify_plate(gray, polygon, glyphs):
    corners = tuple(v for index in (0, 3, 2, 1) for v in polygon[index])
    plate = Image.fromarray(gray).transform((420, 92), Image.Transform.QUAD, corners, Image.Resampling.BICUBIC)
    digits, margins = [], []
    for j, x in enumerate((71, 128, 185, 242, 314, 369)):
        cell = plate.crop((x-25, 4, x+25, 88)).resize((28, 44), Image.Resampling.LANCZOS)
        versions = [normalized(cell.transform((28, 44), Image.Transform.AFFINE, (1, 0, dx, 0, 1, dy),
                                              Image.Resampling.BILINEAR)) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        scores = (np.stack(versions).reshape(9, -1) @ glyphs[int(j>=4)].T).max(axis=0)
        ranking = np.argsort(scores)
        digits.append(str(ranking[-1]))
        margins.append(round(float(scores[ranking[-1]] - scores[ranking[-2]]), 4))
    return "".join(digits), min(margins)


def lamp_value(gray, center):
    x, y = (round(c) for c in center)
    h, w = gray.shape
    if x < 2 or y < 2 or x >= w-2 or y >= h-2:
        return None
    return round(float(gray[y-2:y+3, x-2:x+3].mean()), 2)


def lit_interval(samples, require_both):
    measurements = np.array([[np.nan if v is None else v for v in row["lamp_luma"]] for row in samples])
    # Per-lamp dark floor and plateau; the first three samples precede the pulse.
    dark = np.nanmedian(measurements[:3], axis=0)
    plateau = np.nanpercentile(measurements, 90, axis=0)
    if (plateau-dark).min() < 65:
        raise ValueError("Headlights lack an independently measurable pulse")
    active = measurements > (dark+plateau)/2
    state = active.all(axis=1) if require_both else active.any(axis=1)
    indices = np.flatnonzero(state)
    if len(indices) < 7 or not np.all(np.diff(indices) == 1) or indices[0] == 0 or indices[-1] == len(samples)-1:
        raise ValueError("Pulse is ambiguous or not bracketed by unlit frames")
    return (samples[int(indices[0])]["frame"], samples[int(indices[-1])]["frame"])


def sector(mid, scene_index, shot_seconds, fps):
    return int(((mid - scene_index*shot_seconds*fps)*2 / fps) + .5) % (2*shot_seconds)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("movie", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args()
    here = Path(__file__).resolve().parent
    ref = json.loads((here/"road-fixture.json").read_text(encoding="utf-8"))
    templates = np.load(here/"road-glyphs.npz")["glyphs"]
    glyphs = np.array([[normalized(v).ravel() for v in bank] for bank in templates])
    signature = video_signature(args.movie, args.ffmpeg, args.ffprobe)
    if signature != ref["video"]:
        raise ValueError(f"Encoded video or frame timings changed: {signature}")
    width, height = signature["width"], signature["height"]
    episodes = ref["episodes"]
    targets = sorted(row["frame"] for ep in episodes for row in ep["samples"])
    select = "select=" + "+".join(f"eq(n\\,{n})" for n in targets)
    cmd = [args.ffmpeg, "-v", "error", "-nostdin", "-threads", "3", "-i", str(args.movie), "-an",
           "-vf", select, "-fps_mode", "vfr", "-threads", "1", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"]
    report = dict(video=signature, episodes=[])
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        for idx, ep in enumerate(episodes):
            samples = []
            for row in ep["samples"]:
                block = proc.stdout.read(width * height)
                if len(block) != width * height:
                    raise RuntimeError("Unexpected end of decoded frames")
                gray = np.frombuffer(block, np.uint8).reshape(height, width)
                samples.append(dict(frame=row["frame"], lamp_luma=[lamp_value(gray, p) for p in row["lamps"]],
                                    gray=gray, plates=row["plates"]))
            interval = lit_interval(samples, True)
            any_interval = lit_interval(samples, False)
            mid = sum(interval)/2
            any_mid = sum(any_interval)/2
            exp = ep["beam_frame"]
            reference_sector = sector(exp, idx, ref["shot_seconds"], ref["fps"])
            measured_sector = sector(mid, idx, ref["shot_seconds"], ref["fps"])
            if measured_sector != reference_sector or sector(any_mid, idx, ref["shot_seconds"], ref["fps"]) != reference_sector:
                raise ValueError(f"Sector disagreement in episode {idx+1}")
            centers = sorted({exp, int(mid+.5)})
            checks = []
            for row in samples:
                if not any(abs(row["frame"]-c) <= 3 for c in centers):
                    continue
                for plate in row["plates"]:
                    read, margin = classify_plate(row["gray"], plate["polygon"], glyphs)
                    if read != plate["plate"]:
                        raise ValueError(f"Unreadable registration in episode {idx+1}, frame {row['frame']}: {read}")
                    checks.append(dict(frame=row["frame"], id=plate["id"], digits=read, minimum_margin=margin))
            for c in centers:
                if sum(abs(v["frame"]-c) <= 3 for v in checks) != 14:
                    raise ValueError("Incomplete plus/minus three frame check")
            report["episodes"].append(dict(episode=idx+1, both_lit_frames=interval, any_lit_frames=any_interval,
                flash_center_absolute_seconds=round(mid/ref["fps"], 6),
                flash_center_local_seconds=round(mid/ref["fps"]-idx*ref["shot_seconds"], 6),
                measured_sector=measured_sector, nominal_sector=reference_sector, nominal_frame=exp,
                selected_plate=ep["selected_plate"], other_plate=ep["other_plate"],
                lamp_log=[dict(frame=s["frame"],luma=s["lamp_luma"]) for s in samples],
                plate_reads=checks))
        if proc.stdout.read(1) or proc.wait():
            raise ValueError("Invalid decoded frame count")
    report["all_six_sectors_match"] = True
    report["plate_reads_at_nominal_window"] = 84
    report["plate_reads_at_measured_window"] = 84
    report["video_stream_and_timing_unchanged"] = True
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print("PASS: identical video and timestamps; six measured sectors; 84/84 plate readings in both seven-frame tests.")


if __name__ == "__main__":
    main()
