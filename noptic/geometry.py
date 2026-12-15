"""Frame geometry of the NOPTIC FPGA video stream (after FTDI status bytes are stripped).

Determined empirically from captures (see NOPTIC_HANDOFF.md, "Verified stream structure"):

    frame = ROWS_PER_FRAME rows of STRIDE bytes
    row 0          all zero                          -> frame sync
    row 1          zero except the last content byte -> header / blanking
    rows 2..255    image rows (254 rows)
    in every row   bytes 0..17 and 343..509 are zero padding;
                   bytes 18..342 carry data, and byte 342 of row n repeats
                   byte 18 of row n+1, so 19..341 (+342) is the unique pixel span.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Geometry:
    stride: int = 510            # bytes per row
    rows_per_frame: int = 256    # rows per transmitted frame, including sync + header
    sync_rows: int = 1           # leading all-zero rows
    header_rows: int = 1         # rows after sync that carry no image
    content_x: tuple = (18, 343) # [start, end) of non-padding bytes within a row
    crop_x: tuple = (19, 342)    # [start, end) of displayed pixels within a row
    header_zero_bytes: int = 300 # leading bytes of the header row that must be zero to accept sync

    @property
    def frame_bytes(self) -> int:
        return self.stride * self.rows_per_frame

    @property
    def image_rows(self) -> int:
        return self.rows_per_frame - self.sync_rows - self.header_rows

    @property
    def width(self) -> int:
        return self.crop_x[1] - self.crop_x[0]

    @property
    def height(self) -> int:
        return self.image_rows


DEFAULT = Geometry()
