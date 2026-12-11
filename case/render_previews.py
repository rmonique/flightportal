# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "trimesh", "scipy", "pillow", "manifold3d>=3.5,<4"]
# ///
"""Draw previews/ from the STLs in this folder, after running build_case.py.

Usage: uv run case/render_previews.py
"""
import os

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL, COVER, BOARD, PLUG = (np.array(c) for c in ((0.11, 0.11, 0.12), (0.13, 0.16, 0.22), (0.08, 0.17, 0.10), (0.05, 0.05, 0.05)))
WIDTH, HEIGHT, MARGIN, TITLE = 1400, 900, 60, 70


def load(name):
    return trimesh.load(os.path.join(HERE, name + ".stl"))


def render(name, title, parts, camera):
    """Draw (mesh, colour) or (mesh, colour, offset) parts, looking along camera, with no perspective."""
    ahead = np.array(camera, float) / np.linalg.norm(camera)
    right = np.cross(ahead, [0, 1, 0])
    right /= np.linalg.norm(right)
    up = np.cross(right, ahead)
    light = -ahead + 0.7 * up - 0.3 * right
    light /= np.linalg.norm(light)
    parts = [(p[0], p[1], p[0].vertices + (p[2] if len(p) > 2 else 0)) for p in parts]
    points = np.vstack([v for _, _, v in parts])
    across, high = points @ right, points @ up
    scale = min((WIDTH - 2 * MARGIN) / np.ptp(across), (HEIGHT - TITLE - MARGIN) / np.ptp(high))

    depth = np.full((HEIGHT, WIDTH), np.inf)
    image = np.ones((HEIGHT, WIDTH, 3))
    facing = np.zeros((HEIGHT, WIDTH, 4))  # which part and way each pixel faces, for finding edges
    for number, (mesh, colour, vertices) in enumerate(parts):
        xs = (vertices @ right - (across.max() + across.min()) / 2) * scale + WIDTH / 2
        ys = (HEIGHT + TITLE - MARGIN) / 2 - (vertices @ up - (high.max() + high.min()) / 2) * scale
        zs = vertices @ ahead
        for face, normal in zip(mesh.faces, mesh.face_normals):
            if normal @ ahead >= 0:
                continue
            x, y, z = xs[face], ys[face], zs[face]
            area = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 2, WIDTH)
            y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 2, HEIGHT)
            if abs(area) < 1e-12 or x0 >= x1 or y0 >= y1:
                continue
            px, py = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            a = ((y[1] - y[2]) * (px - x[2]) + (x[2] - x[1]) * (py - y[2])) / area
            b = ((y[2] - y[0]) * (px - x[2]) + (x[0] - x[2]) * (py - y[2])) / area
            c = 1 - a - b
            at = a * z[0] + b * z[1] + c * z[2]
            box = np.s_[y0:y1, x0:x1]
            nearer = (np.minimum(np.minimum(a, b), c) >= -1e-6) & (at < depth[box])
            depth[box][nearer] = at[nearer]
            image[box][nearer] = np.clip(colour * (0.9 + 2.2 * max(normal @ light, 0)), 0, 1)
            facing[box][nearer] = (number + 1, *normal.round(1))

    edge = np.zeros((HEIGHT, WIDTH), bool)
    depth[np.isinf(depth)] = 1e9
    edge[1:] |= (np.abs(np.diff(depth, axis=0)) > 1.5) | np.diff(facing, axis=0).any(axis=2)
    edge[:, 1:] |= (np.abs(np.diff(depth, axis=1)) > 1.5) | np.diff(facing, axis=1).any(axis=2)
    image[edge] *= 0.25
    picture = Image.fromarray((image * 255).astype(np.uint8))
    ImageDraw.Draw(picture).text((30, 18), title, fill=(20, 20, 20), font=ImageFont.load_default(28))
    picture.save(os.path.join(HERE, "previews", name + ".png"))
    print("previews/" + name + ".png")


def block(size, centre):
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(centre)
    return mesh


def crop(mesh, corner, size):
    solid = Manifold(Mesh(vert_properties=np.asarray(mesh.vertices, np.float32), tri_verts=np.asarray(mesh.faces, np.uint32)))
    cut = (solid ^ Manifold.cube(size).translate(corner)).to_mesh()
    return trimesh.Trimesh(np.asarray(cut.vert_properties)[:, :3], np.asarray(cut.tri_verts))


if __name__ == "__main__":
    shell, cover = load("FlightPortal_v4_shell"), load("FlightPortal_v4_back_cover")
    from_back, from_inside = (-0.45, -0.35, -1), (0.45, -0.35, 1)
    render("back", "Back: cover vents, recessed screws, side screws", [(shell, SHELL), (cover, COVER)], from_back)
    render("exploded", "Shell and back cover", [(shell, SHELL), (cover, COVER, (0, 0, 90))], (-0.6, -0.35, -1))
    render("cover_inside", "Inside of the cover: standoffs, board mount, screw blocks, zip-tie anchors", [(cover, COVER)], from_inside)
    # MatrixPortal and plug sizes and places, as in build_case.py
    board_x, board_y = 46.25, -62.45
    render("board_mount", "Where the MatrixPortal (green) and its USB-C plug (black) go", [
        (crop(cover, (board_x - 60, -70, -10), (170, 90, 100)), COVER),
        (block((63.5, 44.45, 1.6), (board_x + 31.75, board_y + 22.2, 50)), BOARD),
        (block((30, 11, 7), (board_x - 15, board_y + 8.4, 52.4)), PLUG)], from_inside)
