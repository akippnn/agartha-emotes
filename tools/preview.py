#!/usr/bin/env python3
"""Draws emotes as a Minecraft figure. Usage: preview.py OUT.png FRAMES EMOTE.json [EMOTE.json --apart BLOCKS]"""
import json
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from motion import BODY_TO_MODEL, matrix

BOXES = {"head": ((0, 0, 0), (-4, -8, -4, 4, 0, 4), (222, 170, 130)), "chest": ((0, 0, 0), (-4, 0, -2, 4, 12, 2), (60, 150, 160)),
         "rightArm": ((-5, 2, 0), (-3, -2, -2, 1, 10, 2), (200, 120, 90)), "leftArm": ((5, 2, 0), (-1, -2, -2, 3, 10, 2), (90, 130, 210)),
         "rightLeg": ((-1.9, 12, 0), (-2, 0, -2, 2, 12, 2), (150, 70, 70)), "leftLeg": ((1.9, 12, 0), (-2, 0, -2, 2, 12, 2), (70, 80, 150))}


class Emote:
    def __init__(self, path):
        with open(path) as file:
            self.data = json.load(file)["emote"]
        self.tracks = {}
        for move in self.data["moves"]:
            for part, values in move.items():
                if isinstance(values, dict):
                    for name, value in values.items():
                        self.tracks.setdefault((part, name), []).append((move["tick"], value))

    def at(self, tick, part, *names):
        out = []
        for name in names:
            keys = [(0, 0.0)] + self.tracks.get((part, name), [])
            out.append(np.interp(tick, [k[0] for k in keys], [k[1] for k in keys]))
        return np.array(out)

    def boxes(self, tick):
        body = matrix(self.at(tick, "torso", "pitch", "yaw", "roll"))
        move = self.at(tick, "torso", "x", "y", "z") * 16
        for part, (pivot, b, color) in BOXES.items():
            turn = np.eye(3) if part == "chest" else matrix(self.at(tick, part, "pitch", "yaw", "roll"))
            bend = 0 if part in ("chest", "head") else self.at(tick, part, "bend")[0]
            halves = [(b, np.eye(3), 0)]
            if part not in ("chest", "head"):
                middle = (b[1] + b[4]) / 2
                halves = [((b[0], b[1], b[2], b[3], middle, b[5]), np.eye(3), 0), ((b[0], middle, b[2], b[3], b[4], b[5]), matrix(np.array([bend, 0, 0])), middle)]
            for (x0, y0, z0, x1, y1, z1), fold, at in halves:
                corners = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
                corners = (corners - [0, at, 0]) @ fold.T + [0, at, 0]
                corners = corners @ turn.T + pivot
                space = (corners - [0, 24, 0]) @ BODY_TO_MODEL
                yield (space - [0, 12, 0]) @ body.T + [0, 12, 0] + move, color


FACES = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]


def draw(emotes, tick, apart, size=210, angle=28):
    image = Image.new("RGB", (size, size), (238, 240, 243))
    pen = ImageDraw.Draw(image)
    a, tilt = np.radians(180 + angle), np.radians(12)
    look = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    look = np.array([[1, 0, 0], [0, np.cos(tilt), -np.sin(tilt)], [0, np.sin(tilt), np.cos(tilt)]]) @ look
    zoom, faces = size / (52 if len(emotes) == 1 else 60), []

    def flat(p):
        p = p @ look.T
        return np.stack([size / 2 + p[:, 0] * zoom, size * 0.86 - p[:, 1] * zoom, p[:, 2]], 1)

    g = flat(np.array([[-16, 0, -16], [16, 0, -16], [16, 0, 16], [-16, 0, 16]], float))
    pen.polygon([tuple(p[:2]) for p in g], fill=(214, 220, 214))
    for i, emote in enumerate(emotes):
        for corners, color in emote.boxes(tick):
            if len(emotes) == 2:
                corners = corners + [0, 0, apart * 8]
                corners = corners * [-1, 1, -1] if i else corners
            points = flat(corners)
            for k, face in enumerate(FACES):
                q = points[list(face)]
                shade = (0.72, 0.8, 0.86, 0.92, 1.0, 0.78)[k]
                faces.append((q[:, 2].mean(), [tuple(p[:2]) for p in q], tuple(int(c * shade) for c in color)))
    for _, shape, color in sorted(faces, key=lambda f: f[0]):
        pen.polygon(shape, fill=color, outline=tuple(int(c * 0.6) for c in color))
    pen.text((6, 4), f"{tick / 20:.1f} s", fill=(60, 60, 60))
    return image


if __name__ == "__main__":
    apart = float(sys.argv[sys.argv.index("--apart") + 1]) if "--apart" in sys.argv else 0
    files = [a for a in sys.argv[3:] if a.endswith(".json")]
    emotes = [Emote(f) for f in files]
    count, end = int(sys.argv[2]), emotes[0].data["endTick"]
    row = 8
    sheet = Image.new("RGB", (210 * min(row, count), 210 * -(-count // row)), "white")
    for n, tick in enumerate(np.linspace(6, end, count)):
        sheet.paste(draw(emotes, tick, apart), (210 * (n % row), 210 * (n // row)))
    sheet.save(sys.argv[1])
