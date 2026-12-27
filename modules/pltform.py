from functools import lru_cache
import cpuinfo
from BasicSystem.log_client import get_logger

logger = get_logger("pltform")


def get_nvidia_gpu():
    import shutil
    import subprocess

    executable = shutil.which("nvidia-smi")
    if not executable:
        return {}
    try:
        output = subprocess.check_output(
            [executable, "--query-gpu=name", "--format=csv,noheader"],
            stderr=subprocess.DEVNULL, text=True, timeout=3,
        )
        return {name.strip(): "nvidia" for name in output.splitlines() if name.strip()}
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}


@lru_cache(maxsize=1)
def get_render_devices():
    device_list = {}

    # 1. 获取 CPU 信息
    try:
        info = cpuinfo.get_cpu_info()
        device_list.update({info.get('brand_raw', '未知'): "cpu"})
    except Exception as e:
        logger.error(f"CPU信息获取失败: {e}")
        device_list.update({"Unknown CPU": "cpu"})

    try:
        from pyadl import ADLManager

        instance = ADLManager.getInstance()
        if instance:
            devices = instance.getDevices()
            for device in devices:
                adapter_name = str(device.adapterName).replace("b'", "").replace("'", "")
                if "AMD" in adapter_name.upper():
                    device_list.update({adapter_name: "amd"})
    except Exception as e:
        logger.warning(f"AMD 设备检测跳过 (可能无AMD显卡或驱动): {e}")

    device_list.update(get_nvidia_gpu())

    logger.info(f"获取到渲染设备列表: {device_list}", tags="pltform:get_render_devices")
    return device_list


if __name__ == "__main__":
    devices = get_render_devices()
    for name, dev_type in devices.items():
        print(f"设备: {name} | 类型: {dev_type}")