"""Writes a made-up dance in every format and checks that all of them become the same movement.

Run: python3 -m unittest discover tests
"""
import gzip
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import motion
import unreal

# name, name in BVH, parent, offset from the parent in the rest pose: left, up, forward in centimetres
BONES = [("root", "Root", -1, (0, 0, 0)), ("pelvis", "Hips", 0, (0, 95, 0)), ("spine_03", "Spine1", 1, (0, 30, 0)), ("head", "Head", 2, (0, 30, 2)),
         ("upperarm_l", "LeftArm", 2, (18, 15, 0)), ("lowerarm_l", "LeftForeArm", 4, (20, -20, 0)), ("hand_l", "LeftHand", 5, (17, -17, 3)),
         ("upperarm_r", "RightArm", 2, (-18, 15, 0)), ("lowerarm_r", "RightForeArm", 7, (-20, -20, 0)), ("hand_r", "RightHand", 8, (-17, -17, 3)),
         ("thigh_l", "LeftUpLeg", 1, (9, -5, 0)), ("calf_l", "LeftLeg", 10, (2, -42, 1)), ("foot_l", "LeftFoot", 11, (1, -40, -3)), ("ball_l", "LeftToe", 12, (0, -6, 14)),
         ("thigh_r", "RightUpLeg", 1, (-9, -5, 0)), ("calf_r", "RightLeg", 14, (-2, -42, 1)), ("foot_r", "RightFoot", 15, (-1, -40, -3)), ("ball_r", "RightToe", 16, (0, -6, 14))]
FRAMES, RATE = 61, 30
SWAP = np.array([[1.0, 0, 0], [0, 0, 1], [0, 1, 0]])  # left, up, forward -> Unreal's left, forward, up


def dance():
    """Angles in degrees around Z, Y and X for every bone and frame, and the way of the hips."""
    time = np.linspace(0, 2 * np.pi, FRAMES)[:, None, None]
    random = np.random.default_rng(4)
    angles = random.uniform(5, 28, (1, len(BONES), 3)) * np.sin(time * random.integers(1, 3, (1, len(BONES), 3)) + random.uniform(0, 6, (1, len(BONES), 3)))
    angles[:, 0] = 0
    way = np.stack([20 * np.sin(time[:, 0, 0]), 4 * np.cos(2 * time[:, 0, 0]), 10 * np.sin(2 * time[:, 0, 0])], 1)
    return angles, way


def quaternion(m):
    """x, y, z, w of rotation matrices, through the axis with the largest part."""
    result = np.zeros(m.shape[:-2] + (4,))
    for index in np.ndindex(m.shape[:-2]):
        r = m[index]
        k = np.array([[r[0, 0] - r[1, 1] - r[2, 2], 0, 0, 0], [r[1, 0] + r[0, 1], r[1, 1] - r[0, 0] - r[2, 2], 0, 0],
                      [r[2, 0] + r[0, 2], r[2, 1] + r[1, 2], r[2, 2] - r[0, 0] - r[1, 1], 0],
                      [r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1], r[0, 0] + r[1, 1] + r[2, 2]]])
        result[index] = np.linalg.eigh(k)[1][:, -1]
    return result


def unreal_bones():
    """The same dance on a skeleton whose bones point in arbitrary directions, like Unreal's."""
    angles, way = dance()
    random = np.random.default_rng(9)
    bend = [np.eye(3)] + [motion.axis("Z", np.array(a)) @ motion.axis("X", np.array(b)) for a, b in random.uniform(-180, 180, (len(BONES) - 1, 2))]
    turn = np.zeros((FRAMES, len(BONES), 3, 3))
    for i, (_, _, parent, _) in enumerate(BONES):
        local = motion.axis("Z", angles[:, i, 0]) @ motion.axis("Y", angles[:, i, 1]) @ motion.axis("X", angles[:, i, 2])
        turn[:, i] = local if parent < 0 else turn[:, parent] @ local
    rest = np.stack([SWAP @ b @ SWAP.T for b in bend])
    now = np.stack([SWAP @ turn[:, i] @ bend[i] @ SWAP.T for i in range(len(BONES))], 1)

    def local(whole):
        return np.stack([whole[:, i] if b[2] < 0 else np.swapaxes(whole[:, b[2]], 1, 2) @ whole[:, i] for i, b in enumerate(BONES)], 1)

    offsets = np.stack([SWAP @ np.array(b[3], float) if b[2] < 0 else rest[b[2]].T @ SWAP @ np.array(b[3], float) for b in BONES])
    places = np.tile(offsets, (FRAMES, 1, 1))
    places[:, 1] += (rest[0].T @ (SWAP @ way.T)).T
    return offsets, quaternion(local(rest[None]))[0], places, quaternion(local(now))


def mirrored(places, turns, way):
    """What ActorX exporters do: mirror the second axis, then turn some bones the other way round."""
    return places * [1, -1, 1], unreal.turned(turns * [-1, 1, -1, 1], way)


def write_psa(path, way, mirror):
    rest, stand, places, turns = unreal_bones()
    if mirror:
        rest, stand = mirrored(rest, stand, 0)
        places, turns = mirrored(places, turns, 0)
    stand, turns = unreal.turned(stand, way), unreal.turned(turns, way)

    def chunk(name, size, count, data=b""):
        return struct.pack("<20siii", name, 0x1E83B9, size, count) + data

    names = b"".join(struct.pack("<64sIii11f", b[0].encode(), 0, 0, max(b[2], 0), *stand[i], *rest[i], 0, 0, 0, 0) for i, b in enumerate(BONES))
    info = struct.pack("<64s64siiiifffiii", b"dance", b"none", len(BONES), 0, 0, 0, 0, FRAMES, RATE, 0, 0, FRAMES)
    keys = np.concatenate([places, turns, np.ones((FRAMES, len(BONES), 1))], 2).astype("<f4").tobytes()
    with open(path, "wb") as file:
        file.write(chunk(b"ANIMHEAD", 0, 0) + chunk(b"BONENAMES", 120, len(BONES), names) + chunk(b"ANIMINFO", 168, 1, info)
                   + chunk(b"ANIMKEYS", 32, FRAMES * len(BONES), keys))


