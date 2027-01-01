# ABOUTME: Converts Apple's schema of profile payloads (YAML) into the JSON file that the profile editor reads.
# ABOUTME: It keeps each payload type and key of iOS, and leaves out the ones that exist only on other systems.
import json
import re
import sys
from pathlib import Path
from typing import Any

Node = dict[str, Any]

# The common keys that the editor writes itself.
AUTOMATIC = {"PayloadType", "PayloadUUID", "PayloadVersion", "PayloadContent", "EncryptedPayloadContent"}
SCALARS = {
    "<string>": "text",
    "<integer>": "number",
    "<real>": "real",
    "<boolean>": "switch",
    "<date>": "date",
    "<data>": "file",
    "<any>": "plist",
}
# Apple's schema does not say which texts are secret, or what a file must contain.
SECRET = re.compile(r"(Password|Secret|Challenge|AuthenticationToken)$")
REFERENCE = re.compile(r"CertificateUUID(s?)$|AnchorUUID$")
FILE_TYPES = {
    ("com.apple.security.root", "PayloadContent"): "certificate",
    ("com.apple.security.pkcs1", "PayloadContent"): "certificate",
    ("com.apple.webClip.managed", "Icon"): "picture",
}
ETHERNET = "ethernet.managed"
# The schema of Ethernet says only "keys relevant to 802.1X configuration". The schema of Wi-Fi describes them.
SHARED_WITH_ETHERNET = re.compile(r"EAPClientConfiguration|PayloadCertificateUUID|TLSCertificateRequired|Proxy.*")
ABBREVIATED = re.compile(r"[A-Z0-9]+|[A-Z]{2,}s|IPv[46]|IKEv2|OAuth|QoS")
ABBREVIATION = re.compile(
    r"(?:PAC|URL|UUID|DNS|TLS|SSL|HTTP|ID|TV|APN|IPv[46]|IKEv2|OAuth|QoS)s?(?![a-z])|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+"
)


def label(key: str) -> str:
    """A readable name for a key without a title, for example "Proxy PAC URL" for ProxyPACURL."""
    first, *others = ABBREVIATION.findall(key) or [key]
    return " ".join(
        [first[:1].upper() + first[1:], *(word if ABBREVIATED.fullmatch(word) else word.lower() for word in others)]
    )


def plain(text: str | None) -> str:
    """One line of text without the marks for code."""
    return " ".join((text or "").replace("`", "").split())


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def on_ios(source: Node) -> dict[str, Any] | None:
    """What the schema says about iOS, or nothing if iOS does not have it."""
    systems: Node = source.get("supportedOS") or {}
    system: Node = systems.get("iOS") or {}
    return None if system.get("introduced") == "n/a" else system


def filled(node: Node) -> Node:
    return {key: value for key, value in node.items() if value not in (None, "", False, [], {})}


def availability(system: dict[str, Any]) -> Node:
    return {key: str(system[key]) for key in ("introduced", "deprecated", "removed") if key in system} | {
        "supervised": bool(system.get("supervised")),
        "mdm_only": system.get("allowmanualinstall") is False,
    }


def convert_keys(sources: list[Node], payload_type: str, above: tuple[int, ...] = ()) -> list[Node]:
    # The schema of the home screen refers to itself, because a folder has pages with items.
    if above.count(id(sources)) > 1:
        return []
    found = (convert(source, payload_type, (*above, id(sources))) for source in sources)
    return [node for node in found if node is not None]


