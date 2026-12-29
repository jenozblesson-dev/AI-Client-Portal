"""Reading and writing small files that two programs share. A reader never sees half a file."""
import json
import os
import secrets

from app.saving import again


def write(file, value):
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_name(f"{file.name}.{secrets.token_hex(4)}.part")
    again(new, lambda: new.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8"))
    again(file, lambda: os.replace(new, file))


def write_bytes(file, data):
    file.parent.mkdir(parents=True, exist_ok=True)
    again(file, lambda: file.write_bytes(data))


def read(file):
    """The value in the file, or None when it is missing or not whole."""
    try:
        return json.loads(again(file, lambda: file.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError):
        return None


def delete(file):
    again(file, lambda: file.unlink(missing_ok=True))
