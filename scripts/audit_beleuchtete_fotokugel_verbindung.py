"""Audit the experimental tongue and groove; friction retention is unverified."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import trimesh

from scripts.beleuchtete_fotokugel import _load_mesh_from_3mf
from scripts.beleuchtete_fotokugel_verbindung import split_with_tongue_and_groove


def insertion_intersections(
    front: trimesh.Trimesh, back: trimesh.Trimesh, *, steps: int = 61
) -> list[tuple[float, float]]:
    if steps < 2:
        raise ValueError("The insertion sweep needs at least two positions.")

    def intersection(offset: float) -> tuple[float, float]:
        moved = front.copy()
        moved.apply_translation((0, -offset, 0))
        if np.any(moved.bounds[1] < back.bounds[0]) or np.any(
            back.bounds[1] < moved.bounds[0]
        ):
            return float(offset), 0.0
        overlap = trimesh.boolean.intersection((moved, back), engine="manifold")
        return float(offset), float(overlap.volume)

    with ThreadPoolExecutor(max_workers=4) as executor:
        return list(executor.map(intersection, np.linspace(0, 10, steps)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Local one-piece candidate 3MF")
    parser.add_argument("--quick", action="store_true", help="Check eight poses only")
    args = parser.parse_args()
    front, back = split_with_tongue_and_groove(_load_mesh_from_3mf(args.project))
    samples = insertion_intersections(front, back, steps=8 if args.quick else 61)
    offset, volume = max(samples, key=lambda item: item[1])
    print(
        f"Insertion sweep: {'PASS' if volume <= 0.01 else 'FAIL'}; "
        f"{len(samples)} positions; maximum {volume:.6f} mm3 at {offset:.3f} mm"
    )
    print("Assembly audit: FAIL; friction retention has not been physically verified.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
