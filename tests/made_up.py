"""A made-up shop API and made-up answers, for testing only. Nothing here comes from a real service."""
import random

SPEC = {
    "openapi": "3.1.0", "info": {"title": "Made-up shop", "version": "1"},
    "paths": {
        "/orders": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/OrderList"}}}},
                                          "default": {"$ref": "#/components/responses/Error"}}}},
        "/orders/{id}": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"allOf": [
            {"$ref": "#/components/schemas/Order"}, {"type": "object", "properties": {"history": {"type": "array", "items": {"type": "string", "format": "date-time"}}}}]}}}}}}},
        "/payments/{id}": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"oneOf": [
            {"$ref": "#/components/schemas/Card"}, {"$ref": "#/components/schemas/Cash"}]}}}}}}},
        "/stock": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0}}}}}}}},
    },
    "components": {
        "responses": {"Error": {"content": {"application/json": {"schema": {"type": "object", "required": ["title"], "properties": {"title": {"type": "string"}}}}}}},
        "schemas": {
            "OrderList": {"type": "object", "required": ["orders"], "properties": {"orders": {"type": "array", "items": {"$ref": "#/components/schemas/Order"}}}},
            "Order": {"type": "object", "required": ["id", "state"], "properties": {
                "id": {"type": "string", "pattern": "^A[0-9]+$"}, "state": {"enum": ["new", "paid", "sent"]}, "note": {"type": ["string", "null"]},
                "trend": {"type": ["string", "null"], "enum": ["up", "down"]}, "price": {"type": "number", "minimum": 0},
                "size": {"type": "object", "additionalProperties": False, "properties": {"w": {"type": "number"}, "h": {"type": "number"}}}}},
            "Card": {"type": "object", "required": ["last4"], "additionalProperties": False, "properties": {"last4": {"type": "string", "maxLength": 4}}},
            "Cash": {"type": "object", "required": ["till"], "additionalProperties": False, "properties": {"till": {"type": "integer"}}},
        }}}


def _order(rng):
    o = {"id": f"A{rng.randrange(999)}", "state": rng.choice(["new", "paid", "sent"]), "price": rng.choice([0, 3, 4.5])}
    if rng.random() < 0.6:
        o["note"] = rng.choice([None, "leave at the door"])
    if rng.random() < 0.5:
        o["trend"] = "up"
    if rng.random() < 0.6:
        o["size"] = {"w": 1, "h": 2.5}
    return o


def answers(n=80, seed=1):
    """Answers that match the document exactly."""
    rng, out = random.Random(seed), []
    for i in range(n):
        path = list(SPEC["paths"])[i % 4]
        body = {"/orders": lambda: {"orders": [_order(rng) for _ in range(rng.randrange(1, 5))]},
                "/orders/{id}": lambda: {**_order(rng), "history": ["2026-01-01T00:00:00Z"]},
                "/payments/{id}": lambda: rng.choice([{"last4": "1234"}, {"till": 3}]),
                "/stock": lambda: {"tea": rng.randrange(9), "salt": 0}}[path]()
        out.append({"path": path, "url": path, "accept": None, "at": "2026-01-01T00:00:00Z", "status": 200, "type": "application/json", "size": 200, "body": body})
    return out