def convert(source: Node, payload_type: str, above: tuple[int, ...]) -> Node | None:
    system = on_ios(source)
    if system is None:
        return None
    key, kind = source["key"], source["type"]
    limits: Node = source.get("range") or {}
    repetition: Node = source.get("repetition") or {}
    node: Node = {
        "key": key,
        # Some titles are only the key again.
        "label": title if (title := source.get("title")) and title != key else label(key),
        "text": plain(source.get("content")),
        "required": source.get("presence") == "required",
        "choices": source.get("rangelist"),
        "minimum": limits.get("min", repetition.get("min")),
        "maximum": limits.get("max", repetition.get("max")),
        "pattern": source.get("format"),
        **availability(system),
    }
    below: list[Node] = source.get("subkeys") or []
    if kind == "<array>":
        items = convert_keys(below, payload_type, above)
        if not items:
            return None
        node |= {"type": "list", "item": items[0]}
    elif kind == "<dictionary>":
        node |= dictionary(below, payload_type, above)
        if node["type"] == "group" and not node["fields"]:
            return None
    else:
        node["type"] = FILE_TYPES.get((payload_type, key)) or SCALARS[kind]
        if node["type"] == "text" and not node["choices"]:
            if SECRET.search(key):
                node["type"] = "password"
            elif REFERENCE.search(key.removesuffix("Item")):
                node["type"] = "reference"
            elif source.get("subtype") == "<url>":
                node["type"] = "url"
    # Zero and false are values, so `filled` must not remove them.
    return filled(node) | {name: source[name] for name in ("default",) if has_right_type(source)} | numbers(node)


def numbers(node: Node) -> Node:
    return {name: node[name] for name in ("minimum", "maximum") if node[name] is not None}


def has_right_type(source: Node) -> bool:
    expected = {"<string>": str, "<integer>": int, "<real>": (int, float), "<boolean>": bool}.get(source["type"])
    return expected is not None and isinstance(source.get("default"), expected)


def dictionary(below: list[Node], payload_type: str, above: tuple[int, ...]) -> Node:
    """A group of fixed keys, or a map with keys that the user chooses."""
    # The agreement has one extra level in the schema that a real profile does not have.
    if len(below) == 1 and below[0]["type"] == "<dictionary>" and below[0]["key"].endswith("TextItem"):
        below = below[0]["subkeys"]
    if [source["key"] for source in below] == ["ANY"]:
        return {"type": "map" if below[0]["type"] == "<string>" else "plist"}
    return {"type": "group", "fields": convert_keys(below, payload_type, above)}


def convert_kind(document: Node) -> Node | None:
    payload = document["payload"]
    system = on_ios(payload)
    if system is None or "iOS" not in payload["supportedOS"]:
        return None
    sources: list[Node] = document.get("payloadkeys") or []
    return filled(
        {
            "name": slug(document["title"]),
            "label": document["title"],
            "payload_type": payload["payloadtype"],
            "text": plain(payload.get("content") or document["description"]),
            "multiple": system.get("multiple", True),
            "free": [source["key"] for source in sources] == ["ANY"],
            **availability(system),
        }
    ) | {"fields": convert_keys([item for item in sources if item["key"] != "ANY"], payload["payloadtype"])}


def complete_ethernet(documents: list[Node]) -> list[Node]:
    wifi = next((item for item in documents if item["payload"]["payloadtype"] == "com.apple.wifi.managed"), None)
    keys = [key for key in wifi["payloadkeys"] if SHARED_WITH_ETHERNET.fullmatch(key["key"])] if wifi else []
    return [
        item | {"payloadkeys": keys} if item["payload"]["payloadtype"].endswith(ETHERNET) else item
        for item in documents
    ]


def build(documents: list[Node], source: str) -> Node:
    kinds = [kind for document in complete_ethernet(documents) if (kind := convert_kind(document))]
    (general,) = (kind for kind in kinds if kind["payload_type"] == "TopLevel")
    general |= {
        "name": "general",
        "label": "General",
        "payload_type": "Configuration",
        "fields": [field for field in general["fields"] if field["key"] not in AUTOMATIC],
    }
    (common,) = (kind for kind in kinds if kind["payload_type"] == "CommonPayloadKeys")
    common = [field for field in common["fields"] if field["key"] not in AUTOMATIC]
    special = ("Configuration", "CommonPayloadKeys")
    others = [kind for kind in kinds if kind["payload_type"] not in special]
    others.sort(key=lambda kind: kind["label"].casefold())
    return {"source": source, "general": general, "common": common, "kinds": others}


def main() -> None:
    import yaml  # pyright: ignore[reportMissingModuleSource]

    folder, output, source = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    documents = [yaml.safe_load(path.read_text()) for path in sorted(folder.glob("*.yaml"))]
    output.write_text(json.dumps(build(documents, source), ensure_ascii=False, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
