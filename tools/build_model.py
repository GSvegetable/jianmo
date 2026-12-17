#!/usr/bin/env python3
# 山田凉 3D 模型生成器：SDF 平滑布尔 + surface nets 等值面提取 + AO 烘焙。
# 输出 model.js（量化分块二进制），供 Three.js 直接加载。
import numpy as np, base64, json, time, os

# 材质：颜色 + 粗糙度
MATS = {
    'skin':   ((247, 224, 208), 0.58),
    'hair':   ((64,  104, 160), 0.55),
    'hair_in':((44,  72,  118), 0.55),
    'shirt':  ((244, 244, 240), 0.86),
    'inner':  ((38,  42,  62),  0.80),
    'skirt':  ((40,  48,  88),  0.82),
    'tights': ((26,  26,  30),  0.62),
    'shoe':   ((128, 62,  40),  0.34),
    'sclera': ((250, 250, 248), 0.30),
    'iris':   ((168, 128, 40),  0.28),
    'pupil':  ((30,  26,  34),  0.28),
    'lid':    ((36,  44,  72),  0.45),
    'ribbon': ((34,  40,  64),  0.60),
    'mouth':  ((132, 72,  70),  0.50),
    'brow':   ((44,  70,  112), 0.60),
}
MAT_NAMES = list(MATS.keys())
MAT_RGB = np.array([MATS[k][0] for k in MAT_NAMES], dtype=np.float32) / 255.0
MAT_ROUGH = np.array([MATS[k][1] for k in MAT_NAMES], dtype=np.float32)


def sd_ellipsoid(P, c, r):
    q = (P - np.asarray(c, np.float32)) / np.asarray(r, np.float32)
    k0 = np.linalg.norm(q, axis=1)
    k1 = np.linalg.norm(q / np.asarray(r, np.float32), axis=1)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-6)


def sd_round_cone(P, a, b, ra, rb):
    a = np.asarray(a, np.float32); b = np.asarray(b, np.float32)
    pa = P - a; ba = b - a
    h = np.clip((pa @ ba) / float(ba @ ba), 0.0, 1.0)
    r = ra + (rb - ra) * h
    return np.linalg.norm(pa - h[:, None] * ba, axis=1) - r


def sd_rbox(P, c, half, r):
    q = np.abs(P - np.asarray(c, np.float32)) - (np.asarray(half, np.float32) - r)
    return np.linalg.norm(np.maximum(q, 0.0), axis=1) + np.minimum(q.max(axis=1), 0.0) - r


def sd_rbox_rot(P, c, half, r, deg):
    t = np.deg2rad(deg); ct, st = np.cos(t), np.sin(t)
    q = P - np.asarray(c, np.float32)
    x = q[:, 0] * ct + q[:, 1] * st
    y = -q[:, 0] * st + q[:, 1] * ct
    d = np.abs(np.stack([x, y, q[:, 2]], axis=1)) - (np.asarray(half, np.float32) - r)
    return np.linalg.norm(np.maximum(d, 0.0), axis=1) + np.minimum(d.max(axis=1), 0.0) - r


def sd_capped_cone(P, a, b, ra, rb):
    # 平端帽圆台：端面是平的，不像胶囊那样拱出半球
    a = np.asarray(a, np.float32); b = np.asarray(b, np.float32)
    ba = b - a; L = float(np.linalg.norm(ba)); u = ba / L
    pa = P - a
    t = pa @ u
    rad = np.linalg.norm(pa - np.outer(t, u), axis=1)
    r = ra + (rb - ra) * np.clip(t / L, 0.0, 1.0)
    d_rad = rad - r
    d_ax = np.maximum(-t, t - L)
    return np.minimum(np.maximum(d_rad, d_ax), 0.0) + np.sqrt(np.maximum(d_rad, 0.0) ** 2 + np.maximum(d_ax, 0.0) ** 2)

