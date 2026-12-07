"""Transport addresses, physical resource keys and identity evidence."""
from ipaddress import IPv6Address
import re

from .model import DeviceError, require


# Typical capabilities. A provider advertises what the installed adapter can
# actually enumerate. A port, model name, or gateway response is not a serial.
TRANSPORTS = {
    "vxi11": ("service", "device", "network"),
    "hislip": ("service", "device", "network"),
    "tcp_socket": ("none", "driver_specific", "network"),
    "usb_tmc": ("bus", "descriptor", "serial_if_present"),
    "usb_serial": ("ports", "adapter_only", "port_assignment"),
    "rs232": ("ports", "driver_specific", "port_assignment"),
    "rs485": ("ports", "driver_specific", "station_on_bus"),
    "gpib": ("probe", "driver_specific", "bus_address"),
    "ni_daq": ("vendor", "driver_specific", "host_configuration"),
    "gpib_board": ("vendor", "driver_specific", "host_configuration"),
    "gateway": ("gateway_only", "driver_specific", "gateway_configuration"),
    "sim": ("provider", "device", "simulated"),
    "none": ("none", "none", "not_applicable"),
    "unconfigured": ("none", "none", "unknown"),
    "legacy": ("none", "driver_specific", "unknown"),
}

_FIELDS = {
    "vxi11": (("host",), ("instrument",)),
    "hislip": (("host",), ("instrument",)),
    "tcp_socket": (("host", "port"), ()),
    "usb_tmc": (("vendor_id", "product_id", "serial"), ("interface",)),
    "usb_serial": (("port",), ()),
    "rs232": (("port",), ()),
    "rs485": (("port", "station"), ()),
    "gpib": (("board", "primary"), ("secondary",)),
    "ni_daq": (("device",), ()),
    "gpib_board": (("board",), ()),
    "gateway": (("gateway", "channel"), ()),
    "sim": (("name",), ()),
    "none": ((), ()),
    "unconfigured": ((), ()),
    "legacy": (("address",), ()),
}


def text(value, field, *, maximum=200):
    require(isinstance(value, str) and 0 < len(value.strip()) <= maximum
            and not any(ord(c) < 32 for c in value),
            "invalid_schema", f"{field} 必须为非空文本", field=field)
    return value.strip()


def _integer(value, lo, hi, field):
    require(type(value) is int and lo <= value <= hi, "invalid_endpoint",
            f"{field} 应为 {lo}–{hi} 的整数", field=field)
    return value


def _host(value):
    value = text(value, "host").lower().rstrip(".")
    if ":" in value:
        try:
            return str(IPv6Address(value.strip("[]")))
        except ValueError:
            require(False, "invalid_endpoint", "无效的 IPv6 地址", field="host")
    require(all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in value.split(".")), "invalid_endpoint", "无效的主机名", field="host")
    return value


def _serial_port(value):
    value = text(value, "port")
    match = re.fullmatch(r"COM([1-9][0-9]*)", value, re.IGNORECASE)
    require(match or value.startswith("/dev/"), "invalid_endpoint", "串口应为 COM 端口或 /dev/ 路径")
    return value.upper() if match else value


