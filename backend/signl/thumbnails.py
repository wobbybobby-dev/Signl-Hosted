"""Thumbnail scorer: a CNN that judges cover images (photos, carousel covers, Reel covers).

How it works (transfer learning):
  1. A ResNet-18 pretrained on ImageNet turns each cover into a 512-number "embedding"
     (what's in the picture: faces, instruments, stage lights, text, food...).
  2. A ridge regression learns, from the creator's own posts, which embeddings go with
     posts that beat their usual (target = log of the post's lift: reach, saves, shares).
  3. Because the regression sits right after ResNet's global average pooling, its weights
     can be projected back onto the last convolutional layer: a Class Activation Map
     showing WHERE in the image the model is looking. That's the heatmap the app shows.

Small data is the norm (a creator has tens to hundreds of posts), which is why the CNN
is frozen and only the light regression on top is trained. Fine-tuning the whole
network needs thousands of images and would overfit here.

PyTorch is optional: without it, these features say how to install it.
"""
import base64
import importlib.util
import io
import os

import numpy as np

from .media import MEDIA_DIR, existing

EMB_DIR = os.path.abspath(os.path.join(MEDIA_DIR, "emb"))
MIN_IMAGES = 20
_net = {"model": None, "pretrained": None}
_cache = {}


def torch_available():
    return importlib.util.find_spec("torch") is not None and importlib.util.find_spec("torchvision") is not None


def _load(pretrained=True):
    """ResNet-18 with the classifier removed. Downloads ImageNet weights once (~45 MB)."""
    if _net["model"] is not None and _net["pretrained"] == pretrained:
        return _net["model"]
    import torch
    import torchvision

    weights = torchvision.models.ResNet18_Weights.DEFAULT if pretrained else None
    m = torchvision.models.resnet18(weights=weights)
    m.eval()
    body = torch.nn.Sequential(*list(m.children())[:-2])  # up to layer4: (512, 7, 7) feature maps
    _net.update(model=body, pretrained=pretrained)
    return body


def _prep(img):
    import torch
    from PIL import Image

    if not isinstance(img, Image.Image):
        img = Image.open(img)
    img = img.convert("RGB")
    w, h = img.size
    s = min(w, h)  # centre square crop: Instagram grid shape
    img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((224, 224))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    return img, torch.tensor(arr.transpose(2, 0, 1))[None]


def feature_maps(img, pretrained=True):
    import torch

    net = _load(pretrained)
    pil, x = _prep(img)
    with torch.no_grad():
        fmap = net(x)[0].numpy()  # (512, 7, 7)
    return pil, fmap


def embed(img, pretrained=True):
    _, fmap = feature_maps(img, pretrained)
    return fmap.mean(axis=(1, 2))  # global average pool -> 512


def post_embedding(post_id, pretrained=True):
    """Cached embedding for a stored post cover, or None if there is no image."""
    os.makedirs(EMB_DIR, exist_ok=True)
    cache = os.path.join(EMB_DIR, f"{post_id}{'' if pretrained else '_raw'}.npy")
    if os.path.exists(cache):
        return np.load(cache)
    path = existing("posts", post_id)
    if not path:
        return None
    try:
        v = embed(path, pretrained)
    except Exception:
        return None
    np.save(cache, v)
    return v


def simple_stats(pil):
    """Plain-language image properties shown next to the score."""
    a = np.asarray(pil.convert("RGB"), dtype=np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    brightness = float(a.mean() / 255)
    rg, yb = r - g, 0.5 * (r + g) - b
    colourful = float((np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)) / 100)
    contrast = float(a.mean(axis=2).std() / 128)
    return {"brightness": round(brightness, 2), "colourfulness": round(min(colourful, 1.5), 2), "contrast": round(contrast, 2)}


# ------------------------------------------------------------------ training