def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (a - b) / k, 0.0, 1.0)
    return a * (1.0 - h) + b * h - k * h * (1.0 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def surface_z(M, x, y, z0=-0.2, z1=0.3, n=2000):
    zs = np.linspace(z0, z1, n, dtype=np.float32)
    P = np.stack([np.full(n, x, np.float32), np.full(n, y, np.float32), zs], axis=1)
    d, _ = M.eval(P)
    idx = np.where((d[:-1] <= 0) & (d[1:] > 0))[0]
    if len(idx) == 0:
        return None
    i = idx[-1]
    t = d[i] / (d[i] - d[i + 1] + 1e-12)
    return float(zs[i] + t * (zs[i + 1] - zs[i]))


class Model:
    def __init__(self):
        self.parts = []

    def add(self, fn, mat, k=0.008):
        self.parts.append((fn, MAT_NAMES.index(mat), k))
        return self

    def eval(self, P):
        d = np.full(len(P), 1e9, dtype=np.float32)
        raw = np.full(len(P), 1e9, dtype=np.float32)
        m = np.zeros(len(P), dtype=np.int32)
        for fn, mat, k in self.parts:
            di = fn(P).astype(np.float32)
            m = np.where(di < raw, mat, m)
            raw = np.minimum(raw, di)
            d = smin(d, di, k)
        return d, m


def build_body():
    M = Model()
    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_round_cone(P, (sx*0.062, 0.085, 0.0), (sx*0.057, 0.470, 0.004), 0.031, 0.047), 'tights', 0.006)
        M.add(lambda P, sx=sx: sd_round_cone(P, (sx*0.057, 0.470, 0.004), (sx*0.058, 0.880, 0.0), 0.047, 0.066), 'tights', 0.010)
    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_ellipsoid(P, (sx*0.064, 0.034, 0.034), (0.038, 0.034, 0.086)), 'shoe', 0.006)
        M.add(lambda P, sx=sx: sd_rbox(P, (sx*0.064, 0.010, 0.030), (0.036, 0.010, 0.082), 0.008), 'shoe', 0.004)

    def skirt(P):
        x, y, z = P[:, 0], P[:, 1], P[:, 2]
        y0, y1 = 0.990, 0.615
        t = np.clip((y0 - y) / (y0 - y1), 0.0, 1.0)
        r = 0.104 + (0.168 - 0.104) * t
        th = np.arctan2(x, z)
        r = r + 0.0090 * t * np.cos(22.0 * th)
        d_side = np.sqrt(x * x + z * z) - r
        return np.maximum(d_side, np.maximum(y - y0, y1 - y))
    M.add(skirt, 'skirt', 0.004)
    M.add(lambda P: sd_capped_cone(P, (0.0, 0.995, 0.0), (0.0, 0.962, 0.0), 0.107, 0.109), 'skirt', 0.003)

    def torso(P):
        q = P.copy(); q[:, 2] = (q[:, 2] - 0.004) / 0.78
        return sd_round_cone(q, (0.0, 0.940, 0.0), (0.0, 1.205, 0.0), 0.088, 0.100) * 0.78
    M.add(torso, 'shirt', 0.014)
    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_ellipsoid(P, (sx*0.040, 1.150, 0.050), (0.040, 0.036, 0.030)), 'shirt', 0.045)
    M.add(lambda P: sd_round_cone(P, (-0.088, 1.262, -0.004), (0.088, 1.262, -0.004), 0.040, 0.040), 'shirt', 0.028)

    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_capped_cone(P, (sx*0.078, 1.270, -0.004), (sx*0.119, 1.162, -0.004), 0.036, 0.040), 'shirt', 0.005)
        M.add(lambda P, sx=sx: sd_round_cone(P, (sx*0.118, 1.170, -0.004), (sx*0.134, 0.872, 0.010), 0.032, 0.026), 'inner', 0.005)
        # 手掌 + 四指 + 拇指
        M.add(lambda P, sx=sx: sd_ellipsoid(P, (sx*0.138, 0.812, 0.018), (0.021, 0.032, 0.016)), 'skin', 0.006)
        for fi in range(4):
            fx = sx * (0.124 + fi * 0.0095)
            ln = 0.052 - abs(fi - 1.5) * 0.006
            M.add(lambda P, fx=fx, ln=ln, sx=sx: sd_round_cone(P, (fx, 0.790, 0.020), (fx, 0.790 - ln, 0.024), 0.0062, 0.0050), 'skin', 0.003)
        M.add(lambda P, sx=sx: sd_round_cone(P, (sx*0.122, 0.818, 0.030), (sx*0.112, 0.778, 0.038), 0.0068, 0.0052), 'skin', 0.003)

    M.add(lambda P: sd_round_cone(P, (0.0, 1.288, 0.0), (0.0, 1.392, 0.004), 0.029, 0.028), 'skin', 0.010)

    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_rbox_rot(P, (sx*0.027, 1.294, 0.047), (0.030, 0.011, 0.009), 0.004, sx * 32.0), 'shirt', 0.003)
    M.add(lambda P: sd_ellipsoid(P, (0.0, 1.266, 0.084), (0.011, 0.010, 0.008)), 'ribbon', 0.003)
    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_ellipsoid(P, (sx*0.026, 1.266, 0.080), (0.022, 0.012, 0.006)), 'ribbon', 0.003)
        M.add(lambda P, sx=sx: sd_round_cone(P, (sx*0.007, 1.258, 0.084), (sx*0.020, 1.204, 0.082), 0.006, 0.005), 'ribbon', 0.003)

    M.add(lambda P: sd_ellipsoid(P, (0.0, 1.480, 0.0), (0.083, 0.096, 0.091)), 'skin', 0.012)
    M.add(lambda P: sd_ellipsoid(P, (0.0, 1.402, 0.018), (0.061, 0.045, 0.065)), 'skin', 0.034)
    for sx in (-1, 1):
        M.add(lambda P, sx=sx: sd_ellipsoid(P, (sx*0.083, 1.446, -0.006), (0.010, 0.022, 0.016)), 'skin', 0.006)

    def hair(P):
        dome = sd_ellipsoid(P, (0.0, 1.500, -0.012), (0.101, 0.107, 0.106))
        window = sd_ellipsoid(P, (0.0, 1.366, 0.094), (0.062, 0.096, 0.084))
        d = smax(dome, -window, 0.010)
        bangs = sd_ellipsoid(P, (0.0, 1.499, 0.079), (0.077, 0.031, 0.030))
        d = smin(d, bangs, 0.016)
        for cx in (-0.046, -0.015, 0.016, 0.047):
            clump = sd_ellipsoid(P, (cx, 1.482, 0.086), (0.017, 0.026, 0.012))
            d = smin(d, clump, 0.010)
        back = sd_ellipsoid(P, (0.0, 1.410, -0.062), (0.088, 0.066, 0.054))
        d = smin(d, back, 0.022)
        for sx in (-1, 1):
            lock = sd_round_cone(P, (sx*0.076, 1.498, 0.040), (sx*0.082, 1.386, 0.034), 0.026, 0.018)
            d = smin(d, lock, 0.016)
            side = sd_ellipsoid(P, (sx*0.083, 1.452, 0.002), (0.022, 0.052, 0.050))
            d = smin(d, side, 0.018)
        return d
    M.add(hair, 'hair', 0.005)
    return M


