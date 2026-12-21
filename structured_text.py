"""Structure-aware evidence for configuration files and logs, with no evaluation.

The original text is always reviewed in full. Only the memory selector sees
the derived field locations, and it skips sensitive subtrees.
"""
import io
import json
import re

STRUCTURED = {".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".xml", ".csv",
              ".tsv", ".log", ".log.gz", ".syslog", ".out", ".ini", ".conf", ".cfg",
              ".properties", ".service", ".toml", ".sh", ".bash", ".zsh", ".py"}


def fields(value, unsafe, path="", kind="JSON field"):
    if isinstance(value, dict):
        for key, item in value.items():
            if not unsafe.search(key):
                yield from fields(item, unsafe, f"{path}.{key}" if path else key, kind)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from fields(item, unsafe, f"{path}/{i}", kind)
    elif value is not None and value != "":
        yield f"{kind} {path or 'root'}", f"{path} = {value}" if path else str(value)


def yaml_fields(text, unsafe):
    # Stream syntax events, never construct objects, resolve tags or expand aliases.
    import yaml
    from yaml import events as y
    stack = []
    doc = 0
    for event in yaml.parse(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
        if isinstance(event, y.DocumentStartEvent):
            doc += 1
        elif isinstance(event, y.CollectionEndEvent):
            stack.pop()
        elif isinstance(event, (y.ScalarEvent, y.AliasEvent, y.CollectionStartEvent)):
            path = ""
            hidden = False
            if stack:
                parent = stack[-1]
                path, hidden = parent["path"], parent["hidden"]
                if parent["mapping"]:
                    if parent["key"] is None:
                        key = event.value if isinstance(event, y.ScalarEvent) else ""
                        parent["key"] = key
                        if not isinstance(event, y.CollectionStartEvent):
                            continue
                        hidden = True  # complex mapping key
                    else:
                        key, parent["key"] = parent["key"], None
                        hidden = hidden or not key or bool(unsafe.search(key))
                        path = f"{path}.{key}" if path else key
                else:
                    path += f"/{parent['index']}"
                    parent["index"] += 1
            if len(path) > 300 or len(stack) > 128:
                raise ValueError("YAML path too deep for memory selection.")
            if isinstance(event, y.CollectionStartEvent):
                stack.append(dict(mapping=isinstance(event, y.MappingStartEvent),
                                  key=None, path=path, index=0, hidden=hidden))
            elif isinstance(event, y.ScalarEvent) and not hidden and event.value:
                location = f"YAML {doc}, line {event.start_mark.line + 1}, {path or 'root'}"
                yield location, f"{path} = {event.value}" if path else event.value


def xml_fields(text, unsafe):
    from defusedxml.ElementTree import iterparse
    stack = []
    for event, node in iterparse(io.StringIO(text), events=("start", "end"), forbid_dtd=True):
        if event == "start":
            tag = node.tag.rsplit("}", 1)[-1]
            parent, hidden, counts = stack[-1] if stack else ("", False, {})
            counts[tag] = counts.get(tag, 0) + 1
            path = f"{parent}/{tag}" + (f"({counts[tag]})" if counts[tag] > 1 else "")
            if len(path) > 300 or len(stack) > 128:
                raise ValueError("XML path too deep for memory selection.")
            hidden = hidden or bool(unsafe.search(tag)) or any(
                unsafe.search(k) or unsafe.search(v) for k, v in node.attrib.items())
            stack.append((path, hidden, {}))
            if not hidden:
                for k, v in node.attrib.items():
                    attr = f"{path}/@{k.rsplit('}', 1)[-1]}"
                    yield "XML " + attr, f"{attr} = {v}"
        else:
            path, hidden, _ = stack.pop()
            if not hidden and (node.text or "").strip():
                yield "XML " + path, f"{path} = {node.text.strip()}"
            node.clear()


def blocks(text, suffix, unsafe):
    text = text.removeprefix("\ufeff")
    if suffix == ".json":
        yield from fields(json.loads(text), unsafe)
    elif suffix in (".yaml", ".yml"):
        yield from yaml_fields(text, unsafe)
    elif suffix == ".xml":
        yield from xml_fields(text, unsafe)
    elif suffix == ".toml":
        import tomllib
        yield from fields(tomllib.loads(text), unsafe, kind="TOML field")
    else:
        section = ""
        for i, line in enumerate(io.StringIO(text, newline=None), 1):
            if suffix in (".jsonl", ".ndjson"):
                if line.strip():
                    yield from fields(json.loads(line), unsafe, kind=f"line {i}, JSON field")
                continue
            if suffix in (".log", ".log.gz", ".syslog", ".out"):
                line = re.sub(r"\x1b\[[0-9;]*m", "", line)
                line = re.sub(r"(?<=\w)\[(\d+)\]", r"(\1)", line)
                line = re.sub(r"\[(DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|\d[\dT:. +Z-]*)\]",
                              r"\1", line, flags=re.I)
            if suffix in (".ini", ".cfg", ".conf", ".properties", ".service"):
                if re.fullmatch(r"\s*\[[^\]]+\]\s*", line):
                    section = line.strip()[1:-1]
                    continue
                if section:
                    line = section + "." + line.strip()
            yield f"line {i}", line.strip()
