"""Rebuild the 5.0 telemetry .proto sources and prove both supported schemas.

    python tools/descriptor_to_proto.py            # writes the 5.0 superset to telemetry/proto/...
    python tools/descriptor_to_proto.py --check    # checks 4.10 in a temporary directory and 5.0 in place
    python tools/descriptor_to_proto.py --python   # + regenerate sc_signature/gen from 5.0 (needs grpcio-tools)

``telemetry/proto/`` is always generated from the 5.0 descriptor dumps: it is
the public superset used by the Python stubs.  4.10 is compatibility evidence
only, so its reconstructed sources are written and compiled in a temporary
directory during ``--check`` and can never overwrite the 5.0 sources.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2, text_format

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_410 = ROOT / "telemetry" / "schema-4.10"
SCHEMA_500 = ROOT / "telemetry" / "schema-5.0"
OUT = ROOT / "telemetry" / "proto"

F = descriptor_pb2.FieldDescriptorProto
SCALAR = {
    F.TYPE_DOUBLE: "double", F.TYPE_FLOAT: "float", F.TYPE_INT64: "int64",
    F.TYPE_UINT64: "uint64", F.TYPE_INT32: "int32", F.TYPE_FIXED64: "fixed64",
    F.TYPE_FIXED32: "fixed32", F.TYPE_BOOL: "bool", F.TYPE_STRING: "string",
    F.TYPE_BYTES: "bytes", F.TYPE_UINT32: "uint32", F.TYPE_SFIXED32: "sfixed32",
    F.TYPE_SFIXED64: "sfixed64", F.TYPE_SINT32: "sint32", F.TYPE_SINT64: "sint64",
}


def load(path: Path) -> descriptor_pb2.FileDescriptorProto:
    fd = descriptor_pb2.FileDescriptorProto()
    text_format.Parse(path.read_text(encoding="utf-8"), fd)
    return fd


def manifest_version(dumps_dir: Path) -> str:
    """Return the build version, retaining malformed legacy manifests as text."""
    manifest = (dumps_dir / "build_manifest.id").read_text(encoding="utf-8").strip()
    try:
        import json
        version = json.loads(manifest)["Data"]["Version"]
    except (ValueError, KeyError, TypeError):
        return manifest or "unknown build"
    return str(version)


def schema(dumps_dir: Path):
    dumps = [load(dumps_dir / "types.proto.txt"), load(dumps_dir / "api.proto.txt")]
    return manifest_version(dumps_dir), dumps


def write_protos(dumps, version: str, out: Path) -> list[Path]:
    written = []
    for fd in dumps:
        dest = out / fd.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(to_proto(fd, version), encoding="utf-8")
        written.append(dest)
    return written


def _type_name(field, package: str) -> str:
    if field.type in (F.TYPE_MESSAGE, F.TYPE_ENUM):
        name = field.type_name
        prefix = "." + package + "."
        return name[len(prefix):] if name.startswith(prefix) else name
    return SCALAR[field.type]


def _reserved(ranges, ind: str):
    if not ranges:
        return []
    parts = []
    for r in ranges:
        parts.append(str(r.start) if r.end == r.start + 1 else f"{r.start} to {r.end - 1}")
    return [f"{ind}reserved {', '.join(parts)};"]


def _enum(e, ind: str):
    lines = [f"{ind}enum {e.name} {{"]
    for v in e.value:
        lines.append(f"{ind}  {v.name} = {v.number};")
    # enum reserved ranges are INCLUSIVE (unlike message ranges); 5.0 ActorOperatorMode reserves 10
    if e.reserved_range:
        parts = [str(r.start) if r.end == r.start else f"{r.start} to {r.end}" for r in e.reserved_range]
        lines.append(f"{ind}  reserved {', '.join(parts)};")
    if e.reserved_name:
        lines.append(f"{ind}  reserved {', '.join(chr(34) + n + chr(34) for n in e.reserved_name)};")
    lines.append(f"{ind}}}")
    return lines


def _message(m, package: str, ind: str = ""):
    lines = [f"{ind}message {m.name} {{"]
    inner = ind + "  "
    for e in m.enum_type:
        lines += _enum(e, inner)
    for nested in m.nested_type:
        lines += _message(nested, package, inner)
    real_oneofs = {}
    for f in m.field:
        if f.HasField("oneof_index") and not f.proto3_optional:
            real_oneofs.setdefault(f.oneof_index, []).append(f)
    emitted_oneofs = set()
    for f in m.field:
        if f.HasField("oneof_index") and not f.proto3_optional:
            idx = f.oneof_index
            if idx in emitted_oneofs:
                continue
            emitted_oneofs.add(idx)
            lines.append(f"{inner}oneof {m.oneof_decl[idx].name} {{")
            for of in real_oneofs[idx]:
                lines.append(f"{inner}  {_type_name(of, package)} {of.name} = {of.number};")
            lines.append(f"{inner}}}")
            continue
        label = ""
        if f.label == F.LABEL_REPEATED:
            label = "repeated "
        elif f.proto3_optional:
            label = "optional "
        lines.append(f"{inner}{label}{_type_name(f, package)} {f.name} = {f.number};")
    lines += _reserved(m.reserved_range, inner)
    lines.append(f"{ind}}}")
    return lines


def to_proto(fd: descriptor_pb2.FileDescriptorProto, origin: str) -> str:
    # Some older dumps carry a plain-text manifest.  Keep it visible without
    # letting a newline escape the generated .proto comment.
    origin_lines = origin.splitlines() or ["unknown build"]
    out = [
        "// Reconstructed from the FileDescriptorProto embedded in Star Citizen",
        f"// LIVE {origin_lines[0]} (read-only extraction). Not published by CIG.",
        "// Generated by tools/descriptor_to_proto.py — do not edit by hand.",
        f'syntax = "{fd.syntax or "proto2"}";',
        "",
        f"package {fd.package};",
        "",
    ]
    out[2:2] = [f"// manifest: {line}" for line in origin_lines[1:]]
    for dep in fd.dependency:
        out.append(f'import "{dep}";')
    if fd.dependency:
        out.append("")
    for m in fd.message_type:
        out += _message(m, fd.package)
        out.append("")
    for e in fd.enum_type:
        out += _enum(e, "")
        out.append("")
    for s in fd.service:
        out.append(f"service {s.name} {{")
        for meth in s.method:
            cs = "stream " if meth.client_streaming else ""
            ss = "stream " if meth.server_streaming else ""
            it = meth.input_type.split(".")[-1] if meth.input_type.startswith("." + fd.package + ".") else meth.input_type
            ot = meth.output_type.split(".")[-1] if meth.output_type.startswith("." + fd.package + ".") else meth.output_type
            out.append(f"  rpc {meth.name}({cs}{it}) returns ({ss}{ot});")
        out.append("}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def _normalise(fd: descriptor_pb2.FileDescriptorProto) -> descriptor_pb2.FileDescriptorProto:
    c = descriptor_pb2.FileDescriptorProto()
    c.CopyFrom(fd)
    c.ClearField("source_code_info")

    def clean_msg(m):
        for f in m.field:
            f.ClearField("json_name")
        for n in m.nested_type:
            clean_msg(n)

    for m in c.message_type:
        clean_msg(m)
    for s in c.service:
        for meth in s.method:
            # The dump carries an empty MethodOptions block; .proto cannot say "empty options".
            if not meth.options.ListFields():
                meth.ClearField("options")
    return c


def check_schema(dumps, out: Path) -> bool:
    from grpc_tools import protoc  # type: ignore
    with tempfile.TemporaryDirectory() as tmp:
        ds = Path(tmp) / "set.pb"
        rc = protoc.main(["protoc", f"-I{out}", f"--descriptor_set_out={ds}", "--include_imports"]
                         + [fd.name for fd in dumps])
        if rc != 0:
            print("protoc failed", rc)
            return False
        fds = descriptor_pb2.FileDescriptorSet()
        fds.ParseFromString(ds.read_bytes())
    compiled = {f.name: f for f in fds.file}
    ok = True
    for fd in dumps:
        a, b = _normalise(fd), _normalise(compiled[fd.name])
        same = a.SerializeToString(deterministic=True) == b.SerializeToString(deterministic=True)
        print(("IDENTICAL " if same else "DIFFERENT ") + fd.name)
        if not same:
            ok = False
            print(text_format.MessageToString(b)[:2000])
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--python", action="store_true", help="also generate Python stubs from 5.0 into sc_signature/gen")
    args = ap.parse_args(argv)
    version_500, dumps_500 = schema(SCHEMA_500)
    written = write_protos(dumps_500, version_500, OUT)
    for dest in written:
        print("wrote", dest.relative_to(ROOT))
    from grpc_tools import protoc  # type: ignore
    if args.python:
        gen = ROOT / "sc_signature" / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        rc = protoc.main(["protoc", f"-I{OUT}", f"--python_out={gen}", f"--grpc_python_out={gen}"]
                         + [fd.name for fd in dumps_500])
        if rc != 0:
            print("protoc (python) failed", rc)
            return 1
        print("python stubs ->", gen.relative_to(ROOT))
    if not args.check:
        return 0
    # 4.10 is deliberately isolated: it must never replace the 5.0 superset above.
    version_410, dumps_410 = schema(SCHEMA_410)
    with tempfile.TemporaryDirectory() as tmp:
        compat_out = Path(tmp) / "proto"
        write_protos(dumps_410, version_410, compat_out)
        ok_410 = check_schema(dumps_410, compat_out)
    ok_500 = check_schema(dumps_500, OUT)
    return 0 if ok_410 and ok_500 else 1


if __name__ == "__main__":
    sys.exit(main())