def build_features(body):
    M = Model()
    for sx in (-1, 1):
        ex, ey = sx * 0.037, 1.446
        z0 = surface_z(body, ex, ey)
        M.add(lambda P, ex=ex, ey=ey, z0=z0: sd_ellipsoid(P, (ex, ey, z0 - 0.0045), (0.0150, 0.0185, 0.0055)), 'sclera', 0.0)
        M.add(lambda P, ex=ex, ey=ey, z0=z0: sd_ellipsoid(P, (ex, ey - 0.0015, z0 - 0.0030), (0.0115, 0.0148, 0.0050)), 'iris', 0.0)
        M.add(lambda P, ex=ex, ey=ey, z0=z0: sd_ellipsoid(P, (ex, ey - 0.0025, z0 - 0.0015), (0.0052, 0.0075, 0.0038)), 'pupil', 0.0)
        M.add(lambda P, ex=ex, ey=ey, z0=z0: sd_ellipsoid(P, (ex, ey + 0.0140, z0 - 0.0020), (0.0185, 0.0068, 0.0060)), 'lid', 0.0)
        M.add(lambda P, ex=ex, ey=ey, z0=z0, sx=sx: sd_ellipsoid(P, (ex - sx * 0.0058, ey + 0.0040, z0 + 0.0003), (0.0032, 0.0036, 0.0024)), 'sclera', 0.0)
        bz = surface_z(body, sx * 0.036, 1.4745)
        M.add(lambda P, sx=sx, bz=bz: sd_round_cone(P, (sx*0.022, 1.4740, bz - 0.0010), (sx*0.052, 1.4785, bz - 0.0030), 0.0032, 0.0024), 'brow', 0.0)
    mz = surface_z(body, 0.0, 1.3915)
    M.add(lambda P, mz=mz: sd_ellipsoid(P, (0.0, 1.3915, mz - 0.0010), (0.0110, 0.0028, 0.0060)), 'mouth', 0.0)
    nz = surface_z(body, 0.0, 1.4245)
    M.add(lambda P, nz=nz: sd_ellipsoid(P, (0.0, 1.4245, nz + 0.0006), (0.0042, 0.0060, 0.0044)), 'skin', 0.004)
    return M


