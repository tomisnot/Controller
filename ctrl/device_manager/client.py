"""Standard-library client; transport timeout means unknown, never automatic retry."""
import json
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .model import DeviceError


class DeviceClient:
    def __init__(self, url, token, timeout=30):
        self.url, self.token, self.timeout = url, token, timeout

    def call(self, op, **args):
        body = json.dumps({"op": op, "args": args}, allow_nan=False).encode()
        request = Request(self.url, data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.load(response)
        except HTTPError as exc:
            payload = json.load(exc)
        except (URLError, TimeoutError, OSError) as exc:
            raise DeviceError("transport_outcome_unknown", "连接中断或超时；请用原请求 ID 查询，勿盲目重试", request_id=args.get("request_id")) from exc
        if not payload["ok"]:
            error = payload["error"]
            raise DeviceError(error["code"], error["message"], **error.get("details", {}))
        return payload["value"]

    def snapshot(self, device=None):
        return self.call("snapshot", **({"device": device} if device else {}))

    def execute(self, command, arguments=None, *, request_id=None, control_epoch=None):
        return self.call("execute", command=command, arguments=arguments or {},
                         request_id=request_id or uuid.uuid4().hex, control_epoch=control_epoch)