def text(value):
    return struct.pack("<i", len(value)) + value.encode()


def attributes(**parts):
    return struct.pack("<i", len(parts)) + b"".join(text(k) + struct.pack("<i", len(v)) + v for k, v in parts.items())


def write_ueformat(path, kind, body, packed=True):
    with open(path, "wb") as file:
        file.write(b"UEFORMAT" + text(kind) + b"\x0a" + text("dance") + text("/Game/dance") + struct.pack("<B", packed))
        if packed:
            small = gzip.compress(body)
            file.write(text("GZIP") + struct.pack("<ii", len(body), len(small)) + small)
        else:
            file.write(body)


def write_ueanim(folder, additive=0):
    rest, stand, places, turns = unreal_bones()
    bones = struct.pack("<i", len(BONES)) + b"".join(text(b[0]) + struct.pack("<i10f", b[2], *rest[i], *stand[i], 1, 1, 1) for i, b in enumerate(BONES))
    write_ueformat(os.path.join(folder, "body.uemodel"), "UEMODEL", attributes(SKELETON=attributes(BONES=bones)))
    tracks = struct.pack("<i", len(BONES))
    for i, b in enumerate(BONES):
        tracks += text(b[0])
        for keys in (places[:, i], turns[:, i]):
            tracks += struct.pack("<i", FRAMES) + b"".join(struct.pack(f"<i{len(k)}f", f, *k) for f, k in enumerate(keys))
        tracks += struct.pack("<i", 0)
    write_ueformat(os.path.join(folder, "dance.ueanim"), "UEANIM",
                   attributes(CURVES=struct.pack("<i", 0), METADATA=struct.pack("<if", FRAMES, RATE) + text("") + struct.pack("<BBi", additive, 0, 0), TRACKS=tracks), False)


def write_bvh(path, names=lambda n: n):
    angles, way = dance()
    lines = ["HIERARCHY"]

    def bone(i, depth):
        lines.extend([("ROOT " if depth == 0 else "JOINT ") + names(BONES[i][1]), "{", "OFFSET %f %f %f" % (BONES[i][3] if depth else (0, 0, 0)),
                      "CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation" if depth == 0 else "CHANNELS 3 Zrotation Yrotation Xrotation"])
        children = [j for j, b in enumerate(BONES) if b[2] == i]
        order.append(i)
        for j in children:
            bone(j, depth + 1)
        if not children:
            lines.extend(["End Site", "{", "OFFSET 0 1 0", "}"])
        lines.append("}")

    order = []
    bone(1, 0)
    lines.extend(["MOTION", f"Frames: {FRAMES + 1}", f"Frame Time: {1 / RATE:.7f}"])
    for f in [0, *range(FRAMES)]:
        lines.append(" ".join(f"{v:.6f}" for v in [*(way[f] + BONES[1][3]), *angles[f][order].ravel()]))
    with open(path, "w") as file:
        file.write("\n".join(lines) + "\n")


class Formats(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.bvh = os.path.join(self.folder.name, "dance.bvh")
        write_bvh(self.bvh)
        self.expected = motion.retarget(self.bvh, 0, 0)

    def same(self, path):
        found = motion.retarget(path, 0, 0)
        np.testing.assert_allclose(found["body"], self.expected["body"], atol=2e-3)
        np.testing.assert_allclose(found["place"], self.expected["place"], atol=3e-3)
        for part, (frames, bends) in self.expected["parts"].items():
            np.testing.assert_allclose(found["parts"][part][0], frames, atol=2e-2, err_msg=part)
            if bends is not None:
                np.testing.assert_allclose(found["parts"][part][1], bends, atol=5e-3, err_msg=part)

    def test_actorx_whichever_way_it_was_written(self):
        for mirror in (False, True):
            for way in range(4):
                with self.subTest(mirror=mirror, way=way):
                    path = os.path.join(self.folder.name, "dance.psa")
                    write_psa(path, way, mirror)
                    self.same(path)

    def test_ueanim(self):
        write_ueanim(self.folder.name)
        self.same(os.path.join(self.folder.name, "dance.ueanim"))

    def test_additive_animations_are_refused(self):
        write_ueanim(self.folder.name, additive=1)
        with self.assertRaisesRegex(ValueError, "additive"):
            motion.retarget(os.path.join(self.folder.name, "dance.ueanim"), 0, 0)

    def test_names_of_other_programs(self):
        styles = {"Mixamo": lambda n: "mixamorig:" + n,
                  "Rokoko": lambda n: n.replace("UpLeg", "Thigh").replace("Leg", "Shin").replace("Spine1", "Chest"),
                  "DeepMotion": lambda n: (n.replace("Left", "l_").replace("Right", "r_")).lower() + "_JNT"}
        for program, names in styles.items():
            with self.subTest(program=program):
                path = os.path.join(self.folder.name, "other.bvh")
                write_bvh(path, names)
                self.same(path)

    def test_the_written_emote_follows_the_dance(self):
        path, _, (usual, worst) = motion.write(self.expected, {"name": "Test"}, self.folder.name, True)
        self.assertLess(usual, 1.2)
        self.assertLess(worst, 4)
        self.assertTrue(os.path.getsize(path))


if __name__ == "__main__":
    unittest.main()