def surface_nets(v, origin, h):
    nx, ny, nz = v.shape
    s = v < 0
    c000 = s[:-1, :-1, :-1]
    chg = np.zeros((nx - 1, ny - 1, nz - 1), dtype=bool)
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                chg |= (s[dx:nx - 1 + dx, dy:ny - 1 + dy, dz:nz - 1 + dz] != c000)
    ci = np.argwhere(chg)
    ncell = len(ci)
    acc = np.zeros((ncell, 3), dtype=np.float64)
    cnt = np.zeros(ncell, dtype=np.float64)
    i0, j0, k0 = ci[:, 0], ci[:, 1], ci[:, 2]
    edges = [
        ((0,0,0),(1,0,0)), ((0,1,0),(1,1,0)), ((0,0,1),(1,0,1)), ((0,1,1),(1,1,1)),
        ((0,0,0),(0,1,0)), ((1,0,0),(1,1,0)), ((0,0,1),(0,1,1)), ((1,0,1),(1,1,1)),
        ((0,0,0),(0,0,1)), ((1,0,0),(1,0,1)), ((0,1,0),(0,1,1)), ((1,1,0),(1,1,1)),
    ]
    for (ax, ay, az), (bx, by, bz) in edges:
        va = v[i0 + ax, j0 + ay, k0 + az]
        vb = v[i0 + bx, j0 + by, k0 + bz]
        m = (va < 0) != (vb < 0)
        t = np.where(m, va / (va - vb + 1e-12), 0.0)
        acc[m, 0] += (i0 + ax + (bx - ax) * t)[m]
        acc[m, 1] += (j0 + ay + (by - ay) * t)[m]
        acc[m, 2] += (k0 + az + (bz - az) * t)[m]
        cnt[m] += 1
    verts = origin + (acc / cnt[:, None]) * h
    vidx = -np.ones((nx - 1, ny - 1, nz - 1), dtype=np.int64)
    vidx[i0, j0, k0] = np.arange(ncell)
    quads = []
    for (i, j, k) in np.argwhere(s[:-1, 1:-1, 1:-1] != s[1:, 1:-1, 1:-1]):
        j += 1; k += 1
        q = [vidx[i, j-1, k-1], vidx[i, j, k-1], vidx[i, j, k], vidx[i, j-1, k]]
        quads.append(q if s[i, j, k] else q[::-1])
    for (i, j, k) in np.argwhere(s[1:-1, :-1, 1:-1] != s[1:-1, 1:, 1:-1]):
        i += 1; k += 1
        q = [vidx[i-1, j, k-1], vidx[i-1, j, k], vidx[i, j, k], vidx[i, j, k-1]]
        quads.append(q if s[i, j, k] else q[::-1])
    for (i, j, k) in np.argwhere(s[1:-1, 1:-1, :-1] != s[1:-1, 1:-1, 1:]):
        i += 1; j += 1
        q = [vidx[i-1, j-1, k], vidx[i, j-1, k], vidx[i, j, k], vidx[i-1, j, k]]
        quads.append(q if s[i, j, k] else q[::-1])
    quads = np.array(quads, dtype=np.int64)
    tris = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]], axis=0)
    return verts.astype(np.float32), tris.astype(np.int32)


