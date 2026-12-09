"""Explicitly add a virtual 32-channel timing card and an external observer."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ctrl.device_manager import DeviceClient, DeviceSpec
from ctrl.device_manager.catalog import editable_spec


def example_devices():
    channels = {f"do_{i}": {"kind": "digital_output", "number": i, "name": f"DO {i:02d}"}
                for i in range(24)}
    channels.update({
        f"ao_{i}": {"kind": "analog_output", "number": i, "name": f"AO {i:02d}",
                    "minimum": -10, "maximum": 10} for i in range(8)
    })
    return [
        DeviceSpec("timing_demo", "时序卡 · 虚拟", "ctrl/device_manager/sim.py", category="时序设备",
                   kind="timing",
                   endpoint={"transport": "sim", "name": "timing-demo"},
                   channels=channels, settings={"timing": {"role": "virtual_grid",
                                                          "resolution_ns": 1000, "span_ns": 20_000}}),
        DeviceSpec("observer_demo", "Detector · 示例", "", category="外部程序",
                   kind="independent", endpoint={"transport": "none"}, status_source="detector"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", type=Path, help="目标虚拟设备服务的 endpoint.json")
    args = parser.parse_args()
    client = DeviceClient.from_endpoint(args.endpoint)
    document = client.call("registry")
    devices = example_devices()
    existing = {record["id"] for record in document["devices"]}
    if existing.intersection(item.id for item in devices):
        parser.error("目标服务已有示例 ID")
    for spec in devices:
        if spec.category not in document["categories"]:
            document["categories"].append(spec.category)
        document["devices"].append(editable_spec(spec))
    receipt = client.execute("registry_apply", {"document": document, "reason": "载入虚拟时序卡示例"})
    if receipt["status"] != "completed":
        parser.exit(1, str(receipt["error"]) + "\n")
    print(f"已登记两台示例设备。注册版本 {receipt['result']['registry_revision']}。")


if __name__ == "__main__":
    main()
