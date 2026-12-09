"""Editable registry and common device card schema."""
from dataclasses import asdict
import math

from .addressing import endpoint_key, endpoint_label, identity_key, text, transport_resource
from .model import DeviceSpec, clone, identifier, require

REGISTRY_VERSION = 2
CARD_VERSION = 1
TIMING_SIGNALS = frozenset({"digital_output", "edge_output", "analog_output"})
PORT_KINDS = TIMING_SIGNALS | {"analog_input", "digital_input", "trigger_input", "trigger_output",
                               "waveform_output", "rf_output"}


def has_command(spec):
    return spec.endpoint["transport"] not in {"none", "unconfigured"}


def parameter_evidence(slots):
    """Prefer fresh evidence, with readback ahead of acknowledgments and sends."""
    facts = [(kind, slots[kind]) for kind in ("observed", "confirmed", "sent") if slots.get(kind)]
    return min(facts, key=lambda fact: fact[1]["stale"], default=("", {}))


def resource_key(spec):
    if spec.resource_id:
        return ("declared", spec.resource_id)
    return transport_resource(spec.endpoint) or ("device", spec.id)


def channel_table(spec):
    """Normalized presentation of the one authoritative channel map."""
    rows = {}
    for key, raw in spec.channels.items():
        require(isinstance(raw, dict), "invalid_channel", "通道声明必须为对象", path=f"{spec.id}/{key}")
        kind = raw.get("kind")
        require(isinstance(kind, str) and kind in PORT_KINDS,
                "invalid_channel", "通道类型无效", path=f"{spec.id}/{key}")
        direction = raw.get("direction", "in" if kind.endswith("_input") else "out")
        require(direction in {"in", "out", "inout"}, "invalid_channel", "通道方向无效", channel=key)
        require(direction == "inout" or (kind.endswith("_input")) == (direction == "in"),
                "invalid_channel", "通道方向与类型冲突", channel=key)
        unit = raw.get("unit", "V" if kind.startswith("analog") else "")
        require(isinstance(unit, str), "invalid_channel", "通道单位需要文本", channel=key)
        number = raw.get("number")
        require(number is None or (type(number) is int and number >= 0), "invalid_channel", "通道路号无效", channel=key)
        low, high = raw.get("minimum"), raw.get("maximum")
        for value in (low, high):
            require(value is None or (type(value) in (int, float) and math.isfinite(value)),
                    "invalid_channel", "通道量程必须有限", channel=key)
        require(low is None or high is None or low <= high, "invalid_channel", "通道量程顺序错误", channel=key)
        initial = raw.get("initial", 0.0 if low is None else max(0.0, low))
        if "initial" not in raw and high is not None:
            initial = min(initial, high)
        require(type(initial) in (int, float) and math.isfinite(initial)
                and (low is None or initial >= low) and (high is None or initial <= high)
                and (kind != "digital_output" or initial in (0, 1)),
                "invalid_channel", "通道初值无效或超量程", channel=key)
        rows[key] = {"name": text(raw.get("name", key), "channel.name"), "kind": kind, "direction": direction,
                     "unit": unit, "number": number, "minimum": low, "maximum": high, "initial": initial}
    # A direction is part of the address space: DO 0 and AO 0 may both exist.
    numbers = [(row["kind"], row["number"]) for row in rows.values() if row["number"] is not None]
    require(len(set(numbers)) == len(numbers), "invalid_channel", "同类通道路号重复", device=spec.id)
    return rows


def timing_table(spec, *, strict=False):
    raw = spec.settings.get("timing")
    if raw is None:
        return None
    require(isinstance(raw, dict) and raw.keys() <= {"role", "kind", "span_ns",
            "resolution_ns", "parent_role", "trigger", "channels"},
            "invalid_timing", "时序区域字段无效", device=spec.id)
    role = identifier(raw.get("role"))
    parent = raw.get("parent_role", "")
    if parent:
        identifier(parent)
    trigger = raw.get("trigger", "")
    kind = raw.get("kind", "grid")
    require(isinstance(parent, str) and isinstance(trigger, str) and kind in ("grid", "edges"),
            "invalid_timing", "时序区域类型或引用无效", device=spec.id)
    for key in ("span_ns", "resolution_ns"):
        value = raw.get(key)
        require(type(value) in (int, float) and math.isfinite(value) and value > 0,
                "invalid_timing", f"{key} 需要有限正数", device=spec.id)
    channels = [row for row in channel_table(spec).values()
                if row["kind"] in TIMING_SIGNALS and row["direction"] in {"out", "inout"}]
    if strict:
        require(channels, "invalid_timing", "时序设备需要登记逐路输出通道", device=spec.id)
        require(raw.get("channels", len(channels)) == len(channels),
                "invalid_timing", "旧通道计数与通道清单不符", device=spec.id)
    return {"role": role, "kind": kind, "span_ns": raw["span_ns"], "resolution_ns": raw["resolution_ns"],
            "parent_role": parent, "trigger": trigger, "channels": len(channels) or raw.get("channels", 0)}


