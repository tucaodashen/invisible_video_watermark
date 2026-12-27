"""Snapshot a session for the error dialog, including legacy worker tags."""

from collections import defaultdict


class LogProcessor:
    def __init__(self, log_file):
        self._records = []
        self._tasks = defaultdict(dict)
        with open(log_file, "rb") as stream:
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                fields = line.split("|", 3)
                if len(fields) != 4:
                    continue
                tag = fields[2].strip()
                source, _, detail = tag.partition(":")
                task = worker = None
                if source == "main":
                    group = "main"
                elif tag.startswith(("ProcessUnit:ProcessUnit:", "ExtractUnit:ExtractUnit:")):
                    group = source
                    task = detail.partition(":")[2]
                elif tag.startswith(("Slice:Slice:", "ExtractUnit:ExtractSlice:")):
                    group = "ProcessUnit" if source == "Slice" else "ExtractUnit"
                    task, _, worker = detail.partition(":")[2].rpartition(":")
                else:
                    continue
                if task:
                    self._tasks[group][task] = None
                self._records.append((group, task, worker, fields[1].strip().lower(), line))

    def _select(self, group, task, levels, process):
        return [
            line for origin, name, worker, level, line in self._records
            if origin == group and level in levels
            and (task is None or task == name)
            and (worker is None or not int(process) or worker == str(process))
        ]

    def output_process_unit_logs(self, task, level, process):
        return self._select("ProcessUnit", task, level, process)

    def output_extract_unit_logs(self, task, level, process):
        return self._select("ExtractUnit", task, level, process)

    def output_main_process_logs(self, level):
        return self._select("main", None, level, 0)

    def get_all_embed_task(self):
        return list(self._tasks["ProcessUnit"])

    def get_all_extract_task(self):
        return list(self._tasks["ExtractUnit"])
