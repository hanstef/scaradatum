#!/usr/bin/env python3
"""Rigid-body, quaternion and small matrix helpers shared by the scripts.

Quaternions are always ``(qx, qy, qz, qw)`` and matrices are lists of rows,
matching the TUM layout used throughout the project.

Only the Python standard library is required.
"""

from __future__ import annotations

import math

from common import die


def mat4_mul(a, b):
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
        for i in range(4)
    ]


def se3_from_rt(r, t):
    return [
        [r[0][0], r[0][1], r[0][2], t[0]],
        [r[1][0], r[1][1], r[1][2], t[1]],
        [r[2][0], r[2][1], r[2][2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def se3_from_pq(p, q):
    """(translation, (qx, qy, qz, qw)) -> 4x4 matrix."""
    return se3_from_rt(quat_to_matrix(q), p)


def se3_inverse(t):
    r = [[t[i][j] for j in range(3)] for i in range(3)]
    p = [t[i][3] for i in range(3)]
    rt = [[r[j][i] for j in range(3)] for i in range(3)]
    pt = [-sum(rt[i][j] * p[j] for j in range(3)) for i in range(3)]
    return se3_from_rt(rt, pt)


def quat_to_matrix(q):
    """(qx, qy, qz, qw) -> rotation matrix."""
    qx, qy, qz, qw = q
    n = qx * qx + qy * qy + qz * qz + qw * qw
    if n < 1e-15:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    s = 2.0 / n
    xx, yy, zz = qx * qx * s, qy * qy * s, qz * qz * s
    xy, xz, yz = qx * qy * s, qx * qz * s, qy * qz * s
    wx, wy, wz = qw * qx * s, qw * qy * s, qw * qz * s
    return [
        [1.0 - yy - zz, xy - wz, xz + wy],
        [xy + wz, 1.0 - xx - zz, yz - wx],
        [xz - wy, yz + wx, 1.0 - xx - yy],
    ]


def quat_from_matrix(r):
    """Rotation matrix -> (qx, qy, qz, qw), normalized."""
    trace = r[0][0] + r[1][1] + r[2][2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * s
        qx = (r[2][1] - r[1][2]) / s
        qy = (r[0][2] - r[2][0]) / s
        qz = (r[1][0] - r[0][1]) / s
    else:
        i = max(range(3), key=lambda k: r[k][k])
        if i == 0:
            s = math.sqrt(1.0 + r[0][0] - r[1][1] - r[2][2]) * 2.0
            qw = (r[2][1] - r[1][2]) / s
            qx = 0.25 * s
            qy = (r[0][1] + r[1][0]) / s
            qz = (r[0][2] + r[2][0]) / s
        elif i == 1:
            s = math.sqrt(1.0 + r[1][1] - r[0][0] - r[2][2]) * 2.0
            qw = (r[0][2] - r[2][0]) / s
            qx = (r[0][1] + r[1][0]) / s
            qy = 0.25 * s
            qz = (r[1][2] + r[2][1]) / s
        else:
            s = math.sqrt(1.0 + r[2][2] - r[0][0] - r[1][1]) * 2.0
            qw = (r[1][0] - r[0][1]) / s
            qx = (r[0][2] + r[2][0]) / s
            qy = (r[1][2] + r[2][1]) / s
            qz = 0.25 * s
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    return (qx / n, qy / n, qz / n, qw / n)


def quat_mul(a, b):
    """Hamilton product of (qx, qy, qz, qw) quaternions."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def quat_normalize(q):
    n = math.sqrt(sum(v * v for v in q))
    if n < 1e-15:
        die("zero-norm quaternion")
    return tuple(v / n for v in q)


def matrix_from_rowmajor(values, rows, cols):
    if len(values) != rows * cols:
        die(f"expected {rows * cols} matrix values, got {len(values)}")
    return [[float(values[i * cols + j]) for j in range(cols)] for i in range(rows)]


def transform_point(r, t, p):
    """Apply a rigid transform ``R * p + t`` to one point."""
    return [sum(r[i][j] * p[j] for j in range(3)) + t[i] for i in range(3)]