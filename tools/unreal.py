#!/usr/bin/env python3
"""Reads Unreal animations: ActorX (.psa) and UEFormat (.ueanim).

A .psa holds its own skeleton. A .ueanim has none, so the .uemodel of the character must lie beside it: NAME.uemodel,
or the only .uemodel in the folder.

Programs disagree on which way ActorX files turn and mirror. Instead of trusting one of them, the rest pose is built in
every way, and the one that gives a symmetric, upright body is used for the animation as well.
"""
import gzip
import os
import struct

import numpy as np

BONES = {
    "Hips": ("pelvis",), "Spine1": ("spine_03", "spine_02", "spine_01"), "Head": ("head",),
    "LeftArm": ("upperarm_l",), "LeftForeArm": ("lowerarm_l",), "LeftHand": ("hand_l",),
    "RightArm": ("upperarm_r",), "RightForeArm": ("lowerarm_r",), "RightHand": ("hand_r",),
    "LeftUpLeg": ("thigh_l",), "LeftLeg": ("calf_l",), "LeftFoot": ("foot_l",),
    "RightUpLeg": ("thigh_r",), "RightLeg": ("calf_r",), "RightFoot": ("foot_r",),
}


def matrices(q):
    x, y, z, w = np.moveaxis(q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-9), -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                     2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                     2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(q.shape[:-1] + (3, 3))


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, layout):
        values = struct.unpack_from("<" + layout, self.data, self.at)
        self.at += struct.calcsize("<" + layout)
        return values if len(values) > 1 else values[0]

    def text(self):
        size = self.take("i")
        if size < 0 or self.at + size > len(self.data):
            raise ValueError("damaged file: a text runs past the end")
        self.at += size
        return self.data[self.at - size:self.at].decode("utf-8", "replace")

    def attributes(self):
        result = {}
        for _ in range(self.take("i")):
            name, size = self.text(), self.take("i")
            result[name] = Reader(self.data[self.at:self.at + size])
            self.at += size
        return result


def ueformat(path, kind):
    with open(path, "rb") as file:
        reader = Reader(file.read())
    if reader.data[:8] != b"UEFORMAT":
        raise ValueError(f"{path} is not a UEFormat file")
    reader.at = 8
    found, version = reader.text(), reader.take("B")
    reader.text(), reader.text()
    if found != kind:
        raise ValueError(f"{path} is a {found}, not a {kind}")
    if reader.take("B"):
        method, _, size = reader.text(), reader.take("i"), reader.take("i")
        body = reader.data[reader.at:reader.at + size]
        if method == "GZIP":
            body = gzip.decompress(body)
        elif method == "ZSTD":
            try:
                from compression.zstd import decompress
            except ImportError:
                from zstandard import decompress
            body = decompress(body)
        else:
            raise ValueError(f"{path}: unknown compression {method}")
        reader = Reader(body)
    try:
        attributes = reader.attributes()
        if len(attributes) > 32:
            raise ValueError
    except (struct.error, ValueError):
        raise ValueError(f"{path} has the older layout of version {version}. Export it again with a current program, or as .psa.") from None
    return attributes


def read_uemodel(path):
    bones = ueformat(path, "UEMODEL")["SKELETON"].attributes()["BONES"]
    names, parents, places, turns = [], [], [], []
    for _ in range(bones.take("i")):
        names.append(bones.text().lower())
        parents.append(bones.take("i"))
        places.append(bones.take("3f"))
        turns.append(bones.take("4f"))
        bones.take("3f")
    return names, parents, np.array(places), np.array(turns)


def beside(path):
    folder, stem = os.path.dirname(path) or ".", os.path.splitext(path)[0]
    if os.path.exists(stem + ".uemodel"):
        return stem + ".uemodel"
    models = [f for f in os.listdir(folder) if f.lower().endswith(".uemodel")]
    if len(models) != 1:
        raise ValueError(f"{path} needs the .uemodel of its character beside it")
    return os.path.join(folder, models[0])


def spread(keys, count, rest):
    """Fills the frames between keys. Quaternions are flipped first so that they never take the long way round."""
    if not keys:
        return np.tile(rest, (count, 1))
    frames, values = np.array([k[0] for k in keys]), np.array([k[1:] for k in keys], float)
    if values.shape[1] == 4:
        for i in range(1, len(values)):
            if values[i] @ values[i - 1] < 0:
                values[i] = -values[i]
    return np.stack([np.interp(np.arange(count), frames, v) for v in values.T], 1)


def read_ueanim(path):
    names, parents, places, turns = read_uemodel(beside(path))
    data = ueformat(path, "UEANIM")
    count, rate = data["METADATA"].take("if")
    data["METADATA"].text()
    if data["METADATA"].take("B"):
        raise ValueError(f"{path} is an additive animation, which only makes sense on top of another one")
    moves = np.tile(places[None], (count, 1, 1))
    spins = np.tile(turns[None], (count, 1, 1))
    tracks = data["TRACKS"]
    for _ in range(tracks.take("i")):
        name = tracks.text().lower()
        position = [tracks.take("i3f") for _ in range(tracks.take("i"))]
        rotation = [tracks.take("i4f") for _ in range(tracks.take("i"))]
        for _ in range(tracks.take("i")):
            tracks.take("i3f")
        if name in names:
            bone = names.index(name)
            moves[:, bone] = spread(position, count, places[bone])
            spins[:, bone] = spread(rotation, count, turns[bone])
    return rate, names, parents, places, turns, moves, spins