def bake_ao(M, verts, nrm):
    occ = np.zeros(len(verts), dtype=np.float32)
    for h in (0.006, 0.012, 0.020, 0.032, 0.048):
        s = M.eval(verts + nrm * h)[0]
        occ += np.clip((h - s) / h, 0.0, 1.0)
    ao = np.clip(1.0 - occ / 5.0 * 1.15, 0.0, 1.0)
    return ao


def mesh_from(M, lo, hi, voxel, slab=24):
    lo = np.asarray(lo, np.float32); hi = np.asarray(hi, np.float32)
    n = np.ceil((hi - lo) / voxel).astype(int) + 1
    xs = lo[0] + np.arange(n[0]) * voxel
    ys = lo[1] + np.arange(n[1]) * voxel
    zs = lo[2] + np.arange(n[2]) * voxel
    v = np.empty(n, dtype=np.float32)
    for k0 in range(0, n[2], slab):
        k1 = min(n[2], k0 + slab)
        X, Y, Z = np.meshgrid(xs, ys, zs[k0:k1], indexing='ij')
        P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1).astype(np.float32)
        d, _ = M.eval(P)
        v[:, :, k0:k1] = d.reshape(len(xs), len(ys), k1 - k0)
    verts, tris = surface_nets(v, lo, voxel)
    eps = voxel * 0.35
    nrm = np.zeros_like(verts)
    for ax in range(3):
        dp = verts.copy(); dp[:, ax] += eps
        dm = verts.copy(); dm[:, ax] -= eps
        nrm[:, ax] = M.eval(dp)[0] - M.eval(dm)[0]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    _, mi = M.eval(verts)
    col = MAT_RGB[mi].copy()
    ao = bake_ao(M, verts, nrm)
    rough = MAT_ROUGH[mi].copy()
    return verts, nrm.astype(np.float32), col, tris, ao, rough, mi


def tint(verts, col, mi):
    """头发上下渐变 + 脸颊腮红（只改颜色，不动几何）"""
    hair = MAT_NAMES.index('hair')
    hm = (mi == hair)
    if hm.any():
        y = verts[hm, 1]
        t = np.clip((y - 1.38) / (1.60 - 1.38), 0.0, 1.0)
        col[hm] *= (0.74 + 0.34 * t)[:, None]
    skin = MAT_NAMES.index('skin')
    for sx in (-1, 1):
        d = np.sqrt((verts[:, 0] - sx * 0.046) ** 2 + (verts[:, 1] - 1.418) ** 2 + (verts[:, 2] - 0.070) ** 2)
        w = np.clip(1.0 - d / 0.022, 0.0, 1.0) ** 1.5
        w = w * (mi == skin)
        col[:, 0] = col[:, 0] * (1 - w) + 0.99 * w
        col[:, 1] = col[:, 1] * (1 - w) + 0.74 * w
        col[:, 2] = col[:, 2] * (1 - w) + 0.72 * w
    return col


