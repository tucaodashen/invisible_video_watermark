"""Offline conversion of trusted IVW protocol 4/5 files. Never unpickle objects."""

import argparse
from pathlib import Path
import pickletools

from BasicSystem import const
from modules import metadata
from modules.metadata import require


def parse(raw):
    # Read only primitive values and the integer values of known IVW enums.
    # No imports, lookups or calls are performed on behalf of the file.
    stack, marks, memo = [], [], []
    enums = {e.__name__: e for e in metadata.ENUMS.values()}
    for op, arg, pos in pickletools.genops(raw):
        name = op.name
        require(len(marks) < 16 and len(stack) <= 8192 and len(memo) < 500_000)
        if name == "PROTO":
            require(pos == 0 and arg in (4, 5))
        elif name == "FRAME":
            continue
        elif name == "MARK":
            marks.append(len(stack))
        elif name == "MEMOIZE":
            memo.append(stack[-1])
        elif name in ("BINGET", "LONG_BINGET"):
            value = memo[arg]
            require(isinstance(value, (str, int)) or value in enums.values())
            stack.append(value)
        elif name in ("SHORT_BINUNICODE", "BINUNICODE", "BININT", "BININT1", "BININT2", "LONG1"):
            require(isinstance(arg, int) or len(arg) <= 65536)
            stack.append(arg)
        elif name in ("NONE", "NEWTRUE", "NEWFALSE", "EMPTY_DICT", "EMPTY_LIST"):
            stack.append(
                dict(NONE=None, NEWTRUE=True, NEWFALSE=False, EMPTY_DICT={}, EMPTY_LIST=[])[name]
            )
        elif name in ("SETITEMS", "APPENDS", "SETITEM", "APPEND"):
            start = marks.pop() if name.endswith("S") else len(stack) - (2 if name == "SETITEM" else 1)
            require(start > 0)
            target = stack[start - 1]
            items = stack[start:]
            del stack[start:]
            if name.startswith("SET"):
                require(type(target) is dict and len(items) % 2 == 0)
                for k, v in zip(items[::2], items[1::2]):
                    require(type(k) is str and k not in target)
                    target[k] = v
            else:
                require(type(target) is list)
                target.extend(items)
        elif name in ("TUPLE1", "TUPLE2"):
            n = int(name[-1])
            require(len(stack) >= n and all(type(v) is int for v in stack[-n:]))
            stack[-n:] = [tuple(stack[-n:])]
        elif name == "STACK_GLOBAL":
            key = stack.pop()
            require(stack.pop() == "BasicSystem.const" and key in enums)
            stack.append(enums[key])
        elif name == "REDUCE":
            values = stack.pop()
            enum = stack.pop()
            require(enum in enums.values() and type(values) is tuple and len(values) == 1)
            require(values[0] in {e.value for e in enum})
            stack.append(values[0])
        elif name == "STOP":
            require(not marks and len(stack) == 1 and type(stack[0]) is dict and pos + 1 == len(raw))
            return stack[0]
        else:
            raise ValueError("不支持的历史数据结构")
    raise ValueError("文件不完整")


def convert(source, destination, frames=None):
    require(Path(destination).suffix.lower() == ".json")
    with Path(source).open("rb") as handle:
        raw = handle.read(metadata.MAX_BYTES + 1)
    require(len(raw) <= metadata.MAX_BYTES)
    data = parse(raw)
    require(data.get("version") in const.COMPATIBLE_VERSIONS)
    if frames is None:
        data["version"] = const.__version__
        metadata.preset(data)
    else:
        points = data["sample_list"]
        require(type(points) is list and all(type(i) is int for i in points))
        data["sample_list"] = sorted(set(points))
        fields = []
        for item in data["attachment_data"]:
            require(type(item) is dict)
            if item not in fields:
                fields.append(item)
                require(len(fields) <= 64)
        data["attachment_data"] = fields
        metadata.recovery(data, frames)
    metadata.write(destination, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="仅转换自己可信的旧预设或恢复文件")
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("--video", help="恢复文件必须指定对应视频，省略时按预设转换")
    args = parser.parse_args()
    from modules.VideoProcessor import get_frame_count

    convert(args.source, args.destination, get_frame_count(args.video) if args.video else None)
