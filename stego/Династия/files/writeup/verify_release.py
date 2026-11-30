"""Recover the two signatures from the release MP4. Requires NumPy and FFmpeg.

    python verify_release.py Династия.mp4 --image proof.png

The RGB/video geometry and pilot times describe the player interface. Sound
frequencies, tone levels, visual columns and final letters come from the MP4.
"""

import argparse
import subprocess
from pathlib import Path

import numpy as np


FPS = 30
SAMPLE_RATE = 32_000
FIRST = range(30, 156, 3)
SECOND = range(267, 375, 3)
PILOTS = range(222, 264, 6)
WIDTH, HEIGHT = 740, 600


def rgb_columns(ffmpeg, video):
    """Read a middle frame per symbol and the middle of each longer pilot."""
    frames = sorted(
        [n + 1 for n in FIRST] + [n + 1 for n in SECOND] + [n + 3 for n in PILOTS]
    )
    select = "+".join(f"eq(n,{n})" for n in frames)
    command = [
        ffmpeg, "-v", "error", "-i", str(video), "-map", "0:v:0",
        "-vf", f"select='{select}',crop={WIDTH}:{HEIGHT}:20:370",
        "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]
    result = {}
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        try:
            for n in frames:
                data = proc.stdout.read(WIDTH * HEIGHT * 3)
                if len(data) != WIDTH * HEIGHT * 3:
                    raise ValueError(f"Video ended before sample frame {n}")
                pixels = np.frombuffer(data, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)
                r, g = pixels[:, :, :2].astype(np.int16).transpose(2, 0, 1)
                ys, xs = np.where(g - r > 80)
                if not len(xs) or np.ptp(xs) > 20 or np.ptp(ys) > 7:
                    raise ValueError(f"Could not localize the mint marker in frame {n}")
                x = int(np.median(xs))
                glint_y = round((int(ys.min()) + int(ys.max())) / 2)
                rows = glint_y - 50 + 7 + 6 * np.arange(7)
                result[n] = np.median(r[rows, x - 2:x + 3], axis=1) > 155
        except BaseException:
            proc.kill()
            raise
        if proc.wait() != 0:
            raise RuntimeError("FFmpeg failed while decoding video")
    return result


def read_stereo(ffmpeg, video):
    raw = subprocess.check_output([
        ffmpeg, "-v", "error", "-i", str(video), "-map", "0:a:0", "-ac", "2",
        "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1",
    ])
    signal = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    # Some decoders flush a few padded samples from the final AAC packet.
    if abs(len(signal) - 15 * SAMPLE_RATE) > 1024:
        raise ValueError("Expected approximately 15 seconds of stereo audio")
    return (signal[:, 0] - signal[:, 1]) / 2, signal.mean(axis=1)


def spectrum(signal, center, duration):
    """Window the central part of each tick to avoid fades at its boundaries."""
    size = round(duration * SAMPLE_RATE)
    start = round(center * SAMPLE_RATE) - size // 2
    window = np.hanning(size)
    bins = np.fft.rfft(signal[start:start + size] * window, n=SAMPLE_RATE)
    return 2 * np.abs(bins) / window.sum()  # One FFT bin per hertz.


def audio_columns(ffmpeg, video, pictures):
    side, mid = read_stereo(ffmpeg, video)
    centers = [(n + 3) / FPS for n in PILOTS]
    pilot_side = np.array([spectrum(side, t, 0.12) for t in centers])
    pilot_mid = np.array([spectrum(mid, t, 0.12) for t in centers])
    background = np.median(pilot_side, axis=0)
    frequency_by_row = np.zeros(7, dtype=int)
    on_reference = np.zeros(7)
    off_reference = np.zeros(7)

    for i, frame in enumerate(PILOTS):
        (row,) = np.flatnonzero(pictures[frame + 3])
        if frequency_by_row[row]:
            raise ValueError("Two calibration flashes light up the same lamp")
        # A pilot is strong in the stereo difference relative to both the sum
        # and the other six pilots. The lower bound rejects the song's bass.
        side_level = pilot_side[i]
        floor = 0.0005 + background + pilot_mid[i]
        score = side_level * side_level / floor
        freq = int(1500 + np.argmax(score[1500:12_000]))
        frequency_by_row[row] = freq
        on_reference[row] = side_level[freq]
        off_reference[row] = np.median(np.delete(pilot_side[:, freq], i))

    if min(np.diff(np.sort(frequency_by_row))) < 100:
        raise ValueError(f"Pilot frequencies not distinct: {frequency_by_row}")
    levels = np.array([
        spectrum(side, (n + 1.5) / FPS, 0.064)[frequency_by_row] for n in SECOND
    ])
    thresholds = off_reference + 0.45 * (on_reference - off_reference)
    recovered = levels > thresholds
    print("Audio reading per visual row, top to bottom (peak amplitudes):")
    print(" row    Hz    pilot off    pilot on    data off max    threshold    data on min")
    for row, freq in enumerate(frequency_by_row):
        is_on = recovered[:, row]
        if not is_on.any() or is_on.all():
            raise ValueError(f"Missing one of the two audio states for row {row + 1}")
        off_max = levels[~is_on, row].max()
        on_min = levels[is_on, row].min()
        print(f"{row+1:4} {freq:5} {off_reference[row]:12.5f} {on_reference[row]:11.5f}"
              f" {off_max:15.5f} {thresholds[row]:12.5f} {on_min:14.5f}")
    return recovered


def letters(columns):
    """Return the 7x(6n-1) bitmap, retaining one empty column between letters."""
    if columns[5::6].any():
        raise ValueError("A separator column is lit: check timing or thresholds")
    return columns[:-1].T


def save_proof(ffmpeg, target, bitmaps):
    # Render only cells recovered from the file. Small ticks at left label
    # the two passes without imposing any expected text on the recovered bits.
    pitch = 19
    top, left = 38, 80
    width = left + max(bitmap.shape[1] for bitmap in bitmaps) * pitch + 38
    height = 2 * top + 15 * pitch + 22
    image = np.full((height, width, 3), [22, 23, 29], dtype=np.uint8)
    for i, bitmap in enumerate(bitmaps):
        y0 = top + i * (8 * pitch + 20)
        for bar in range(i + 1):
            image[y0 + 55:y0 + 73, 24 + 7 * bar:27 + 7 * bar] = [156, 202, 195]
        for row, column in np.ndindex(bitmap.shape):
            y = y0 + row * pitch
            x = left + column * pitch
            image[y:y + pitch - 2, x:x + pitch - 2] = (
                [242, 236, 221] if bitmap[row, column] else [47, 45, 54]
            )
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}", "-i", "pipe:0", "-frames:v", "1", "-c:v", "png",
        "-update", "1", str(target),
    ], input=image.tobytes(), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--image", type=Path, help="Optional proof PNG")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Path to the FFmpeg executable")
    args = parser.parse_args()
    pictures = rgb_columns(args.ffmpeg, args.video)
    first = np.array([pictures[n + 1] for n in FIRST])
    encrypted = np.array([pictures[n + 1] for n in SECOND])
    audio = audio_columns(args.ffmpeg, args.video, pictures)
    if encrypted[5::6].any() or audio[5::6].any():
        raise ValueError("One channel has nonzero separators")
    bitmaps = [letters(first), letters(encrypted ^ audio)]
    for name, bitmap in zip(("I", "II"), bitmaps):
        print(name)
        for row in bitmap:
            print("".join("##" if bit else "  " for bit in row))
    if args.image:
        save_proof(args.ffmpeg, args.image, bitmaps)


if __name__ == "__main__":
    main()