def normalize_endpoint(raw):
    require(isinstance(raw, dict) and isinstance(raw.get("transport"), str)
            and raw["transport"] in _FIELDS, "invalid_endpoint", "需要声明支持的传输形态")
    transport = raw["transport"]
    required, optional = map(set, _FIELDS[transport])
    require(required <= raw.keys() and raw.keys() <= required | optional | {"transport", "scope"},
            "invalid_endpoint", "端点字段和传输形态不匹配", transport=transport,
            required=sorted(required))
    require("scope" not in raw or transport not in {"none", "unconfigured"},
            "invalid_endpoint", "此传输形态没有地址作用域")
    out = {"transport": transport}
    if "scope" in raw:
        out["scope"] = text(raw["scope"], "scope").casefold()
    for key in (required | optional) & raw.keys():
        value = raw[key]
        if key == "host":
            value = _host(value)
        elif key == "port":
            value = (_integer(value, 1, 65535, key) if transport == "tcp_socket"
                     else _serial_port(value))
        elif key in {"board", "primary", "secondary", "station", "interface", "vendor_id", "product_id"}:
            lo, hi = {"station": (0, 255), "primary": (0, 30), "secondary": (0, 30),
                      "board": (0, 255), "interface": (0, 255),
                      "vendor_id": (0, 65535), "product_id": (0, 65535)}[key]
            value = _integer(value, lo, hi, key)
        else:
            value = text(value, key)
        out[key] = value
    if transport in {"vxi11", "hislip"}:
        out.setdefault("instrument", "inst0" if transport == "vxi11" else "hislip0")
    if transport == "usb_tmc":
        out.setdefault("interface", 0)
    return out


def legacy_endpoint(address):
    """Conservative conversion of old records. COM and unknown VISA syntax
    keep their original address until an operator supplies the transport."""
    if not address.strip():
        return {"transport": "unconfigured"}
    if address.startswith("sim://"):
        return normalize_endpoint({"transport": "sim", "name": address[6:]})
    return normalize_endpoint({"transport": "legacy", "address": address})


def endpoint_label(endpoint):
    transport = endpoint["transport"]
    if transport == "none":
        return "无命令通道"
    if transport == "unconfigured":
        return "命令地址未配置"
    if transport == "rs485":
        return f"{endpoint['port']} · 从站 {endpoint['station']}"
    return driver_address(endpoint)


def driver_address(endpoint):
    """Compatibility spelling for adapters receiving a DeviceSpec.address."""
    t = endpoint["transport"]
    if t in {"none", "unconfigured"}:
        return ""
    if t == "legacy":
        return endpoint["address"]
    if t == "sim":
        return "sim://" + endpoint["name"]
    if t in {"vxi11", "hislip"}:
        return f"TCPIP0::{endpoint['host']}::{endpoint['instrument']}::INSTR"
    if t == "tcp_socket":
        host = endpoint["host"]
        return f"{'[' + host + ']' if ':' in host else host}:{endpoint['port']}"
    if t in {"usb_serial", "rs232", "rs485"}:
        return endpoint["port"]
    if t == "usb_tmc":
        return ("USB0::{vendor_id:#06x}::{product_id:#06x}::{serial}::{interface}::INSTR"
                .format(**endpoint))
    if t == "gpib":
        secondary = f"::{endpoint['secondary']}" if "secondary" in endpoint else ""
        return f"GPIB{endpoint['board']}::{endpoint['primary']}{secondary}::INSTR"
    if t == "gpib_board":
        return f"GPIB{endpoint['board']}"
    if t == "ni_daq":
        return endpoint["device"]
    return f"{endpoint['gateway']}/{endpoint['channel']}"


def endpoint_key(endpoint):
    t = endpoint["transport"]
    if t in {"none", "unconfigured"}:
        return None
    scope = endpoint.get("scope", "local")
    if t == "legacy":
        equivalent = _legacy_equivalent(endpoint["address"], scope)
        if equivalent is not None:
            return endpoint_key(equivalent)
    if t in {"rs232", "usb_serial"}:
        return (scope, "serial", endpoint["port"])
    if t == "rs485":
        return (scope, "serial", endpoint["port"], endpoint["station"])
    if t == "ni_daq":
        return (scope, t, endpoint["device"].casefold())
    return (scope, t, *sorted((key, value) for key, value in endpoint.items()
                              if key not in {"transport", "scope"}))


def transport_resource(endpoint):
    """Physical sessions that must not be opened independently."""
    t = endpoint["transport"]
    scope = endpoint.get("scope", "local")
    if t in {"rs232", "usb_serial", "rs485"}:
        return (scope, "serial", endpoint["port"])
    if t == "legacy":
        equivalent = _legacy_equivalent(endpoint["address"], scope)
        if equivalent is not None:
            return transport_resource(equivalent)
    if t == "gateway":
        return (scope, "gateway", endpoint["gateway"])
    return endpoint_key(endpoint)


