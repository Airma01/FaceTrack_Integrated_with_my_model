"""Measure FRR/FAR on your own photos.

Usage: python -m app.scripts.evaluate_threshold FOLDER   (FOLDER/<person>/<photos>)
Nothing is written to the database or disk.
"""
from itertools import combinations
from pathlib import Path
import sys

import cv2
import numpy as np

from app.ai.pipeline import embed_face, get_models

THRESHOLDS = (0.37, 0.40, 0.50)


def main(folder: str) -> None:
    detector, recognizer = get_models()
    embeddings = []
    for path in sorted(Path(folder).glob("*/*")):
        image = cv2.imread(str(path))
        if image is None:
            continue
        faces = detector.detect(image)
        if len(faces) != 1:
            print(f"skipped {path}: {len(faces)} faces")
            continue
        try:
            embeddings.append((path.parent.name, embed_face(recognizer, image, faces[0])))
        except ValueError as exc:
            print(f"skipped {path}: {exc}")
    same, different = [], []
    for (name_a, a), (name_b, b) in combinations(embeddings, 2):
        (same if name_a == name_b else different).append(float(np.dot(a, b)))
    if not same or not different:
        sys.exit("Need at least two usable photos of one person and photos of a second person.")
    same, different = np.array(same), np.array(different)
    print(f"same-person pairs={len(same)} min={same.min():.3f} mean={same.mean():.3f}")
    print(f"different-person pairs={len(different)} max={different.max():.3f} mean={different.mean():.3f}")
    for threshold in THRESHOLDS:
        print(f"threshold={threshold:.2f} FRR={(same < threshold).mean():.2%} FAR={(different >= threshold).mean():.2%}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
