import os
import random
from modules.GenerateVideo import add_audio_to_video as add_audio_to_video

from modules.image_io import write_image
from BasicSystem import const


def slice_list(target_list, per_len):
    """
    slice list into per_len parts
    :param target_list:
    :param per_len:
    :return:
    """
    sl_inde = []
    liust_len = len(target_list)
    full_times = liust_len // per_len
    remain_len = liust_len % per_len
    if remain_len == 0:
        for i in range(full_times):
            sl_inde.append(target_list[i * per_len : (i + 1) * per_len])
        return sl_inde
    else:
        for i in range(full_times):
            sl_inde.append(target_list[i * per_len : (i + 1) * per_len])
        sl_inde.append(target_list[full_times * per_len :])
        return sl_inde


def get_frame_count(path, checkpoint=None, *, allow_scan=True):
    import av

    with av.open(str(path)) as source:
        stream = source.streams.video[0]
        # AVI counts empty timing chunks as frames. Only schedule actual pictures.
        if stream.frames and source.format.name != "avi":
            return stream.frames
        if not allow_scan:
            return None
        total = 0
        for _ in source.decode(stream):
            if checkpoint:
                checkpoint()
            total += 1
        return total


get_count = get_frame_count


def sample_indices(total, times, extension, kind, manual=None):
    if total <= 0 or extension < 0:
        raise ValueError("无有效帧或延续值无效")
    if kind == const.SamplerType.FULL:
        return range(total)
    if kind == const.SamplerType.MANUAL:
        points = sorted({int(x) for x in str(manual).split(",")})
        if not points or points[0] < 0 or points[-1] >= total:
            raise ValueError(f"采样帧必须在 0 到 {total - 1} 之间")
    elif kind in (const.SamplerType.RANDOM, const.SamplerType.AVERAGE):
        if times <= 0:
            raise ValueError("采样数必须为正")
        count = min(total, times)
        if kind == const.SamplerType.RANDOM:
            points = sorted(random.sample(range(total), count))
        else:
            points = [i * total // count for i in range(count)]
    else:
        raise NotImplementedError("不支持的采样方式")
    result = []
    for start in points:
        first = max(start, result[-1] + 1) if result else start
        result.extend(range(first, min(start + extension + 1, total)))
    return result


def video_sampler(source_path, sampler_times, sampler_extension, sampler_type, manual=None):
    return sample_indices(
        get_frame_count(source_path), sampler_times, sampler_extension, sampler_type, manual
    )


def extract_frames(video_path, start_frame, end_frame, output_dir, formate="png", callback=None):
    from modules.PyAv import frames

    if start_frame < 0 or end_frame < start_frame:
        raise ValueError("无效帧范围")
    os.makedirs(output_dir, exist_ok=True)
    count = end_frame - start_frame + 1
    written = 0
    for i, _, image in frames(video_path, range(start_frame, end_frame + 1)):
        path = os.path.join(output_dir, f"frame_{i:06d}.{formate}")
        write_image(path, image)
        written += 1
        if callback:
            callback(written / count)
    if written != count:
        raise EOFError("视频帧不完整")


def extract_frame_by_index(video_path, frame_index, output_path):
    from modules.PyAv import extract_video_frames

    image = extract_video_frames(video_path, [frame_index])[0]
    if image is None:
        raise OSError("视频帧保存失败")
    write_image(output_path, image)


ffmpeg_extract_frames = extract_frames


def spitter(total_frame_count, split_size):
    if split_size <= 0 or total_frame_count < 0:
        raise ValueError("无效分片参数")
    return [
        (i, min(i + split_size, total_frame_count) - 1) for i in range(0, total_frame_count, split_size)
    ]

def worker_count(limit, samples, method):
    """Amortize spawn costs. Keep model inference in one process."""
    if method == const.WatermarkAlgorithm.TEXT_RIVAGAN:
        return 1
    per_worker = 12 if method == const.WatermarkAlgorithm.TEXT_FREQM else 2
    return max(1, min(limit, os.cpu_count() or 1, 32, samples // per_worker))