def _legacy_equivalent(address, scope):
    """Recognize common old spellings for conflict checks, retaining the driver address."""
    raw = None
    if re.fullmatch(r"COM[1-9][0-9]*", address, re.IGNORECASE) or address.startswith("/dev/"):
        raw = {"transport": "rs232", "port": address}
    elif match := re.fullmatch(r"GPIB([0-9]+)::([0-9]+)(?:::(\d+))?(?:::INSTR)?", address, re.IGNORECASE):
        board, primary, secondary = match.groups()
        raw = {"transport": "gpib", "board": int(board), "primary": int(primary)}
        if secondary is not None:
            raw["secondary"] = int(secondary)
    elif match := re.fullmatch(r"GPIB([0-9]+)", address, re.IGNORECASE):
        raw = {"transport": "gpib_board", "board": int(match[1])}
    elif re.fullmatch(r"Dev[0-9]+", address, re.IGNORECASE):
        raw = {"transport": "ni_daq", "device": address}
    elif match := re.fullmatch(
            r"USB0::(0x[0-9a-f]+|[0-9]+)::(0x[0-9a-f]+|[0-9]+)::([^:]+)(?:::([0-9]+))?::INSTR",
            address, re.IGNORECASE):
        vendor, product, serial, interface = match.groups()
        raw = {"transport": "usb_tmc", "serial": serial, "interface": int(interface or 0),
               "vendor_id": int(vendor, 16 if vendor.lower().startswith("0x") else 10),
               "product_id": int(product, 16 if product.lower().startswith("0x") else 10)}
    elif match := re.fullmatch(r"TCPIP0::([^:]+)(?:::([^:]+))?::INSTR", address, re.IGNORECASE):
        host, instrument = match.groups()
        raw = {"transport": "hislip" if instrument and instrument.lower().startswith("hislip") else "vxi11",
               "host": host}
        if instrument is not None:
            raw["instrument"] = instrument
    elif match := re.fullmatch(r"(\[[^\]]+\]|[^:]+):([0-9]+)", address):
        raw = {"transport": "tcp_socket", "host": match[1], "port": int(match[2])}
    if raw is not None:
        try:
            return normalize_endpoint({**raw, "scope": scope})
        except DeviceError:
            pass
    return None


def normalize_identity(raw):
    require(isinstance(raw, dict) and isinstance(raw.get("kind"), str)
            and raw["kind"] in {"manual", "endpoint_only", "reported"},
            "invalid_identity", "身份依据应为人工登记、仅端点或设备自报")
    kind = raw["kind"]
    fields = {"manual": {"asset_id", "source"}, "endpoint_only": {"source"},
              "reported": {"issuer", "value", "source"}}[kind]
    require(raw.keys() <= fields | {"kind"}, "invalid_identity", "身份依据字段无效")
    identity = {"kind": kind}
    for key in fields & raw.keys():
        identity[key] = text(raw[key], key)
    if kind == "reported":
        require({"issuer", "value", "source"} <= identity.keys(), "invalid_identity",
                "自报身份必须有发行方、可比较标识及证据来源")
    return identity


def identity_key(evidence):
    if evidence and evidence["kind"] == "reported":
        # Source describes how we got the evidence, not what instrument it names.
        return evidence["issuer"].casefold(), evidence["value"]
    return None


def transport_catalog(enumerators=()):
    return {name: {"enumeration": caps[0], "identity": caps[1],
                   "address_stability": caps[2], "enumerator_installed": name in enumerators,
                   "required_fields": list(_FIELDS[name][0]),
                   "optional_fields": list(_FIELDS[name][1]) +
                   ([] if name in {"none", "unconfigured"} else ["scope"])}
            for name, caps in TRANSPORTS.items()}