def read_psa(path):
    with open(path, "rb") as file:
        data = file.read()
    chunks, at = {}, 0
    while at + 32 <= len(data):
        name, _, size, count = struct.unpack_from("<20siii", data, at)
        at += 32
        chunks[name.split(b"\0")[0].decode("ascii", "replace")] = (size, count, data[at:at + size * count])
        at += size * count
    if not {"BONENAMES", "ANIMINFO", "ANIMKEYS"} <= chunks.keys():
        raise ValueError(f"{path} is not an ActorX animation")
    names, parents, places, turns = [], [], [], []
    size, bones, block = chunks["BONENAMES"]
    for i in range(bones):
        name, _, _, parent, *rest = struct.unpack_from("<64sIii11f", block, i * size)
        names.append(name.split(b"\0")[0].decode("latin-1").strip().lower())
        parents.append(parent if i else -1)
        turns.append(rest[:4])
        places.append(rest[4:7])
    size, sequences, block = chunks["ANIMINFO"]
    if sequences != 1:
        raise ValueError(f"{path} holds {sequences} animations; export them one by one")
    rate, _, first, frames = struct.unpack_from("<fiii", block, 128 + 24)
    size, _, block = chunks["ANIMKEYS"]
    keys = np.frombuffer(block, "<f4").reshape(-1, size // 4)[first * bones:(first + frames) * bones].reshape(frames, bones, -1)
    return rate, names, parents, np.array(places), np.array(turns), keys[..., :3].astype(float), keys[..., 3:7].astype(float)


def pose(parents, places, turns):
    """Places and rotations of all bones in the space of the character. The first axis is time."""
    local = matrices(turns)
    where, spin = np.zeros_like(places), np.zeros_like(local)
    for bone, parent in enumerate(parents):
        if parent < 0:
            where[:, bone], spin[:, bone] = places[:, bone], local[:, bone]
        else:
            where[:, bone] = where[:, parent] + (spin[:, parent] @ places[:, bone, :, None])[..., 0]
            spin[:, bone] = spin[:, parent] @ local[:, bone]
    return where, spin


def turned(turns, way):
    """ActorX files may hold the inverse turn for the root (1), for all other bones (2), or for both (3)."""
    result = turns.copy()
    if way & 1:
        result[..., 0, 3] *= -1
    if way & 2:
        result[..., 1:, 3] *= -1
    return result


def axes(rest, bone):
    """Rows that turn the file's space into left, up and forward, and how far the rest pose is from a symmetric upright body."""
    def nearest(v):
        row = np.zeros(3)
        row[np.abs(v).argmax()] = np.sign(v[np.abs(v).argmax()])
        return row

    left = nearest(rest[bone["LeftUpLeg"]] - rest[bone["RightUpLeg"]])
    up = nearest(rest[bone["Head"]] - (rest[bone["LeftFoot"]] + rest[bone["RightFoot"]]) / 2)
    if left @ up:
        return None, np.inf
    basis = np.stack([left, up, np.zeros(3)])
    height = np.linalg.norm(rest[bone["Head"]] - rest[bone["LeftFoot"]])
    middle = rest[bone["Hips"]]
    wrong = 0
    for name in bone:
        if name.startswith("Left"):
            a, b = basis @ (rest[bone[name]] - middle), basis @ (rest[bone["Right" + name[4:]]] - middle)
            wrong += np.abs(a * [-1, 1, 1] - b).sum() + max(0, -a[0])
    side = np.abs(basis[0] + basis[1]) < 0.5
    wrong += np.abs((rest[bone["Head"]] - middle)[side]).sum() + max(0, -(basis @ (rest[bone["LeftLeg"]] - rest[bone["LeftFoot"]]))[1])
    return basis, wrong / height


def read_unreal(path):
    """Returns what motion.read_bvh does, with turns measured from the rest pose."""
    actorx = path.lower().endswith(".psa")
    rate, names, parents, places, turns, moves, spins = (read_psa if actorx else read_ueanim)(path)
    bone = {}
    for name, options in BONES.items():
        found = [o for o in options if o in names]
        if not found:
            raise ValueError(f"{path} has no bone called {options[0]}; only characters with Unreal's usual bone names work")
        bone[name] = names.index(found[0])
    best = min(range(4 if actorx else 1), key=lambda way: axes(pose(parents, places[None], turned(turns, way)[None])[0][0], bone)[1])
    rest, upright = (v[0] for v in pose(parents, places[None], turned(turns, best)[None]))
    basis, wrong = axes(rest, bone)
    if wrong > 0.6:
        raise ValueError(f"{path}: cannot make sense of the rest pose")
    # Toes point forward; without a toe bone, knees lie in front of the straight line through the leg.
    toe = names.index("ball_l") if "ball_l" in names else None
    ahead = rest[toe] - rest[bone["LeftFoot"]] if toe is not None else rest[bone["LeftLeg"]] - (rest[bone["LeftUpLeg"]] + rest[bone["LeftFoot"]]) / 2
    depth = np.abs(basis[0] + basis[1]) < 0.5
    basis[2] = depth * np.sign(ahead)
    # Limbs keep the length of the skeleton; only the root and the hips really move.
    fixed = np.tile(places[None], (len(moves), 1, 1))
    for i in (0, bone["Hips"]):
        fixed[:, i] = moves[:, i]
    where, spin = pose(parents, fixed, turned(spins, best))
    positions = {name: where[:, i] @ basis.T for name, i in bone.items()}
    rotations = {name: basis @ spin[:, i] @ upright[i].T @ basis.T for name, i in bone.items()}
    return rate, positions, rotations
