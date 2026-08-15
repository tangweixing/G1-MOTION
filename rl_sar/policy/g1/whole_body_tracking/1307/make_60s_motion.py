#!/usr/bin/env python3
"""Trim 1307_60hz.csv to ~60s and blend the tail into the G1 standing pose.

Same landing recipe as make_90s_motion.py (1307_120s_stand.csv): 250-frame
cosine/slerp transition + 60-frame hold, so the robot lands stably.

Output csv columns match the lafan-g1 format:
    root x, y, z, qx, qy, qz, qw  (xyzw) + 29 joint positions (SDK order)
"""
import numpy as np

SRC = "1307_60hz.csv"
DST = "1307_60s_stand.csv"

# Standing pose (G1 home keyframe / 1307 default_dof_pos), SDK order.
STANDING_JOINTS = np.array([
    -0.1, 0.0, 0.0, 0.3, -0.2, 0.0,
    -0.1, 0.0, 0.0, 0.3, -0.2, 0.0,
    0.0, 0.0, 0.0,
    0.35, 0.18, 0.0, 0.87, 0.0, 0.0, 0.0,
    0.35, -0.18, 0.0, 0.87, 0.0, 0.0, 0.0,
])
# FK-verified root z for flat feet in the rl_sar g1_29dof model (same as 120s_stand).
STANDING_ROOT_POS = np.array([0.0, 0.0, 0.7792])   # feet flat on ground
STANDING_ROOT_QUAT = np.array([0.0, 0.0, 0.0, 1.0])  # xyzw, identity

# Total = 3600 frames = 60 s at 60 Hz (deployment plays at 50 fps -> 72 s).
MAIN_FRAMES = 3290   # 54.8 s of Tai Chi (at 60 Hz)
TRANS_FRAMES = 250   # 4.2 s blend to standing (same as 120s_stand)
HOLD_FRAMES = 60     # 1 s hold standing
FPS = 50.0


def slerp(q0, q1, t):
    q0 = q0 / np.linalg.norm(q0)
    q1 = q1 / np.linalg.norm(q1)
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    if dot > 0.9995:
        return (q0 + t * (q1 - q0)) / np.linalg.norm(q0 + t * (q1 - q0))
    theta = np.arccos(np.clip(dot, -1.0, 1.0))
    w0 = np.sin((1.0 - t) * theta) / np.sin(theta)
    w1 = np.sin(t * theta) / np.sin(theta)
    return w0 * q0 + w1 * q1


def smoothstep(t):
    return t * t * (3.0 - 2.0 * t)


def main():
    motion = np.loadtxt(SRC, delimiter=",")
    assert motion.shape[1] == 36, motion.shape
    print(f"source: {motion.shape[0]} frames")

    main = motion[:MAIN_FRAMES].copy()
    last = main[-1]

    # Transition frames: cosine-blend joints/root-pos, slerp root-quat.
    trans = []
    for k in range(1, TRANS_FRAMES + 1):
        t = k / TRANS_FRAMES
        s = smoothstep(t)
        row = np.empty(36)
        row[:3] = last[:3] * (1 - s) + STANDING_ROOT_POS * s
        row[3:7] = slerp(last[3:7], STANDING_ROOT_QUAT, s)
        row[7:] = last[7:] * (1 - s) + STANDING_JOINTS * s
        trans.append(row)

    # Hold exact standing pose.
    hold = np.tile(
        np.concatenate([STANDING_ROOT_POS, STANDING_ROOT_QUAT, STANDING_JOINTS]),
        (HOLD_FRAMES, 1),
    )

    out = np.vstack([main, trans, hold])
    np.savetxt(DST, out, delimiter=",", fmt="%.8f")
    total_s = out.shape[0] / FPS
    print(f"wrote {DST}: {out.shape[0]} frames = {total_s:.2f} s "
          f"(main {MAIN_FRAMES/FPS:.0f}s + trans {TRANS_FRAMES/FPS:.0f}s + hold {HOLD_FRAMES/FPS:.0f}s)")

    # Sanity: max joint velocity during transition (rad/s).
    vels = np.abs(np.diff(out[:, 7:], axis=0)) * FPS
    print(f"max |joint vel| over whole motion: {vels.max():.2f} rad/s")
    print(f"max |joint vel| during transition : {vels[MAIN_FRAMES-1:MAIN_FRAMES+TRANS_FRAMES-1].max():.2f} rad/s")


if __name__ == "__main__":
    main()
