
import numpy as np
from PIL import Image
from pathlib import Path

STRIDE = 510
HEIGHT = 256
FRAME_SIZE = STRIDE * HEIGHT

ROW_OFFSET = 63

data = np.fromfile(
    "noptic_payload.bin",
    dtype=np.uint8
)

data = data[ROW_OFFSET * STRIDE:]

frame_count = len(data) // FRAME_SIZE

frames = data[:frame_count * FRAME_SIZE].reshape(
    frame_count, HEIGHT, STRIDE
)

output = Path("frames")
output.mkdir(exist_ok=True)

for i, frame in enumerate(frames[:100]):
    pixels = frame[0:254, 18:343]

    # Automatic contrast enhancement
    low, high = np.percentile(pixels, [1, 99])

    if high > low:
        pixels = np.clip(
            (pixels.astype(np.float32) - low)
            * 255 / (high - low),
            0, 255
        ).astype(np.uint8)

    Image.fromarray(pixels).save(
        output / f"frame_{i:04d}.png"
    )

print(f"Total frames available: {frame_count}")
print("Images saved to frames/")
