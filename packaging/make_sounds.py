"""Generates the UI sounds in kumocam/assets/sounds (plain Python, no samples).

Run from anywhere:  python packaging/make_sounds.py
Edit the note lists below to change the tunes.
"""

import array
import math
import os
import wave

RATE = 44100
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "kumocam", "assets", "sounds")
C4, E4, G4, C5, E5, G5, B5, C6 = (261.63, 329.63, 392.0, 523.25, 659.26,
                                  783.99, 987.77, 1046.5)

# name -> (peak volume, [(start s, length s, frequency, level), ...])
SOUNDS = {
    # Import / conversion finished: four-note fanfare, last one as a chord.
    "fanfare": (0.42, [(0.00, 0.13, G4, 1.0), (0.12, 0.13, C5, 1.0),
                       (0.24, 0.13, E5, 1.0), (0.38, 0.85, G5, 1.0),
                       (0.38, 0.85, E5, 0.5), (0.38, 0.85, C5, 0.5)]),
    "connect": (0.34, [(0.00, 0.12, E5, 1.0), (0.11, 0.40, B5, 1.0)]),
    "scan":    (0.26, [(0.00, 0.07, G5, 1.0), (0.07, 0.22, C6, 1.0)]),
    "error":   (0.36, [(0.00, 0.17, E4, 1.0), (0.17, 0.45, C4, 1.0)]),
    "click":   (0.10, [(0.00, 0.022, 1900.0, 1.0)]),
}


def tone(freq: float, t: float, length: float) -> float:
    """Soft square with a fast attack and a plucked decay."""
    phase = 2 * math.pi * freq * t
    body = math.sin(phase) + 0.30 * math.sin(3 * phase) + 0.12 * math.sin(5 * phase)
    attack = min(1.0, t / 0.004)
    release = min(1.0, (length - t) / 0.02) if length > 0.03 else 1 - t / length
    return body * attack * max(0.0, release) * math.exp(-3.2 * t / length)


def render(notes) -> list:
    total = max(start + length for start, length, _, _ in notes) + 0.02
    out = [0.0] * int(total * RATE)
    for start, length, freq, level in notes:
        first = int(start * RATE)
        for n in range(int(length * RATE)):
            out[first + n] += level * tone(freq, n / RATE, length)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, (volume, notes) in SOUNDS.items():
        samples = render(notes)
        gain = volume * 32767 / max(abs(s) for s in samples)
        data = array.array("h", (int(s * gain) for s in samples))
        with wave.open(os.path.join(OUT, f"{name}.wav"), "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(RATE)
            fh.writeframes(data.tobytes())
        print(f"{name}.wav  {len(samples) / RATE:.2f}s")


if __name__ == "__main__":
    main()
