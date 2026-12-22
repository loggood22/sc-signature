"""5.0 is an additive wire-schema update: old message fields must not move."""
from pathlib import Path

from google.protobuf import descriptor_pb2, text_format


ROOT = Path(__file__).resolve().parents[1]


def _load(version, name):
    fd = descriptor_pb2.FileDescriptorProto()
    text_format.Parse((ROOT / "telemetry" / version / f"{name}.proto.txt").read_text(encoding="utf-8"), fd)
    return fd


def _messages(fd):
    return {m.name: m for m in fd.message_type}


def test_5_0_preserves_every_4_10_field_number_and_wire_type():
    """A module built from 5.0 decodes 4.10 responses unchanged."""
    for name in ("types", "api"):
        old, new = _messages(_load("schema-4.10", name)), _messages(_load("schema-5.0", name))
        for message_name, message in old.items():
            assert message_name in new
            now = {f.name: f for f in new[message_name].field}
            for field in message.field:
                assert field.name in now
                current = now[field.name]
                assert (current.number, current.type, current.type_name, current.label) == (
                    field.number, field.type, field.type_name, field.label)

