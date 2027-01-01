"""Face recognition: MobileFaceNet ('mbf') weights in best_model.pt -> 512-d embedding."""
from pathlib import Path
import threading

import cv2
import numpy as np
import torch
import torch.nn.functional as F

# Standard ArcFace 112x112 positions, listed from the IMAGE's point of view:
# image-left eye, image-right eye, nose, image-left and image-right mouth corner.
TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                     [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)


class FaceRecognizer:
    def __init__(self, model_path="best_model.pt", device="cpu"):
        if not Path(model_path).is_file():
            raise FileNotFoundError(f"Recognition model not found: {model_path}")
        ckpt = torch.load(model_path, map_location=device, weights_only=True)
        if ckpt.get("arch") != "mbf":
            raise ValueError(f"Unsupported architecture: {ckpt.get('arch')!r}")
        net = ckpt["net"]
        self.p = [net[f"params.p{i}"].float() for i in range(136)]
        self.mean, self.var = (net[f"stats.p{i}"].float() for i in (136, 137))
        self.device = device
        self._lock = threading.Lock()

    @torch.inference_mode()
    def _forward(self, x):
        params = iter(self.p)

        def conv(x, stride=1, pad=0, act=True):
            w, b = next(params), next(params)
            groups = x.shape[1] // w.shape[1]  # >1 for grouped/depthwise layers
            x = F.conv2d(x, w, b, stride, pad, groups=groups)
            return F.prelu(x, next(params).flatten()) if act else x

        def block(x, stride):
            y = conv(x)
            y = conv(y, stride, 1)
            return conv(y, act=False)

        x = conv(x, 2, 1)
        x = conv(x, 1, 1)
        for residuals in (4, 6, 2):  # downsample, then residual blocks
            x = block(x, 2)
            for _ in range(residuals):
                x = x + block(x, 1)
        x = conv(x)  # 1x1 to 512 channels
        x = conv(x)  # 1x1 to 64 channels
        x = F.linear(x.flatten(1), next(params), next(params))
        gamma, beta = next(params), next(params)
        return (x - self.mean) / torch.sqrt(self.var + 1e-5) * gamma + beta

    @staticmethod
    def align(image_bgr, landmarks):
        """Umeyama similarity alignment to the ArcFace 112x112 five-point template."""
        source = np.asarray(landmarks, dtype=np.float64)
        if source.shape != (5, 2) or not np.isfinite(source).all():
            raise ValueError("Five finite landmarks are required for face alignment")
        destination = TEMPLATE.astype(np.float64)
        source_mean = source.mean(axis=0)
        destination_mean = destination.mean(axis=0)
        source_centered = source - source_mean
        destination_centered = destination - destination_mean
        covariance = destination_centered.T @ source_centered / source.shape[0]
        u, singular_values, vt = np.linalg.svd(covariance)
        correction = np.eye(2, dtype=np.float64)
        if np.linalg.det(u) * np.linalg.det(vt) < 0:
            correction[-1, -1] = -1
        variance = float(np.sum(source_centered ** 2) / source.shape[0])
        if variance <= 1e-12:
            raise ValueError("Face landmarks have insufficient spatial spread")
        rotation = u @ correction @ vt
        scale = float(np.sum(singular_values * np.diag(correction)) / variance)
        translation = destination_mean - scale * rotation @ source_mean
        matrix = np.column_stack((scale * rotation, translation)).astype(np.float32)
        return cv2.warpAffine(image_bgr, matrix, (112, 112))

    @torch.inference_mode()
    def embed_batch(self, faces_bgr):
        """Embed several BGR face crops in two batched original/flip passes."""
        if len(faces_bgr) == 0:
            return np.empty((0, 512), dtype=np.float32)
        rgb_faces = []
        for face_bgr in faces_bgr:
            if face_bgr is None or face_bgr.size == 0:
                raise ValueError("Empty face image")
            rgb_faces.append(cv2.cvtColor(cv2.resize(face_bgr, (112, 112)), cv2.COLOR_BGR2RGB))
        batch = np.stack(rgb_faces).astype(np.float32)
        batch = (batch - 127.5) / 127.5
        x = torch.from_numpy(batch.transpose(0, 3, 1, 2).copy()).to(self.device)
        mirrored = torch.flip(x, dims=[3])
        with self._lock:
            original_embedding = F.normalize(self._forward(x), dim=1)
            mirrored_embedding = F.normalize(self._forward(mirrored), dim=1)
        return F.normalize(original_embedding + mirrored_embedding, dim=1).cpu().numpy()

    def embed(self, face_bgr):
        """One face image (BGR, uint8) -> L2-normalised 512-d vector."""
        return self.embed_batch([face_bgr])[0]

    @staticmethod
    def match(embedding, gallery, threshold):
        """gallery: {student_id: [embeddings]}. Returns identity, similarity, status."""
        best_id, best = None, -1.0
        for student_id, vectors in gallery.items():
            score = max((float(np.dot(embedding, v)) for v in vectors), default=-1.0)
            if score > best:
                best_id, best = student_id, score
        known = best_id is not None and best >= threshold
        return {"student_id": best_id if known else None,
                "similarity": best if best_id is not None else None,
                "best_student_id": best_id,
                "status": "recognized" if known else "unknown"}
