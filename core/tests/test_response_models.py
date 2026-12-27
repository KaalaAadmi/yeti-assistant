"""Every JSON answer has a shape, so the generated client gives the apps no invented field."""

from tests.memory import boot

# Objects that really are open: (model, field), or a whole model for another standard's shape.
OPEN = {
    ("WebAuthnOptions", None),  # the browser's own request shape (WebAuthn)
    ("RoutineOut", "config"),  # each routine has its own settings
    ("ApprovalOut", "action"),  # the tool's input
    ("NoticeOut", "action_data"),
    ("OutboxRow", "buttons"),  # for the Discord bot
}
OPEN_ROUTES = {"/v1/dev/routines/{name}/run"}  # development only, no app calls it
NOT_JSON = {
    "/v1/voice/speak",
    "/v1/wardrobe/collages/{file}",
    "/v1/wardrobe/items/{item_id}/photo",
    "/v1/media/poster",
}


def loose(schema: dict, components: dict, where: tuple, seen: set) -> list[str]:
    """The places under `schema` where any field at all would be accepted."""
    if ref := schema.get("$ref"):
        name = ref.rsplit("/", 1)[-1]
        if name in seen or (name, None) in OPEN:
            return []
        seen.add(name)
        return loose(components[name], components, (name, None), seen)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            return [x for s in schema[key] for x in loose(s, components, where, seen)]
    if schema.get("type") == "array":
        return loose(schema.get("items", {}), components, where, seen)
    if "properties" in schema:
        return [
            x
            for field, s in schema["properties"].items()
            for x in loose(s, components, (where[0], field), seen)
        ]
    if "type" in schema and schema["type"] != "object":
        return []
    if isinstance(extra := schema.get("additionalProperties"), dict) and extra.get("type"):
        if extra["type"] != "object":
            return []  # a map of plain values, such as role -> count
    if "enum" in schema or "const" in schema or where in OPEN:
        return []
    return [".".join(x for x in where if x)]


def test_every_json_answer_has_a_shape(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    doc = client.app.openapi()
    components = doc["components"]["schemas"]
    found = []
    for path, ops in doc["paths"].items():
        if path in OPEN_ROUTES | NOT_JSON:
            continue
        for method, op in ops.items():
            for code, response in op["responses"].items():
                if not code.startswith("2") or code == "204":
                    continue
                schema = response.get("content", {}).get("application/json", {}).get("schema", {})
                where = (f"{method.upper()} {path}", None)
                found += loose(schema, components, where, set())
    assert sorted(set(found)) == []
