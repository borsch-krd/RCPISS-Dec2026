"""Hide the start of a flag in water noise and dial its four-digit suffix."""

import argparse
import re
from math import gcd
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import signal
from scipy.io import wavfile


RATE = 24000
FFT_SIZE = 1024
HOP = 128


def load_voice(path):
    rate, samples = wavfile.read(path)
    if samples.dtype == np.uint8:
        voice = (samples.astype(float) - 128) / 128
    elif np.issubdtype(samples.dtype, np.signedinteger):
        voice = samples.astype(float) / -float(np.iinfo(samples.dtype).min)
    else:
        voice = samples.astype(float)
    if voice.ndim == 2:
        voice = voice.mean(axis=1)
    if rate != RATE:
        factor = gcd(rate, RATE)
        voice = signal.resample_poly(voice, RATE // factor, rate // factor)
    peak = np.max(np.abs(voice))
    if not np.isfinite(peak) or peak == 0:
        raise ValueError("The voice recording is empty or invalid.")
    active = np.flatnonzero(np.abs(voice) > peak * 0.007)
    start = max(0, active[0] - RATE // 8)
    end = min(len(voice), active[-1] + RATE // 8)
    return voice[start:end] * (0.77 / peak)


def letter_mask(text, font_path, width, height):
    font = ImageFont.truetype(font_path, 110)
    left, top, right, bottom = font.getbbox(text)
    mask = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(mask).text((-left, -top), text, font=font, fill=255)
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)
    # Image rows count down. Frequency bins count up.
    return np.flipud(np.asarray(mask, dtype=float)) / 255


def running_water(text, font_path):
    rng = np.random.default_rng(4659)
    duration = max(8.5, 1.3 + 0.4 * len(text))
    count = round(duration * RATE)
    t = np.arange(count) / RATE
    noise = rng.normal(size=count)
    # A steady spray and a lower, irregular splash inside the basin.
    spray = signal.sosfilt(signal.butter(2, [600, 8400], fs=RATE,
                                         btype="bandpass", output="sos"), noise)
    basin = signal.sosfilt(signal.butter(2, [180, 1200], fs=RATE,
                                         btype="bandpass", output="sos"), noise)
    ripple_times = np.arange(0, duration + 0.12, 0.12)
    ripple = np.interp(t, ripple_times, rng.uniform(0.55, 1.25, len(ripple_times)))
    stream = spray * 0.6 + basin * ripple * 0.95
    freq, sec, spectrum = signal.stft(stream, RATE, nperseg=FFT_SIZE,
                                      noverlap=FFT_SIZE - HOP)
    rows = np.flatnonzero((freq >= 1050) & (freq <= 5200))
    cols = np.flatnonzero((sec >= 0.62) & (sec <= duration - 0.62))
    mask = letter_mask(text, font_path, len(cols), len(rows))
    spectrum[np.ix_(rows, cols)] *= 10 ** (-52 * mask / 20)
    _, water = signal.istft(spectrum, RATE, nperseg=FFT_SIZE,
                            noverlap=FFT_SIZE - HOP)
    fade = np.minimum(np.clip(t / 0.26, 0, 1), np.clip((duration - t) / 0.24, 0, 1))
    water = water[:count] * fade * (0.9 + 0.1 * ripple)
    return water * (0.055 / np.sqrt(np.mean(water ** 2)))


def dial_digits(digits):
    keypad = "123456789*0#"
    row_hz = (697, 770, 852, 941)
    column_hz = (1209, 1336, 1477)
    t = np.arange(round(0.23 * RATE)) / RATE
    edge = round(0.008 * RATE)
    ramp = np.sin(np.linspace(0, np.pi / 2, edge)) ** 2
    envelope = np.ones_like(t)
    envelope[:edge], envelope[-edge:] = ramp, ramp[::-1]
    gap = np.zeros(round(0.15 * RATE))
    presses = []
    for digit in digits:
        row, column = divmod(keypad.index(digit), 3)
        low = np.sin(2 * np.pi * row_hz[row] * t)
        high = np.sin(2 * np.pi * column_hz[column] * t)
        presses.extend((0.11 * (low + high) * envelope, gap))
    return np.concatenate(presses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("voice", type=Path, help="Spoken voice as a WAV file")
    parser.add_argument("output", type=Path, help="New WAV file to create")
    parser.add_argument("--ending", type=Path, default=Path(__file__).with_name("ending.wav"),
                        help="Room dialogue caught after the fourth key")
    parser.add_argument("--flag", default="RCPISS{Gryaznulka_6280}")
    parser.add_argument("--font", default="consolab.ttf", help="Bold TrueType font")
    args = parser.parse_args()
    parts = re.fullmatch(r"([^{}\s]+\{[^{}\s]+_)([0-9]{4})\}", args.flag)
    if parts is None:
        parser.error("Use PREFIX{name_1234} with exactly four decimal digits.")
    water_text, digits = parts.groups()
    voice = load_voice(args.voice)
    ending = 0.8 * load_voice(args.ending)
    water = running_water(water_text, args.font)
    pause = np.zeros(RATE // 7)
    phone_pause = np.zeros(round(0.35 * RATE))
    keys = dial_digits(digits)
    after_dial_pause = np.zeros(round(0.28 * RATE))
    recording = np.concatenate((voice, pause, water, phone_pause, keys, after_dial_pause, ending))
    with args.output.open("xb") as output:
        wavfile.write(output, RATE, np.rint(recording.clip(-1, 1) * 32767).astype("<i2"))
    print(f"Water starts at {(len(voice) + len(pause)) / RATE:.2f} s")
    print(f"First key at {(len(voice) + len(pause) + len(water) + len(phone_pause)) / RATE:.2f} s")
    print(f"Recording duration: {len(recording) / RATE:.2f} s")


if __name__ == "__main__":
    main()
