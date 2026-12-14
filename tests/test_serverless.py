"""The Lambda-only code paths, without AWS."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def handler(monkeypatch):
    spec = importlib.util.spec_from_file_location("collab_ws", ROOT / "deploy/aws/collab_ws/handler.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "collab_ws", module)
    spec.loader.exec_module(module)

    class Table:
        items: dict = {}

        def put_item(self, Item):
            self.items[Item["connectionId"]] = Item

        def get_item(self, Key):
            item = self.items.get(Key["connectionId"])
            return {"Item": item} if item else {}

        def delete_item(self, Key):
            self.items.pop(Key["connectionId"], None)

        def query(self, **kwargs):
            session = kwargs["KeyConditionExpression"].get_expression()["values"][1]
            return {"Items": [i for i in self.items.values() if i["sessionId"] == session]}

    class Gone(Exception):
        pass

    class Gateway:
        sent: list = []

        class exceptions:
            GoneException = Gone

        def post_to_connection(self, ConnectionId, Data):
            if ConnectionId == "stale":
                raise Gone()
            self.sent.append((ConnectionId, Data))

    module._table, module._gateway = Table(), Gateway()
    monkeypatch.setattr(module, "can_access", lambda session, token: token == "good")
    return module


def event(route, connection, session="s1", token="good", body=None):
    return {
        "requestContext": {"routeKey": route, "connectionId": connection},
        "queryStringParameters": {"sessionId": session, "token": token},
        "body": body,
    }


def test_collaboration_relay(handler):
    pytest.importorskip("boto3")

    def call(*args, **kwargs):
        return handler.lambda_handler(event(*args, **kwargs), None)["statusCode"]

    assert call("$connect", "intruder", token="bad") == 403
    for connection, session in (("a", "s1"), ("b", "s1"), ("stale", "s1"), ("other", "s2")):
        assert call("$connect", connection, session=session) == 200

    call("$default", "a", body="hello")
    assert handler._gateway.sent == [("b", b"hello")]
    assert "stale" not in handler._table.items

    call("$disconnect", "b")
    assert set(handler._table.items) == {"a", "other"}

    call("$default", "intruder", body="x")  # never connected: ignored
    assert len(handler._gateway.sent) == 1