def train(post_rows, pretrained=True):
    """post_rows: list of (post_id, timestamp, lift). Returns a model dict or a reason it can't train."""
    from sklearn.linear_model import RidgeCV

    rows = []
    for pid, ts, lift in post_rows:
        v = post_embedding(pid, pretrained)
        if v is not None:
            rows.append((ts, pid, v, float(np.log(max(lift, 0.05)))))
    if len(rows) < MIN_IMAGES:
        return {"available": False, "images": len(rows),
                "message": f"Needs at least {MIN_IMAGES} posts with cover images; found {len(rows)}. "
                           "Connect a real account (demo accounts have no images) and sync."}
    rows.sort(key=lambda r: r[0])
    X = np.stack([r[2] for r in rows])
    y = np.array([r[3] for r in rows])
    ids = [r[1] for r in rows]
    cut = int(len(rows) * 0.8)
    alphas = np.logspace(-1, 4, 12)
    m = RidgeCV(alphas=alphas).fit(X[:cut], y[:cut])
    pred = m.predict(X[cut:])
    mae = float(np.mean(np.abs(pred - y[cut:])))
    base = float(np.mean(np.abs(np.median(y[:cut]) - y[cut:])))
    # ranking quality: does it put the better of two test covers first?
    pairs = [(i, j) for i in range(len(pred)) for j in range(i + 1, len(pred)) if y[cut + i] != y[cut + j]]
    order_acc = float(np.mean([(pred[i] > pred[j]) == (y[cut + i] > y[cut + j]) for i, j in pairs])) if pairs else None
    final = RidgeCV(alphas=alphas).fit(X, y)
    return {"available": True, "model": final, "X": X, "y": y, "ids": ids, "n": len(rows), "test_n": len(rows) - cut,
            "eval": {"mae": round(mae, 3), "baseline_mae": round(base, 3),
                     "typical_error_pct": round((np.exp(mae) - 1) * 100), "baseline_error_pct": round((np.exp(base) - 1) * 100),
                     "beats_baseline": mae < base,
                     "pair_order_accuracy": round(order_acc * 100) if order_acc is not None else None},
            "pretrained": pretrained}


def cached_train(key, post_rows, pretrained=True):
    k = (key, len(post_rows), sum(r[0] for r in post_rows) if post_rows else 0, pretrained)
    if k not in _cache:
        if len(_cache) > 50:
            _cache.clear()
        _cache[k] = train(post_rows, pretrained)
    return _cache[k]


def summary(info):
    if not info.get("available"):
        return {k: v for k, v in info.items() if k in ("available", "images", "message")}
    return {"available": True, "images": info["n"], "test_n": info["test_n"], "eval": info["eval"],
            "pretrained": info["pretrained"]}


# ------------------------------------------------------------------ scoring

def cam_png(pil, fmap, weights):
    """Class Activation Map: weight each of the 512 feature maps by the regression weight, sum,
    upsample to the image, and blend a heat colour over it. Returns a PNG data URL."""
    from PIL import Image

    cam = np.tensordot(weights, fmap, axes=(0, 0))  # (7, 7)
    cam = cam - cam.min()
    cam = cam / (cam.max() or 1.0)
    heat = Image.fromarray(np.uint8(cam * 255)).resize(pil.size, Image.BICUBIC)
    h = np.asarray(heat, dtype=np.float32) / 255.0
    colour = np.stack([np.clip(1.6 * h, 0, 1), np.clip(1.6 * h - 0.6, 0, 1) * 0.55, (1 - h) * 0.45], axis=2) * 255
    base = np.asarray(pil.convert("RGB"), dtype=np.float32)
    alpha = (0.15 + 0.55 * h)[..., None]
    out = Image.fromarray(np.uint8(base * (1 - alpha) + colour * alpha))
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def score_images(info, files, user_post_lift):
    """files: list of (name, file-like). Returns ranked covers with predicted lift, look-alikes and heatmaps."""
    m = info["model"]
    X, ids = info["X"], info["ids"]
    norms = np.linalg.norm(X, axis=1) + 1e-9
    results = []
    for name, f in files:
        pil, fmap = feature_maps(f, info["pretrained"])
        v = fmap.mean(axis=(1, 2))
        lift = float(np.exp(m.predict(v[None])[0]))
        sims = X @ v / (norms * (np.linalg.norm(v) + 1e-9))
        own = [i for i in np.argsort(-sims) if ids[i] in user_post_lift][:3]
        alike = [{"post_id": ids[i], "similarity": round(float(sims[i]), 2), "lift": round(user_post_lift[ids[i]], 2)} for i in own]
        results.append({"name": name, "predicted_lift": round(lift, 2), "stats": simple_stats(pil), "look_alikes": alike,
                        "heatmap": cam_png(pil, fmap, m.coef_)})
    results.sort(key=lambda r: r["predicted_lift"], reverse=True)
    for rank, r in enumerate(results, 1):
        r["rank"] = rank
        alike = r["look_alikes"]
        if alike:
            avg = np.mean([a["lift"] for a in alike])
            r["why"] = (f"Looks most like {len(alike)} of your past posts that averaged {avg:.2f}x your usual. "
                        f"Brightness {r['stats']['brightness']:.2f}, colourfulness {r['stats']['colourfulness']:.2f}.")
        else:
            r["why"] = "No close look-alikes among your posts yet."
    return results
