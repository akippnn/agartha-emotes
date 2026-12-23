#!/usr/bin/env python3
"""Converts recorded movement to Emotecraft emotes: BVH, ActorX (.psa) and UEFormat (.ueanim with its .uemodel).

Usage: motion.py CLIPS.json RECORDINGS_DIR OUTPUT_DIR [NAME ...]

"loop" in the clip list is [shortest, longest] in seconds to look for a stretch that repeats, or true when the whole file does.

Spaces used here:
  world  the recording: x is the dancer's left, y up, z forward
  body   Emotecraft's whole-body part: x right, y up, z back, in blocks, turning around the hips 0.75 above the ground
  model  Minecraft's limbs: x left, y down, z back, in pixels
Minecraft applies a part's rotation as Rz * Ry * Rx.
"""
import json
import math
import os
import sys
import uuid

import numpy as np

WORLD_TO_BODY = np.diag([-1.0, 1.0, -1.0])
BODY_TO_MODEL = np.diag([-1.0, -1.0, 1.0])
WORLD_TO_MODEL = BODY_TO_MODEL @ WORLD_TO_BODY
TICKS = 20
HIP = 12.0
LIMBS = {
    "rightArm": ("RightArm", "RightForeArm", "RightHand", -1),
    "leftArm": ("LeftArm", "LeftForeArm", "LeftHand", -1),
    "rightLeg": ("RightUpLeg", "RightLeg", "RightFoot", 1),
    "leftLeg": ("LeftUpLeg", "LeftLeg", "LeftFoot", 1),
}


def axis(name, degrees):
    a = np.radians(degrees)
    c, s, o, i = np.cos(a), np.sin(a), np.zeros_like(a), np.ones_like(a)
    rows = {"X": (i, o, o, o, c, -s, o, s, c), "Y": (c, o, s, o, i, o, -s, o, c), "Z": (c, -s, o, s, c, o, o, o, i)}[name]
    return np.stack(rows, -1).reshape(a.shape + (3, 3))


def usual_name(name):
    """The joint name this program uses. Video capture apps and Mixamo have their own for the same joints."""
    plain = name.split(":")[-1].lower().replace("_jnt", "").replace("_", "").replace(" ", "")
    for side, short in (("Left", "l"), ("Right", "r")):
        for start in (side.lower(), short):
            if plain.startswith(start) and plain[len(start):] in SIDE_NAMES:
                return side + SIDE_NAMES[plain[len(start):]]
    return MIDDLE_NAMES.get(plain, name)


SIDE_NAMES = {"arm": "Arm", "upperarm": "Arm", "uparm": "Arm", "forearm": "ForeArm", "lowerarm": "ForeArm", "hand": "Hand", "wrist": "Hand",
              "upleg": "UpLeg", "upperleg": "UpLeg", "thigh": "UpLeg", "leg": "Leg", "lowerleg": "Leg", "shin": "Leg", "calf": "Leg", "knee": "Leg",
              "foot": "Foot", "ankle": "Foot"}
MIDDLE_NAMES = {"hips": "Hips", "hip": "Hips", "pelvis": "Hips", "head": "Head", "spine1": "Spine1", "spine2": "Spine2", "chest": "Chest", "spine": "Spine"}
NEEDED = ["Hips", "Head"] + [side + part for side in ("Left", "Right") for part in ("Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot")]


