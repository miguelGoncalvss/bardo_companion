"""Bardo's body: smooth, lively, and calm when asked to be."""

from __future__ import annotations

import math
from dataclasses import fields

import pytest

from interface.components.bard_pose import (
    ANIMATIONS,
    FEET_Y,
    FOREARM,
    SHOULDER_R,
    UPPER_ARM,
    BardAnimator,
    Pose,
    Spring,
    arms,
    blend,
    pose_at,
)
from interface.components.particles import SHAPES, Effects


def _numbers(pose: Pose) -> list[float]:
    values: list[float] = []
    for item in fields(Pose):
        value = getattr(pose, item.name)
        if isinstance(value, tuple):
            values += value
        elif isinstance(value, float):
            values.append(value)
    return values


def test_switching_animations_never_jumps() -> None:
    """Between two pictures (1/60 s) no part leaps, not even when the animation changes."""
    animator = BardAnimator(seed=1)
    for name in ("thinking", "writing", "sleeping", "wave", "error", "idle"):
        for _ in range(10):
            animator.step(1 / 60)
        before = animator.pose
        animator.play(name)
        after = animator.step(1 / 60)
        assert abs(after.hand_l[0] - before.hand_l[0]) < 1.5 and abs(after.hand_l[1] - before.hand_l[1]) < 1.5, name
        assert abs(after.lean - before.lean) < 1 and abs(after.y - before.y) < 1.5, name


def test_every_animation_moves() -> None:
    for name in ANIMATIONS:
        poses = {pose_at(name, t / 10, walked=t * 2.0) for t in range(12)}
        assert len(poses) > 4, name


def test_blending_ends_exactly_where_it_should() -> None:
    a, b = pose_at("idle", 0), pose_at("typing", 0)
    assert blend(a, b, 1.0) == b
    assert blend(a, b, 0.0) == a


def test_hands_travel_around_the_shoulder() -> None:
    """From hanging to raised, the hand swings out in an arc instead of crossing the body."""
    down, up = Pose(hand_r=(28.0, 41.0)), Pose(hand_r=(30.0, 24.0))
    middle = blend(down, up, 0.5).hand_r
    assert middle[0] > 32
    reach = [math.dist(SHOULDER_R, p.hand_r) for p in (down, up)]
    assert math.dist(SHOULDER_R, middle) == pytest.approx(sum(reach) / 2, abs=0.01)


def test_arms_have_bones() -> None:
    """In every animation, and between any two, the arms bend but never stretch or snap."""
    names = list(ANIMATIONS)
    for number, name in enumerate(names):
        animator = BardAnimator(seed=3)
        animator.fidgets = False
        animator.play(names[number - 1])
        before = None
        for frame in range(150):
            if frame == 40:
                animator.play(name)
            pose = animator.step(1 / 60, walked=frame * 0.7)
            both = arms(pose)
            for shoulder, elbow, hand in both:
                assert math.dist(shoulder, elbow) <= UPPER_ARM * 1.12, name
                assert math.dist(elbow, hand) <= FOREARM * 1.12, name
            if before is not None:
                for old, new in zip(before, both, strict=True):
                    assert math.dist(old[1], new[1]) < 3.2, f"{name}: the elbow jumped at {frame}"
                    fastest = 7.0 if animator.name == "hammering" else 5.0  # a blow is meant to be fast
                    assert math.dist(old[2], new[2]) < fastest, f"{name}: the hand jumped at {frame}"
            before = both


def test_he_blinks_and_fidgets_when_nothing_happens() -> None:
    animator = BardAnimator(seed=4)
    blinks, shown, closed = 0, set(), False
    for _ in range(60 * 40):
        pose = animator.step(1 / 60)
        shown.add(animator.shown)
        blinks += pose.lid > 0.9 and not closed
        closed = pose.lid > 0.9
    assert 6 <= blinks <= 30
    assert len(shown) >= 3  # idle plus a couple of small gestures


def test_his_eyes_follow_the_mouse_only_when_free() -> None:
    animator = BardAnimator(seed=2)
    animator.fidgets = False
    animator.look_at((1.0, 0.0))
    for _ in range(40):
        animator.step(1 / 60)
    assert animator.pose.look[0] > 1.5
    animator.play("typing")  # busy: he looks at the screen
    for _ in range(60):
        animator.step(1 / 60)
    assert animator.pose.look[0] == pytest.approx(1.7, abs=0.2)


def test_reduced_motion_holds_him_still() -> None:
    animator = BardAnimator(seed=1, reduce_motion=True)
    animator.play("executing")
    assert len({animator.step(0.05) for _ in range(30)}) == 1


def test_springs_settle_and_survive_long_pauses() -> None:
    spring = Spring(130.0, 7.0)
    for _ in range(50):
        spring.step(3.0, 5.0)  # the computer was asleep
    assert abs(spring.value - 3.0) < 0.05


def test_particles_are_born_from_what_he_does_and_fade_away() -> None:
    effects = Effects(seed=1)
    kinds = set()
    for name in ("executing", "thinking", "sleeping", "memory", "celebrate", "typing"):
        for _ in range(120):
            effects.step(1 / 60)
            effects.follow(name, 1 / 60, 28.0, float(FEET_Y))
            kinds |= {p.kind for p in effects.particles}
    assert {"note", "heart", "confetti_a"} <= kinds <= set(SHAPES)
    for _ in range(300):
        effects.step(1 / 60)
    assert effects.particles == []
    effects.enabled = False
    effects.confetti(0, 0)
    assert effects.particles == []


def test_drawing_covers_every_pose_and_prop() -> None:
    pytest.importorskip("PySide6")
    from interface.components import bard_art, stage_props
    from tests.test_ui_smoke import _get_qapp

    _get_qapp()
    for name in ANIMATIONS:
        image = bard_art.bard_image(pose_at(name, 0.4, 20.0))
        assert image.pixelColor(bard_art.ORIGIN_X + 18, bard_art.FEET_ROW - 12).alpha() > 0, name
    for name in stage_props.ART:
        picture = stage_props.prop_picture(name, 1.0)
        bottom = [picture.pixelColor(x, picture.height() - 2).alpha() for x in range(picture.width())]
        assert any(bottom) or name == "rocket", name  # it stands on the floor
