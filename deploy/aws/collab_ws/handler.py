"""Live code sharing on an API Gateway WebSocket API.

Replaces collaboration_service (which needs a long-running process and Redis).
Clients connect to wss://.../prod?sessionId=<id>&token=<jwt>.
"""
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import boto3
from boto3.dynamodb.conditions import Key

CONNECTION_LIFETIME_SECONDS = 3 * 60 * 60  # API Gateway closes sockets after 2 hours

_table = None
_gateway = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["CONNECTIONS_TABLE"])
    return _table


def gateway(context):
    global _gateway
    if _gateway is None:
        endpoint = f"https://{context['domainName']}/{context['stage']}"
        _gateway = boto3.client("apigatewaymanagementapi", endpoint_url=endpoint)
    return _gateway


def can_access(session_id: str, token: str) -> bool:
    """The interview service decides who belongs to a session."""
    if not token or not session_id.replace("-", "").isalnum():
        return False
    request = urllib.request.Request(
        f"{os.environ['INTERVIEW_URL']}/sessions/{urllib.parse.quote(session_id)}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"Access denied or unavailable: {error}")
        return False


def lambda_handler(event, context):
    request = event["requestContext"]
    route, connection_id = request["routeKey"], request["connectionId"]

    if route == "$connect":
        query = event.get("queryStringParameters") or {}
        session_id = query.get("sessionId", "")
        if not can_access(session_id, query.get("token", "")):
            return {"statusCode": 403}
        table().put_item(Item={
            "connectionId": connection_id,
            "sessionId": session_id,
            "expiresAt": int(time.time()) + CONNECTION_LIFETIME_SECONDS,
        })
    elif route == "$disconnect":
        table().delete_item(Key={"connectionId": connection_id})
    else:
        relay(request, connection_id, event.get("body") or "")
    return {"statusCode": 200}


def relay(request: dict, sender_id: str, body: str) -> None:
    """Send a message to everyone else in the sender's session."""
    sender = table().get_item(Key={"connectionId": sender_id}).get("Item")
    if not sender or not body:
        return
    peers = table().query(
        IndexName="bySession",
        KeyConditionExpression=Key("sessionId").eq(sender["sessionId"]),
    )["Items"]
    client = gateway(request)
    for peer in peers:
        if peer["connectionId"] == sender_id:
            continue
        try:
            client.post_to_connection(ConnectionId=peer["connectionId"], Data=body.encode())
        except client.exceptions.GoneException:
            table().delete_item(Key={"connectionId": peer["connectionId"]})