def validate_specs(specs, *, strict=False):
    endpoints, fingerprints, resources, roles = {}, {}, {}, {}
    for spec in specs.values():
        key = endpoint_key(spec.endpoint)
        if key is not None:
            require(key not in endpoints, "address_in_use", "端点已登记给另一台设备",
                    device=endpoints.get(key), requested=spec.id)
            endpoints[key] = spec.id
        fingerprint = identity_key(spec.identity)
        if fingerprint is not None:
            require(fingerprint not in fingerprints, "identity_in_use", "该物理身份已登记；请保留原设备 ID 并改绑",
                    device=fingerprints.get(fingerprint), requested=spec.id)
            fingerprints[fingerprint] = spec.id
        transport = transport_resource(spec.endpoint)
        if transport is not None:
            group = resource_key(spec)
            require(resources.setdefault(transport, group) == group, "resource_conflict",
                    "共享传输必须属于同一物理资源组", device=spec.id)
        channels = channel_table(spec)
        timing = timing_table(spec, strict=strict)
        require(spec.settings.keys() <= {"timing", "waveform_profile", "waveform_parameters"},
                "invalid_schema", "设置只允许 timing、waveform_profile、waveform_parameters", device=spec.id)
        targets = spec.settings.get("waveform_parameters", {})
        require(isinstance(targets, dict), "invalid_schema", "波形参数映射须为对象", device=spec.id)
        for parameter, field in targets.items():
            profile = spec.parameters.get(parameter)
            require(profile is not None and profile.writable and profile.kind in {"number", "integer"}
                    and field in ("sample_rate_hz", "carrier_hz", "power_dbm"),
                    "invalid_schema", "波形字段需映射到已登记的可写数值参数", device=spec.id, parameter=parameter)
        if strict:
            if spec.kind == "simple":
                require(spec.parameters, "invalid_schema",
                        "简单设备必须声明参数；否则它不是简单设备", device=spec.id)
            if spec.kind == "timing":
                require(any(row["kind"] in TIMING_SIGNALS
                            and row["direction"] in {"out", "inout"}
                            for row in channels.values()), "invalid_schema",
                        "时序设备必须声明逐路输出通道", device=spec.id)
        if timing:
            require(timing["role"] not in roles, "invalid_timing", "时序角色重复", role=timing["role"])
            roles[timing["role"]] = timing["parent_role"]
        if strict:
            require(spec.endpoint["transport"] != "unconfigured", "invalid_endpoint",
                    "请声明命令端点或明确选择无命令通道", device=spec.id)
    # A submitted registry document is a whole active configuration and must close references.
    if strict or roles:
        for role, parent in roles.items():
            visited = {role}
            while parent:
                require(parent not in visited, "invalid_timing", "时序区域有循环引用", role=role)
                if parent not in roles:
                    require(not strict, "invalid_timing", "父时序角色不存在", role=role, parent=parent)
                    break
                visited.add(parent)
                parent = roles[parent]


def parse_registry(document):
    require(isinstance(document, dict) and document.get("version") == REGISTRY_VERSION,
            "unsupported_registry_version", f"需要 version={REGISTRY_VERSION} 的设备注册表")
    require(document.keys() <= {"version", "registry_revision", "categories", "devices"},
            "invalid_registry", "未知的注册表字段")
    revision = document.get("registry_revision")
    require(type(revision) is int and revision >= 0, "invalid_registry", "注册表缺少有效的基准修订")
    groups, records = document.get("categories"), document.get("devices")
    require(isinstance(groups, list) and isinstance(records, list), "invalid_registry", "类别与设备须为列表")
    categories = [text(category, "category") for category in groups]
    require(len(set(categories)) == len(categories), "invalid_registry", "类别名称重复")
    specs = {}
    for record in records:
        require(isinstance(record, dict) and "endpoint" in record, "invalid_registry",
                "注册表设备需要声明命令端点")
        spec = DeviceSpec.from_dict(record)
        require(spec.id not in specs, "already_exists", "设备 ID 重复", device=spec.id)
        require(spec.category in categories, "invalid_registry", "设备所属类别未声明", device=spec.id)
        specs[spec.id] = spec
    validate_specs(specs, strict=True)
    return revision, categories, specs


def editable_spec(spec):
    return spec.to_dict()


def describe(spec):
    parameters = {name: asdict(parameter) for name, parameter in spec.parameters.items()}
    endpoint = clone(spec.endpoint)
    identity = {"id": spec.id, "label": spec.label, "category": spec.category, "kind": spec.kind,
                "driver": spec.driver,
                "address_label": endpoint_label(endpoint), "endpoint": endpoint,
                "evidence": clone(spec.identity), "simulated": spec.simulated}
    description = {"capability_version": spec.capability_version, "parameters": parameters,
                   "channels": channel_table(spec), "timing": timing_table(spec),
                   "status_source": spec.status_source}
    return identity, description
