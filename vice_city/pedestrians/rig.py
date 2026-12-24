"""Jointed pedestrian model: nine articulated parts built from colored boxes.

The figure is about 1.87 m tall at scale 1 and faces +Y with its feet at z = 0.
Joints (each part is one small mesh node, pivoted at its joint):

    root
      torso (waist pivot, with pelvis, chest, neck, head, hair)
        arm_l / arm_r (shoulders) -> fore_l / fore_r (elbows, hands)
      thigh_l / thigh_r (hips) -> shin_l / shin_r (knees, shoes)

Nine parts, 17 boxes, 204 triangles. `PedestrianRig.apply` sets the joint
angles from a pose dictionary made by `pedestrians.anim`.
"""

from __future__ import annotations

from panda3d.core import NodePath

from ..render.shapes import make_boxes

PEDESTRIAN_BOXES = 17
PEDESTRIAN_TRIANGLES = PEDESTRIAN_BOXES * 12  # 204
PART_NAMES = ("torso", "arm_l", "arm_r", "fore_l", "fore_r", "thigh_l", "thigh_r", "shin_l", "shin_r")

HIP_Z = 0.95
SHOULDER_Z_IN_TORSO = 0.50
ELBOW_Z_IN_ARM = -0.32
KNEE_Z_IN_THIGH = -0.44
SHOE_COLOR = (0.08, 0.08, 0.10, 1.0)
SCALE_MIN = 0.90
SCALE_MAX = 0.99


def build_pedestrian(name: str, shirt_color, pants_color, skin_color, hair_color, scale: float = 1.0) -> NodePath:
    """Return one articulated pedestrian with named joint parts and feet on z = 0."""
    root = NodePath(name)
    root.setScale(float(scale))

    # Torso mesh, in torso space (pivot at the waist).
    torso = make_boxes(
        "torso",
        [
            ((0.40, 0.25, 0.22), pants_color, (0.0, 0.0, 0.03)),  # pelvis
            ((0.42, 0.25, 0.48), shirt_color, (0.0, 0.0, 0.34)),  # chest
            ((0.12, 0.12, 0.08), skin_color, (0.0, 0.0, 0.60)),  # neck
            ((0.24, 0.24, 0.26), skin_color, (0.0, 0.0, 0.76)),  # head
            ((0.27, 0.27, 0.11), hair_color, (0.0, -0.012, 0.91)),  # hair
        ],
    )
    torso.reparentTo(root)
    torso.setPos(0.0, 0.0, HIP_Z)

    for side, sign in (("l", -1.0), ("r", 1.0)):
        # Arm chain: upper arm on the shoulder pivot, forearm and hand on the elbow pivot.
        arm = make_boxes(
            f"arm_{side}",
            [((0.11, 0.13, 0.32), shirt_color, (0.0, 0.0, -0.16))],
        )
        arm.reparentTo(torso)
        arm.setPos(sign * 0.285, 0.0, SHOULDER_Z_IN_TORSO)
        fore = make_boxes(
            f"fore_{side}",
            [
                ((0.095, 0.11, 0.26), skin_color, (0.0, 0.0, -0.13)),
                ((0.09, 0.10, 0.09), skin_color, (0.0, 0.0, -0.30)),
            ],
        )
        fore.reparentTo(arm)
        fore.setPos(0.0, 0.0, ELBOW_Z_IN_ARM)

        # Leg chain: thigh on the hip pivot, shin and shoe on the knee pivot.
        thigh = make_boxes(
            f"thigh_{side}",
            [((0.17, 0.20, 0.44), pants_color, (0.0, 0.0, -0.22))],
        )
        thigh.reparentTo(root)
        thigh.setPos(sign * 0.115, 0.0, HIP_Z)
        shin = make_boxes(
            f"shin_{side}",
            [
                ((0.155, 0.175, 0.42), pants_color, (0.0, 0.0, -0.21)),
                ((0.16, 0.28, 0.09), SHOE_COLOR, (0.0, 0.055, -0.465)),
            ],
        )
        shin.reparentTo(thigh)
        shin.setPos(0.0, 0.0, KNEE_Z_IN_THIGH)
    return root


class PedestrianRig:
    """Joint handles for one pedestrian; applies pose dictionaries to the parts."""

    def __init__(self, root: NodePath) -> None:
        self.root = root
        self.torso = root.find("**/torso")
        self.arm_l = root.find("**/arm_l")
        self.arm_r = root.find("**/arm_r")
        self.fore_l = root.find("**/fore_l")
        self.fore_r = root.find("**/fore_r")
        self.thigh_l = root.find("**/thigh_l")
        self.thigh_r = root.find("**/thigh_r")
        self.shin_l = root.find("**/shin_l")
        self.shin_r = root.find("**/shin_r")

    def has_all_parts(self) -> bool:
        parts = (
            self.torso,
            self.arm_l,
            self.arm_r,
            self.fore_l,
            self.fore_r,
            self.thigh_l,
            self.thigh_r,
            self.shin_l,
            self.shin_r,
        )
        return all(not part.isEmpty() for part in parts)

    def apply(self, pose: dict) -> None:
        """Set joint angles (degrees) and torso offset from a pose dictionary."""
        self.torso.setPos(0.0, 0.0, HIP_Z + float(pose["torso_z"]))
        self.torso.setHpr(float(pose["torso_yaw"]), float(pose["torso_pitch"]), float(pose["torso_roll"]))
        self.arm_l.setHpr(0.0, float(pose["arm_l"]), 0.0)
        self.arm_r.setHpr(0.0, float(pose["arm_r"]), 0.0)
        self.fore_l.setHpr(0.0, float(pose["fore_l"]), 0.0)
        self.fore_r.setHpr(0.0, float(pose["fore_r"]), 0.0)
        self.thigh_l.setHpr(0.0, float(pose["thigh_l"]), 0.0)
        self.thigh_r.setHpr(0.0, float(pose["thigh_r"]), 0.0)
        self.shin_l.setHpr(0.0, float(pose["shin_l"]), 0.0)
        self.shin_r.setHpr(0.0, float(pose["shin_r"]), 0.0)
