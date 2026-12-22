"""One fixed TLS destination. TLS and certificate checks stay in the client."""
import selectors
import socket

with socket.socket(fileno=0) as client, socket.create_connection(("api.deepseek.com", 443), timeout=8) as peer:
    client.settimeout(20)
    peer.settimeout(20)
    with selectors.DefaultSelector() as events:
        events.register(client, selectors.EVENT_READ, peer)
        events.register(peer, selectors.EVENT_READ, client)
        while batch := events.select(22):
            for event, _ in batch:
                data = event.fileobj.recv(65536)
                if not data:
                    raise SystemExit
                event.data.sendall(data)
