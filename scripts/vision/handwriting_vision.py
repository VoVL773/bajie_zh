"""Extract light chalk strokes from the web board, without knowing the target label."""
import base64
import io

import numpy as np
from PIL import Image
from scipy import ndimage

PIPELINE = 'chalk-mask-v1'


def extract_character(image):
    """Return a white 768px square with black ink, plus extraction metadata.

    Keep separate stroke components; selecting just the largest would lose the
    two inner strokes of 月. Do not infer, reconnect or redraw missing strokes.
    """
    gray = np.asarray(image.convert('L'))
    mask = gray > 145
    labels, count = ndimage.label(mask, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel())
    keep = sizes >= 4
    keep[0] = False
    mask = keep[labels]
    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError('先在黑板上写一个字吧')
    bounds = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    x0, y0, x1, y1 = bounds
    # Use the binary mask itself, not the inverted green board photograph.
    ink = Image.fromarray(np.where(mask[y0:y1, x0:x1], 0, 255).astype('uint8'))
    scale = 640 / max(ink.size)
    ink = ink.resize(tuple(max(1, round(v * scale)) for v in ink.size), Image.Resampling.LANCZOS)
    normalized = Image.new('L', (768, 768), 255)
    normalized.paste(ink, ((768 - ink.width) // 2, (768 - ink.height) // 2))
    metadata = {'pipeline': PIPELINE, 'bbox': list(bounds),
                'components': int(np.count_nonzero(keep)), 'input_size': list(image.size),
                'output_size': [768, 768], 'foreground_pixels': int(mask.sum())}
    return normalized.convert('RGB'), metadata


def encode_png(image):
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()
