"""JSON stdin/stdout generation worker used by the widget's QProcess."""
import contextlib
import io
import json
import sys
import traceback

from .model import generate


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        request = json.load(sys.stdin)
        with contextlib.redirect_stdout(io.StringIO()):
            kind = request["kind"]
            resolved = None
            if request["definition"].get("schema_version") == 3:
                from .tasks import generate_task
                resolved, result = generate_task(request["definition"], kind)
            else:
                result = generate(request["definition"], kind)
        response = {"ok": True, "result": result.to_payload()}
        if resolved is not None:
            response["resolved"] = resolved
    except BaseException:
        response = {"ok": False, "error": traceback.format_exc(limit=5)}
    print(json.dumps(response, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
