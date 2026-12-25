"""Regenerate the seven example maps in a NEW directory (NumPy + Pillow)."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
tex = parser.parse_args().output
tex.mkdir(parents=True, exist_ok=False)
seed = np.random.default_rng(2024)


def noise(s=0, t=None):
    a = seed.standard_normal((N, N))
    if s:
        y = np.fft.fftfreq(N)[:, None]
        x = np.fft.rfftfreq(N)[None, :]
        a = np.fft.irfft2(np.fft.rfft2(a) * np.exp(-19.74 * ((s * y) ** 2 + ((t or s) * x) ** 2)))
    return (a - a.mean()) / a.std()


def save(name, a):
    Image.fromarray(np.clip(np.rint(a), 0, 255).astype("uint8")).save(tex / ("T_" + name + ".png"))


def normals(name, z):
    x, y = [(np.roll(z, 1, k) - np.roll(z, -1, k)) * 0.5 for k in (1, 0)]
    v = np.stack([x, y, np.ones_like(x)], 2)
    save(name + "_N", 127.5 + 127.5 * v / np.linalg.norm(v, axis=2, keepdims=True))


N = 512
normals("coat", 0.022 * noise(0.9) + 0.018 * noise(2.7) + 0.007 * noise())
normals("paint", 0.055 * noise(0.8) + 0.055 * noise(2.1) + 0.038 * noise(5))
stripes = noise(0.52, 36)
normals("brushed", 0.036 * stripes + 0.023 * noise(0.48, 7))
save("brushed_R", 255 * (0.30 + 0.041 * stripes + 0.018 * noise(0.42, 6)))
N = 1024
u = np.minimum(np.arange(N) + 0.5, N - np.arange(N) - 0.5)
dist = np.minimum(u[:, None], u[None, :]) * 0.8 / N * 1000
seam = np.clip(2.0 - dist, 0, 1)
grain = noise(0.75)
fibers = noise(2.5)
fleck = np.clip(np.abs(grain) - 1.6, 0, 1) * np.sign(grain)
delta = 1.9 * noise(12) + 1.8 * fibers + 2 * grain + 12 * fleck + noise(55)
save("floor_BC", np.array([198, 182, 159])[None, None, :] + (delta - 93 * seam)[:, :, None])
save("floor_R", 255 * (0.55 + 0.14 * seam + 0.015 * fibers + 0.02 * noise(20) + 0.022 * grain))
normals("floor", 0.013 * grain + 0.019 * fibers - 0.35 * np.exp(-((dist / 1.35) ** 2)))
