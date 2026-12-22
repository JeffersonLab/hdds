"""pconfit.py - fewer polyplanes for pcon outlines fitted to CAD sections.

HDDS-1_1.xsd allows any number of polyplanes, but the HDDS converters
(hdds-geant, hdds-root and the GEANT3 code they write) hold the parameters of
a solid in arrays of 99 numbers: a pcon may have at most 32 planes.  The CAD
fits gave up to 105 planes, spaced down to 2 um; these functions reduce them.

A pcon outline is a list of planes (z, rmin, rmax), z non-decreasing; two
planes with the same z make a step.

  simplify(planes, tol, cap)  - solid parts: drops planes while neither
      surface (rmin or rmax polyline in the z-r plane) moves by more than tol
      (perpendicular distance, cm); steps and end planes are kept; if more than
      cap planes remain, goes on dropping the least significant ones.
  enclose(planes, tol, cap)   - mother volumes (rmin = 0): drops planes and
      raises rmax so that the new outline is never inside the old one at any z
      (both sides of a step) and never more than tol outside it, as long as
      the plane count is above cap or the excess stays within tol.  Planes
      that make a step (wall faces) are never raised.
      ceiling: optional outline [(z, 0, rmax), ...] of a neighbouring volume
      (in the coordinates of planes) that the raised rmax must stay below by
      margin cm wherever the ceiling is defined.
"""
import math


def _seg_dist(p, a, b):
    """distance from point p to segment ab in the z-r plane"""
    (pz, pr), (az, ar), (bz, br) = p, a, b
    dz, dr = bz - az, br - ar
    L2 = dz * dz + dr * dr
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pz - az) * dz + (pr - ar) * dr) / L2))
    return math.hypot(pz - az - t * dz, pr - ar - t * dr)


def _removal_error(P, keep, i):
    """largest move of an original plane between the kept neighbours of keep[i]
    if keep[i] is dropped"""
    a, b = keep[i - 1], keep[i + 1]
    err = 0.0
    for k in range(a + 1, b):
        for j in (1, 2):
            err = max(err, _seg_dist((P[k][0], P[k][j]), (P[a][0], P[a][j]), (P[b][0], P[b][j])))
    return err


def simplify(planes, tol, cap=32):
    P = [tuple(float(x) for x in p) for p in planes]
    keep = list(range(len(P)))

    def removable(i):
        k = keep[i]
        return (0 < i < len(keep) - 1 and P[k][0] - P[keep[i - 1]][0] > 1e-9
                and P[keep[i + 1]][0] - P[k][0] > 1e-9)

    worst = 0.0
    while len(keep) > 2:
        cand = [(_removal_error(P, keep, i), i) for i in range(len(keep)) if removable(i)]
        if not cand:
            break
        e, i = min(cand)
        if e > tol and len(keep) <= cap:
            break
        worst = max(worst, e)
        keep.pop(i)
    if len(keep) > cap:
        raise ValueError("pcon keeps %d planes (steps) > %d" % (len(keep), cap))
    return [P[k] for k in keep], worst


def _value(Q, z, side):
    """rmax of outline Q at z: left limit (side -1) or right limit (+1)"""
    n = len(Q)
    if side < 0:
        for k in range(1, n):
            za, zb = Q[k - 1][0], Q[k][0]
            if za < z <= zb + 1e-12 and zb > za:
                return Q[k - 1][2] + (Q[k][2] - Q[k - 1][2]) * (min(z, zb) - za) / (zb - za)
        return Q[0][2] if abs(z - Q[0][0]) < 1e-12 else None
    for k in range(n - 1, 0, -1):
        za, zb = Q[k - 1][0], Q[k][0]
        if za - 1e-12 <= z < zb and zb > za:
            return Q[k - 1][2] + (Q[k][2] - Q[k - 1][2]) * (max(z, za) - za) / (zb - za)
    return Q[-1][2] if abs(z - Q[-1][0]) < 1e-12 else None


def _excess(P, Q, zmin=-math.inf, zmax=math.inf):
    """(smallest, largest) of new - old rmax over the original planes with
    zmin <= z <= zmax, both sides of each"""
    lo, hi = math.inf, -math.inf
    for z in sorted(set(p[0] for p in P if zmin - 1e-12 <= p[0] <= zmax + 1e-12)):
        for side in (-1, 1):
            o, q = _value(P, z, side), _value(Q, z, side)
            if o is None or q is None:
                continue
            lo, hi = min(lo, q - o), max(hi, q - o)
    return lo, hi


def _below_ceiling(Q, C, margin, z0, z1):
    """True if outline Q stays below ceiling C - margin for z0 <= z <= z1"""
    zs = set(q[0] for q in Q) | set(c[0] for c in C)
    zs = [z for z in zs if z0 - 1e-12 <= z <= z1 + 1e-12 and C[0][0] <= z <= C[-1][0]]
    for z in zs:
        for side in (-1, 1):
            q, c = _value(Q, z, side), _value(C, z, side)
            if q is not None and c is not None and q > c - margin:
                return False
    return True


def _is_step(Q, k):
    return ((k > 0 and abs(Q[k][0] - Q[k - 1][0]) < 1e-9) or
            (k < len(Q) - 1 and abs(Q[k][0] - Q[k + 1][0]) < 1e-9))


def enclose(planes, tol, cap=32, ceiling=None, margin=0.002):
    P = [tuple(float(x) for x in p) for p in planes]
    C = [tuple(float(x) for x in c) for c in ceiling] if ceiling else None
    if C:
        assert _below_ceiling(P, C, margin, -math.inf, math.inf), "outline already above the ceiling"
    assert all(abs(p[1]) < 1e-12 for p in P), "enclose() is for solid mothers (rmin = 0)"
    Q = [list(p) for p in P]
    worst = 0.0
    while len(Q) > 2:
        best = None
        for i in range(1, len(Q) - 1):
            T = [list(q) for q in Q[:i] + Q[i + 1:]]
            # only the intervals next to the two new neighbours change
            z0, z1 = T[max(i - 2, 0)][0], T[min(i + 1, len(T) - 1)][0]
            # raise the two new neighbours until the outline covers the old one;
            # a plane that makes a step (two planes at one z) is a wall face
            # and keeps its radius
            up = [k for k in (i - 1, i) if not _is_step(T, k)]
            for _ in range(4):
                lo, hi = _excess(P, T, z0, z1)
                if lo >= -1e-9 or not up:
                    break
                for k in up:
                    T[k][2] += -lo
            lo, hi = _excess(P, T, z0, z1)
            if lo < -1e-9:
                continue
            if C and not _below_ceiling(T, C, margin, z0, z1):
                continue
            if best is None or hi < best[0]:
                best = (hi, T)
        if best is None or (best[0] > tol and len(Q) <= cap):
            break
        worst = max(worst, best[0])
        Q = best[1]
    if len(Q) > cap:
        raise ValueError("mother keeps %d planes > %d" % (len(Q), cap))
    return [tuple(q) for q in Q], worst


def volume(planes):
    """volume of a pcon (full phi), cm3"""
    v = 0.0
    for (z1, a1, b1), (z2, a2, b2) in zip(planes[:-1], planes[1:]):
        h = z2 - z1
        v += math.pi * h / 3 * ((b1 * b1 + b1 * b2 + b2 * b2) - (a1 * a1 + a1 * a2 + a2 * a2))
    return v
