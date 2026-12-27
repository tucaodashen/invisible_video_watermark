"""Decode by display order. PTS is not a frame index."""

from fractions import Fraction
import av
import numpy as np


def pixels_of(frame):
    pixels = frame.to_ndarray(format="bgr24")
    rotation = getattr(frame, "rotation", 0)
    if rotation % 360:
        if rotation % 90:
            raise ValueError("仅支持 90 度整数倍旋转")
        pixels = np.ascontiguousarray(np.rot90(pixels, int(rotation / 90)))
    return pixels


def frames(video_path, indices=None, *, marked=None, ordered=False):
    """Use a single cursor for validated, strictly increasing recovery indices."""
    targets = None
    if indices is not None:
        targets = iter(indices if ordered else sorted({i for i in indices if i >= 0}))
        target = next(targets, None)
        if target is None:
            return
    with av.open(str(video_path)) as container:
        stream = container.streams.video[0]
        rate = stream.average_rate or stream.guessed_rate or Fraction(30)
        for index, frame in enumerate(container.decode(stream)):
            if targets is not None and index != target:
                continue
            if marked is not None and index not in marked and not getattr(frame, "rotation", 0):
                pixels = frame
            else:
                pixels = pixels_of(frame)
            timestamp = frame.pts * frame.time_base if frame.pts is not None else index / rate
            yield index, timestamp, pixels
            if targets is not None:
                target = next(targets, None)
                if target is None:
                    break


def extract_video_frames(video_path, frame_indices):
    indices = list(frame_indices)
    found = {i: img for i, _, img in frames(video_path, indices)}
    return [found.get(i) for i in indices]