def encode(verts, nrm, col, ao, rough, tris, bands=10):
    lo = verts.min(axis=0); hi = verts.max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    q = np.clip(np.round((verts - lo) / span * 65535.0), 0, 65535).astype(np.uint16)
    nq = np.clip(np.round(nrm * 127.0), -127, 127).astype(np.int8)
    c8 = np.clip(np.round(col * 255.0), 0, 255).astype(np.uint8)
    a8 = np.clip(np.round(ao * 255.0), 0, 255).astype(np.uint8)
    r8 = np.clip(np.round(rough * 255.0), 0, 255).astype(np.uint8)
    cy = verts[tris].mean(axis=1)[:, 1]
    band = np.clip(np.floor((cy - lo[1]) / span[1] * bands).astype(int), 0, bands - 1)
    parts = []
    for b in range(bands):
        sel = tris[band == b]
        if len(sel) == 0:
            continue
        u, inv = np.unique(sel, return_inverse=True)
        if len(u) > 65535:
            raise RuntimeError('band %d has %d verts' % (b, len(u)))
        parts.append({
            'positions': base64.b64encode(q[u].tobytes()).decode(),
            'normals': base64.b64encode(nq[u].tobytes()).decode(),
            'colors': base64.b64encode(c8[u].tobytes()).decode(),
            'ao': base64.b64encode(a8[u].tobytes()).decode(),
            'rough': base64.b64encode(r8[u].tobytes()).decode(),
            'indices': base64.b64encode(inv.reshape(-1, 3).astype(np.uint16).tobytes()).decode(),
            'vertexCount': int(len(u)),
            'triCount': int(len(sel)),
        })
    return {'parts': parts, 'min': lo.astype(float).tolist(), 'span': span.astype(float).tolist(),
            'vertexCount': int(len(verts)), 'triCount': int(len(tris))}


def build(out_path):
    t0 = time.time()
    body = build_body()
    v, n, c, t, ao, rough, mi = mesh_from(body, [-0.26, -0.02, -0.24], [0.26, 1.66, 0.26], 0.0035)
    sk = MAT_NAMES.index('skirt')
    waist = (np.abs(v[:, 0]) < 0.115) & (np.abs(v[:, 2]) < 0.115) & (v[:, 1] > 0.93) & (v[:, 1] < 0.997)
    mi[waist] = sk; c[waist] = MAT_RGB[sk]; rough[waist] = MAT_ROUGH[sk]
    # 腰线处做 10 mm 的柔和过渡，避免顶点色锯齿
    wb = (np.abs(v[:, 0]) < 0.115) & (np.abs(v[:, 2]) < 0.115) & (v[:, 1] > 0.986) & (v[:, 1] < 1.008)
    tt = np.clip((v[wb, 1] - 0.992) / 0.010, 0.0, 1.0)
    tt = tt * tt * (3.0 - 2.0 * tt)
    c[wb] = MAT_RGB[sk] * (1.0 - tt)[:, None] + c[wb] * tt[:, None]
    c = tint(v, c, mi)
    print('main: %d verts, %d tris, ao mean %.3f' % (len(v), len(t), float(ao.mean())))
    feat = build_features(body)
    fv, fn, fc, ft, fao, frough, _ = mesh_from(feat, [-0.065, 1.375, 0.060], [0.065, 1.490, 0.105], 0.0015)
    print('features: %d verts, %d tris' % (len(fv), len(ft)))
    payload = {'main': encode(v, n, c, ao, rough, t), 'features': encode(fv, fn, fc, fao, frough, ft),
               'height': float(v[:, 1].max())}
    with open(out_path, 'w') as f:
        f.write('window.__RYO_MODEL__=' + json.dumps(payload, separators=(',', ':')) + ';\n')
    print('wrote %s  %.2f MB  %.1fs' % (out_path, os.path.getsize(out_path) / 1e6, time.time() - t0))


if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    build(os.path.join(here, '..', 'model.js'))