def read_bvh(path):
    """Returns (frames per second, joint name -> positions, joint name -> rotations), both in world space."""
    joints, stack, channels = [], [], 0
    with open(path) as file:
        for line in file:
            words = line.split()
            if not words:
                continue
            if words[0] in ("ROOT", "JOINT"):
                joints.append({"name": usual_name(" ".join(words[1:])), "parent": stack[-1] if stack else None})
                stack.append(len(joints) - 1)
            elif words[0] == "End":
                stack.append(None)
            elif words[0] == "}":
                stack.pop()
            elif words[0] == "OFFSET" and stack[-1] is not None:
                joints[stack[-1]]["offset"] = np.array([float(w) for w in words[1:4]])
            elif words[0] == "CHANNELS":
                joints[stack[-1]]["channels"] = [(channels + i, w) for i, w in enumerate(words[2:])]
                channels += int(words[1])
            elif words[0] == "Frame":
                step = float(words[2])
                break
        data = np.array([[float(w) for w in line.split()] for line in file if line.strip()])
    positions, rotations = {}, {}
    for joint in joints:
        local = np.broadcast_to(np.eye(3), (len(data), 3, 3))
        move = np.tile(joint["offset"], (len(data), 1))
        for column, channel in joint["channels"]:
            if channel.endswith("rotation"):
                local = local @ axis(channel[0], data[:, column])
            else:
                move[:, "XYZ".index(channel[0])] += data[:, column]
        if joint["parent"] is None:
            positions[joint["name"]], rotations[joint["name"]] = move, local
        else:
            parent = joints[joint["parent"]]["name"]
            positions[joint["name"]] = positions[parent] + (rotations[parent] @ move[..., None])[..., 0]
            rotations[joint["name"]] = rotations[parent] @ local
    missing = [n for n in NEEDED if n not in rotations]
    if missing:
        raise ValueError(f"{path} has no joint for {', '.join(missing)}. It has: {', '.join(rotations)}")
    if "Spine1" not in rotations:
        rotations["Spine1"] = rotations[next((n for n in ("Chest", "Spine2", "Spine") if n in rotations), "Hips")]
    # The first frame of these recordings is the calibration pose.
    return 1 / step, {n: p[1:] for n, p in positions.items()}, {n: r[1:] for n, r in rotations.items()}


def read(path):
    if path.lower().endswith(".bvh"):
        return read_bvh(path)
    from unreal import read_unreal
    return read_unreal(path)


def at(values, frames):
    """The values between frames, so that a recording at 30 frames a second does not stutter at 20."""
    low = np.floor(frames).astype(int)
    high = np.minimum(low + 1, len(values) - 1)
    share = (frames - low).reshape((-1,) + (1,) * (values.ndim - 1))
    return values[low] * (1 - share) + values[high] * share


def orthonormal(m):
    u, _, v = np.linalg.svd(m)
    u[..., -1] *= np.linalg.det(u @ v)[..., None]
    return u @ v


