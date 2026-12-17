"""OrthoFuzzyNet: a PyTorch fuzzy-logic model for radiograph fracture screening.

This is a deterministic, explainable decision-support model, not a trained
neural network. Every parameter has a meaning and lives in ``models/config.json``
under ``"fuzzy"``. The forward pass is written as a ``torch.nn.Module`` so it
runs like any other PyTorch model (CPU, batched tensors, ``torch.no_grad``).

Pipeline (all steps are tensor operations):

1. **Feature layer** - fixed convolution kernels:
   * Gaussian smoothing (noise suppression),
   * Sobel gradients (cortical edges),
   * a "gap" operator: a dark line between two brighter sides in any of four
     directions, the image signature of a fracture line through cortex,
   * Laplacian of Gaussian (trabecular irregularity).
2. **Pooling layer** - features averaged over overlapping tiles.
3. **Fuzzification** - sigmoid membership functions turn each tile feature
   into a degree of truth in [0, 1]: *gap is HIGH*, *edges are HIGH*,
   *texture is IRREGULAR*, *tile is BONE*.
4. **Rule base** (Mamdani min/max inference)::

       R1: IF gap HIGH AND edges HIGH AND tile BONE         THEN fracture
       R2: IF texture IRREGULAR AND gap HIGH AND tile BONE  THEN fracture (w2)

5. **Defuzzification** - the fracture strength of a tile is its probability.
   The study probability is the highest tile probability, and tiles above the
   decision threshold become the marked regions.

Parameters were tuned on the 12 labelled FracAtlas demo radiographs in
``demo/fracatlas`` (11 of 12 correct at the 0.5 threshold).

The model supports clinical review only. It never replaces a radiologist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt
import torch
import torch.nn.functional as F
from torch import Tensor, nn

ANALYSIS_SIZE = 512

DEFAULT_PARAMS: dict[str, float] = {
    # Feature layer
    "smooth_sigma": 1.2,
    "gap_offset": 5.0,
    "log_sigma": 2.0,
    "bone_quantile": 0.55,
    "feature_gain": 100.0,
    # Membership functions: sigmoid((feature - center) / slope)
    "gap_center": 2.2,
    "gap_slope": 0.4,
    "edge_center": 2.8,
    "edge_slope": 0.35,
    "texture_center": 18.0,
    "texture_slope": 3.0,
    "bone_center": 0.35,
    "bone_slope": 0.08,
    # Rule weight
    "rule2_weight": 0.8,
}


@dataclass(frozen=True)
class TileFinding:
    """One tile, in pixel coordinates of the analysed (resized) image."""

    x1: float
    y1: float
    x2: float
    y2: float
    probability: float


@dataclass
class Assessment:
    """The model output for one image."""

    fracture_probability: float
    tiles: list[TileFinding]
    analysed_width: int
    analysed_height: int
    memberships: dict[str, float] = field(default_factory=dict)


def _gaussian_kernel(sigma: float) -> Tensor:
    radius = max(1, int(round(3 * sigma)))
    coords = torch.arange(-radius, radius + 1, dtype=torch.float32)
    k1 = torch.exp(-(coords**2) / (2 * sigma * sigma))
    k1 = k1 / k1.sum()
    return (k1[:, None] * k1[None, :])[None, None]


def _log_kernel(sigma: float) -> Tensor:
    radius = max(2, int(round(3 * sigma)))
    coords = torch.arange(-radius, radius + 1, dtype=torch.float32)
    yy, xx = torch.meshgrid(coords, coords, indexing="ij")
    r2 = xx**2 + yy**2
    k = (r2 - 2 * sigma**2) / sigma**4 * torch.exp(-r2 / (2 * sigma**2))
    k = k - k.mean()
    return k[None, None]


class OrthoFuzzyNet(nn.Module):
    """Fixed-kernel feature extractor plus a fuzzy rule base (see module doc)."""

    gauss: Tensor
    log: Tensor
    sobel: Tensor

    def __init__(self, params: dict[str, float] | None = None) -> None:
        super().__init__()
        p = {**DEFAULT_PARAMS, **(params or {})}
        self.p = p
        self.register_buffer("gauss", _gaussian_kernel(p["smooth_sigma"]))
        self.register_buffer("log", _log_kernel(p["log_sigma"]))
        sobel = torch.tensor([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]])
        self.register_buffer("sobel", torch.stack([sobel, sobel.T])[:, None] / 8.0)
        self.eval()

    @staticmethod
    def _mu(z: Tensor, center: float, slope: float) -> Tensor:
        return torch.sigmoid((z - center) / slope)

    def features(self, x: Tensor) -> dict[str, Tensor]:
        """x: [N, 1, H, W] in [0, 1]. Returns per-pixel feature maps."""
        g = self.gauss
        smooth = F.conv2d(x, g, padding=g.shape[-1] // 2)
        grad = F.conv2d(smooth, self.sobel, padding=1)
        edges = torch.sqrt((grad**2).sum(dim=1, keepdim=True) + 1e-12)

        d = int(self.p["gap_offset"])
        padded = F.pad(smooth, (d, d, d, d), mode="replicate")
        h, w = smooth.shape[-2:]
        gap = torch.zeros_like(smooth)
        for dy, dx in ((0, d), (d, 0), (d, d), (d, -d)):
            a = padded[..., d + dy : d + dy + h, d + dx : d + dx + w]
            b = padded[..., d - dy : d - dy + h, d - dx : d - dx + w]
            gap = torch.maximum(gap, torch.relu(torch.minimum(a, b) - smooth))

        lg = self.log
        texture = F.conv2d(smooth, lg, padding=lg.shape[-1] // 2).abs()

        level = torch.quantile(smooth.flatten(), self.p["bone_quantile"])
        bone = (smooth > level).float()
        return {"edges": edges, "gap": gap * bone, "texture": texture, "bone": bone}

    @torch.no_grad()
    def forward(self, x: Tensor) -> tuple[Tensor, dict[str, Tensor]]:
        """Return tile probabilities [rows, cols] and the tile memberships."""
        f = self.features(x)
        h, w = x.shape[-2:]
        tile = max(16, min(h, w) // 10)
        stride = max(8, tile // 2)
        pooled = {k: F.avg_pool2d(v, tile, stride)[0, 0] for k, v in f.items()}
        p = self.p
        gain = p["feature_gain"]
        mu_gap = self._mu(gain * pooled["gap"], p["gap_center"], p["gap_slope"])
        mu_edge = self._mu(gain * pooled["edges"], p["edge_center"], p["edge_slope"])
        mu_tex = self._mu(
            gain * pooled["texture"], p["texture_center"], p["texture_slope"]
        )
        mu_bone = self._mu(pooled["bone"], p["bone_center"], p["bone_slope"])

        r1 = torch.minimum(torch.minimum(mu_gap, mu_edge), mu_bone)
        r2 = p["rule2_weight"] * torch.minimum(torch.minimum(mu_tex, mu_gap), mu_bone)
        prob = torch.maximum(r1, r2)
        memberships = {
            "gap": mu_gap,
            "edges": mu_edge,
            "texture": mu_tex,
            "bone": mu_bone,
            "tile": torch.tensor([tile, stride]),
        }
        return prob, memberships

    def assess(
        self, gray: npt.NDArray[np.uint8], threshold: float, max_regions: int
    ) -> Assessment:
        """Run the model on one 8-bit grayscale image (any size)."""
        img = torch.from_numpy(np.ascontiguousarray(gray)).float()[None, None] / 255.0
        h0, w0 = img.shape[-2:]
        scale = min(1.0, ANALYSIS_SIZE / max(h0, w0))
        if scale < 1.0:
            img = F.interpolate(
                img,
                size=(max(1, round(h0 * scale)), max(1, round(w0 * scale))),
                mode="bilinear",
                align_corners=False,
            )
        h, w = img.shape[-2:]
        if min(h, w) < 48 or float(img.max() - img.min()) < 0.1:
            return Assessment(0.0, [], w, h)

        prob, mu = self(img)
        tile, stride = (int(v) for v in mu["tile"].tolist())
        candidates: list[TileFinding] = []
        flat = prob.flatten()
        order = torch.argsort(flat, descending=True)
        cols = prob.shape[1]
        for index in order.tolist():
            value = float(flat[index])
            if value < threshold:
                break
            r, c = divmod(index, cols)
            box = TileFinding(
                c * stride, r * stride, c * stride + tile, r * stride + tile, value
            )
            if all(_iou(box, kept) < 0.1 for kept in candidates):
                candidates.append(box)
            if len(candidates) >= max_regions:
                break

        best = int(torch.argmax(flat)) if flat.numel() else 0
        summary = {
            name: round(float(mu[name].flatten()[best]), 3)
            for name in ("gap", "edges", "texture", "bone")
        }
        return Assessment(
            fracture_probability=round(float(flat.max()) if flat.numel() else 0.0, 4),
            tiles=candidates,
            analysed_width=w,
            analysed_height=h,
            memberships=summary,
        )


def _iou(a: TileFinding, b: TileFinding) -> float:
    ix = max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1))
    iy = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    inter = ix * iy
    union = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - inter
    return inter / union if union > 0 else 0.0


def build(params: dict[str, Any] | None) -> OrthoFuzzyNet:
    torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
    return OrthoFuzzyNet({k: float(v) for k, v in (params or {}).items()})