def smooth(values, width):
    """Averages over neighbouring frames, which also removes the marker jitter of the recording."""
    if width < 2:
        return values
    kernel = np.hanning(width + 2)[1:-1]
    kernel /= kernel.sum()
    flat = values.reshape(len(values), -1)
    padded = np.pad(flat, ((width // 2, width - 1 - width // 2), (0, 0)), mode="edge")
    return np.stack([np.convolve(padded[:, i], kernel, "valid") for i in range(flat.shape[1])], 1).reshape(values.shape)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def limb(upper, lower, side):
    """Rotation and bend of a limb from the directions of its two halves in model space.

    The bend axis is unknown while the limb is straight, so the twist is carried over from the frame before and pulled
    to the measured one as the limb bends.
    """
    count = len(upper)
    bends = np.arccos(np.clip((upper * lower).sum(-1), -1, 1))
    frames = np.zeros((count, 3, 3))
    order = np.argsort(-bends)[:1]
    start = int(order[0])

    def solve(i, near):
        y = upper[i]
        z = near[:, 2] - y * (near[:, 2] @ y)
        z = z / max(np.linalg.norm(z), 1e-9)
        across = side * (lower[i] - y * (lower[i] @ y))
        length = np.linalg.norm(across)
        if length > 1e-6:
            weight = np.clip((math.degrees(bends[i]) - 8) / 25, 0, 1) * 0.5
            target = across / length
            angle = math.atan2(np.cross(z, target) @ y, z @ target) * weight
            z = z * math.cos(angle) + np.cross(y, z) * math.sin(angle)
        return np.stack([np.cross(y, z), y, z], 1)

    y = upper[start]
    z = side * (lower[start] - y * (lower[start] @ y))
    if np.linalg.norm(z) < 1e-3:
        z = np.array([0, 0, 1.0]) - y * y[2]
    z = z / np.linalg.norm(z)
    frames[start] = np.stack([np.cross(y, z), y, z], 1)
    for i in range(start + 1, count):
        frames[i] = solve(i, frames[i - 1])
    for i in range(start - 1, -1, -1):
        frames[i] = solve(i, frames[i + 1])
    return frames, side * bends


def euler(matrices):
    """Pitch, yaw and roll without jumps between frames."""
    result = np.zeros((len(matrices), 3))
    last = np.zeros(3)
    for i, m in enumerate(matrices):
        yaw = math.asin(max(-1, min(1, -m[2, 0])))
        if abs(m[2, 0]) > 0.9999:
            side = math.copysign(1, yaw)
            first = np.array([last[0], yaw, side * (last[0] - math.atan2(m[0, 1] * side, m[1, 1]))])
        else:
            first = np.array([math.atan2(m[2, 1], m[2, 2]), yaw, math.atan2(m[1, 0], m[0, 0])])
        second = np.array([first[0] + math.pi, math.pi - first[1], first[2] + math.pi])
        options = [o + 2 * math.pi * np.round((last - o) / (2 * math.pi)) for o in (first, second)]
        last = min(options, key=lambda o: np.abs(o - last).sum())
        result[i] = last
    return result


def matrix(angles):
    p, y, r = (np.degrees(angles[..., i]) for i in range(3))
    return axis("Z", r) @ axis("Y", y) @ axis("X", p)


def feet(body, legs):
    """Height of each foot above the ground in pixels, before the body is moved up or down."""
    heights = []
    for part, x in (("rightLeg", -1.9), ("leftLeg", 1.9)):
        frames, bends = legs[part]
        knee = frames[:, :, 1] * 6
        shin = np.stack([np.zeros_like(bends), np.cos(bends), np.sin(bends)], -1) * 6
        point = np.array([x, 0, 0]) + knee + (frames @ shin[..., None])[..., 0]
        point = (body @ (BODY_TO_MODEL @ point[..., None]))[..., 0]
        heights.append(point[:, 1] + HIP)
    return np.stack(heights, 1)


def retarget(path, begin, end, origin=None):
    """Reads one recording and returns its channels at 20 frames a second.

    origin is (heading, position) of the frame the emote is measured from; by default the dancer's own start.
    """
    rate, positions, rotations = read(path)
    count = len(positions["Hips"])
    last = min(count - 1, end * rate) if end else count - 1
    step = rate / TICKS
    pick = np.minimum(begin * rate + np.arange(int((last - begin * rate) / step + 0.01) + 1) * step, count - 1)
    width = max(1, int(rate / TICKS))
    pos = {name: at(smooth(p, width), pick) for name, p in positions.items()}
    rot = {name: orthonormal(at(smooth(rotations[name], width), pick)) for name in ("Hips", "Spine1", "Head")}

    leg = np.mean([np.linalg.norm(pos[a] - pos[b], axis=1).mean() for a, b in (("RightUpLeg", "RightLeg"), ("RightLeg", "RightFoot"))]) * 2
    scale = HIP / 16 / leg
    if origin is None:
        origin = heading(rot["Hips"][0]), pos["Hips"][0] * [1, 0, 1]
    turn = axis("Y", np.array(-origin[0]))
    trunk = turn @ orthonormal(rot["Hips"] + rot["Spine1"])
    body = WORLD_TO_BODY @ trunk @ WORLD_TO_BODY
    into = np.swapaxes(trunk, 1, 2) @ turn

    parts = {}
    for part, (a, b, c, side) in LIMBS.items():
        upper = (WORLD_TO_MODEL @ into @ unit(pos[b] - pos[a])[..., None])[..., 0]
        lower = (WORLD_TO_MODEL @ into @ unit(pos[c] - pos[b])[..., None])[..., 0]
        parts[part] = limb(upper, lower, side)
    parts["head"] = (WORLD_TO_MODEL @ into @ rot["Head"] @ WORLD_TO_MODEL, None)

    place = ((pos["Hips"] - origin[1]) @ turn.T) @ WORLD_TO_BODY * scale
    toes = np.min([pos[n][:, 1] for n in ("LeftFoot", "RightFoot")], axis=0) * scale
    air = np.maximum(toes - np.percentile(toes, 20), 0)
    place[:, 1] = np.where(air > 0.12, air, 0) - feet(body, parts).min(1) / 16
    return {"body": body, "place": place, "parts": parts, "origin": origin, "scale": scale}


def heading(m):
    return math.degrees(math.atan2(m[0, 2], m[2, 2]))


def cut(motion, start, stop):
    return {"body": motion["body"][start:stop], "place": motion["place"][start:stop],
            "parts": {k: (f[start:stop], None if b is None else b[start:stop]) for k, (f, b) in motion["parts"].items()}}


def find_loop(motion, shortest, longest):
    """The two moments that look most alike with at least the usual amount of movement between them."""
    turns = [motion["body"]] + [f for f, _ in motion["parts"].values()]
    pose = np.concatenate([t.reshape(len(t), -1) for t in turns] + [b[:, None] for _, b in motion["parts"].values() if b is not None], 1)
    speed = np.gradient(pose, axis=0) * 3
    effort = np.concatenate([[0], np.cumsum(np.linalg.norm(speed, axis=1))])
    usual = effort[-1] / len(pose)
    pose = np.concatenate([pose, speed], 1)
    best = (1e9, 0, len(pose) - 1)
    for start in range(len(pose) - int(shortest * TICKS)):
        stops = np.arange(start + int(shortest * TICKS), min(len(pose), start + int(longest * TICKS)))
        gaps = np.linalg.norm(pose[stops] - pose[start], axis=1)
        gaps = gaps + 4 * np.maximum(1.1 - (effort[stops] - effort[start]) / (stops - start) / usual, 0)
        if len(gaps) and gaps.min() < best[0]:
            best = (gaps.min(), start, int(stops[gaps.argmin()]))
    return best


def close_loop(motion, blend):
    """Spreads what differs between the last and the first frame over the last frames, and the walked distance over all."""
    count = len(motion["place"])
    late = np.clip((np.arange(count) - (count - 1 - blend)) / blend, 0, 1)
    late = late * late * (3 - 2 * late)

    def meet(frames):
        return orthonormal(frames * (1 - late[:, None, None]) + (frames[0]) * late[:, None, None])

    even = np.linspace(0, 1, count)[:, None]
    drift = motion["place"][-1] - motion["place"][0]
    place = motion["place"] - drift * even * [1, 0, 1]
    place[:, 1] = place[:, 1] * (1 - late) + place[0, 1] * late
    parts = {k: (meet(f), None if b is None else b * (1 - late) + b[0] * late) for k, (f, b) in motion["parts"].items()}
    return {"body": meet(motion["body"]), "place": place, "parts": parts}


def face_forward(motion):
    """Turns a dance towards the player's front and centres it on the player."""
    turn = axis("Y", np.array(-heading(motion["body"][0])))
    place = motion["place"] - motion["place"].mean(0) * [1, 0, 1]
    return dict(motion, body=turn @ motion["body"], place=place @ turn.T)


def thin(values, tolerance):
    """Indices of the keys that are needed to stay within the tolerance with straight lines between them."""
    keep, todo = {0, len(values) - 1}, [(0, len(values) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        line = np.interp(np.arange(a, b + 1), [a, b], [values[a], values[b]])
        gap = np.abs(values[a:b + 1] - line)
        worst = int(gap.argmax())
        if gap[worst] > tolerance:
            keep.add(a + worst)
            todo += [(a, a + worst), (a + worst, b)]
    return sorted(keep)


def channels(motion):
    result = {("torso", n): v for n, v in zip(("pitch", "yaw", "roll"), euler(motion["body"]).T)}
    result.update({("torso", n): v for n, v in zip("xyz", motion["place"].T)})
    for part, (frames, bends) in motion["parts"].items():
        result.update({(part, n): v for n, v in zip(("pitch", "yaw", "roll"), euler(frames).T)})
        if bends is not None:
            result[(part, "bend")] = bends
    return result


def fidelity(motion, tracks, keys):
    """How far the arms and legs of the written emote point away from the recording, in degrees: usual and worst."""
    ticks = np.arange(len(motion["place"]))

    def played(part, name):
        used = keys[(part, name)]
        return np.interp(ticks, used, tracks[(part, name)][used])

    def points(body, frames, bends):
        shin = np.stack([np.zeros_like(bends), np.cos(bends), np.sin(bends)], -1)[..., None]
        whole = body @ BODY_TO_MODEL @ frames
        return np.concatenate([whole[:, :, 1], (whole @ shin)[..., 0]])

    body = matrix(np.stack([played("torso", n) for n in ("pitch", "yaw", "roll")], -1))
    errors = []
    for part in LIMBS:
        frames, bends = motion["parts"][part]
        turned = matrix(np.stack([played(part, n) for n in ("pitch", "yaw", "roll")], -1))
        dots = (points(motion["body"], frames, bends) * points(body, turned, played(part, "bend"))).sum(-1)
        errors.append(np.degrees(np.arccos(np.clip(dots, -1, 1))))
    errors = np.concatenate(errors)
    return float(np.median(errors)), float(errors.max())


def write(motion, clip, folder, loop, lead=6):
    """Writes the emote file. The first 'lead' ticks go from standing to the first frame."""
    moves, tracks, keys = [], channels(motion), {}
    count = len(motion["place"])
    for (part, name), values in tracks.items():
        keys[(part, name)] = thin(values, 0.006 if name in "xyz" else math.radians(1.2))
        for i in keys[(part, name)]:
            moves.append({"tick": lead + i, "easing": "LINEAR", "turn": 0, part: {name: round(float(values[i]), 4)}})
    moves.sort(key=lambda m: m["tick"])
    end = lead + count - 1
    data = {"name": clip["name"], "author": clip.get("author", "Agartha"), "description": clip.get("description", ""),
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, "agartha-emote:" + clip["name"])),
            "emote": {"isLoop": "true" if loop else "false", "returnTick": lead if loop else 0, "beginTick": 0, "endTick": end,
                      "stopTick": end + (1 if loop else 8), "degrees": False, "moves": moves}}
    slug = "".join(c if c.isalnum() else "_" for c in clip["name"].lower())
    path = os.path.join(folder, "agartha_" + slug + ".json")
    with open(path, "w") as file:
        json.dump(data, file, separators=(",", ":"))
    return path, len(moves), fidelity(motion, tracks, keys)


def convert(clip, source, folder):
    """Converts one entry of the clip list. A clip with two files is a pair recorded together, and both keep their places."""
    files = clip["files"]
    begin, end = clip.get("from", 0), clip.get("to", 0)
    motions = [retarget(os.path.join(source, f), begin, end) for f in files]
    if len(files) == 2:
        motions, distance = pair(files, source, begin, end)
    if "loop" in clip:
        if clip["loop"] is True:
            gap, start, stop, blend = 0, 0, len(motions[0]["place"]) - 1, 2
        else:
            (gap, start, stop), blend = find_loop(motions[0], *clip["loop"]), 8
        motions = [close_loop(cut(m, start, stop + 1), clip.get("blend", blend)) for m in motions]
        if len(files) == 1:
            motions = [face_forward(motions[0])]
        print(f"  loop {start / TICKS:.1f}-{stop / TICKS:.1f} s, gap {gap:.2f}")
    for index, motion in enumerate(motions):
        named = dict(clip, name=clip["name"] + ("" if len(files) == 1 else " " + "AB"[index]))
        path, keys, (usual, worst) = write(motion, named, folder, "loop" in clip)
        print(f"{named['name']}: {len(motion['place']) / TICKS:.1f} s, {keys} keys, {os.path.getsize(path) // 1024} KB, limbs off by {usual:.1f}, at most {worst:.1f} degrees")
    if len(files) == 2:
        print(f"  stand {distance:.2f} blocks apart")


def pair(files, source, begin, end):
    """Measures both dancers from the point between them, so that placing the players face to face restores the recording."""
    starts = []
    for f in files:
        rate, positions, _ = read(os.path.join(source, f))
        starts.append(positions["Hips"][int(begin * rate)] * [1, 0, 1])
    motions = []
    for i, f in enumerate(files):
        away = starts[1 - i] - starts[i]
        motions.append(retarget(os.path.join(source, f), begin, end, (math.degrees(math.atan2(away[0], away[2])), starts[i])))
    return motions, float(np.linalg.norm(starts[0] - starts[1])) * motions[0]["scale"]


if __name__ == "__main__":
    with open(sys.argv[1]) as clips:
        wanted = [c for c in json.load(clips) if len(sys.argv) < 5 or c["name"] in sys.argv[4:]]
    os.makedirs(sys.argv[3], exist_ok=True)
    for entry in wanted:
        convert(entry, sys.argv[2], sys.argv[3])
