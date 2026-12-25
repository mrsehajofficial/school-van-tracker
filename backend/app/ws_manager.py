"""In-memory WebSocket connection registry grouped by van and device."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class ClientSocket:
    websocket: WebSocket
    van_id: int
    device_id: str
    role: str


class ConnectionManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._by_van: dict[int, set[ClientSocket]] = defaultdict(set)
        self._by_device: dict[str, set[ClientSocket]] = defaultdict(set)

    async def connect(self, websocket: WebSocket, van_id: int, device_id: str, role: str) -> ClientSocket:
        await websocket.accept()
        client = ClientSocket(websocket=websocket, van_id=van_id, device_id=device_id, role=role)
        async with self._lock:
            self._by_van[van_id].add(client)
            self._by_device[device_id].add(client)
        return client

    async def disconnect(self, client: ClientSocket) -> None:
        async with self._lock:
            van_set = self._by_van.get(client.van_id)
            if van_set:
                van_set.discard(client)
                if not van_set:
                    del self._by_van[client.van_id]
            dev_set = self._by_device.get(client.device_id)
            if dev_set:
                dev_set.discard(client)
                if not dev_set:
                    del self._by_device[client.device_id]

    async def _send_batch(self, clients: list[ClientSocket], payload: dict) -> None:
        dead: list[ClientSocket] = []
        for client in clients:
            try:
                await client.websocket.send_json(payload)
            except Exception as exc:
                logger.debug("Pruning dead WS client %s: %s", client.device_id, exc)
                dead.append(client)
        for client in dead:
            await self.disconnect(client)

    async def broadcast_van(self, van_id: int, payload: dict) -> None:
        async with self._lock:
            clients = list(self._by_van.get(van_id, ()))
        if clients:
            await self._send_batch(clients, payload)

    async def send_to_device(self, device_id: str, payload: dict) -> None:
        async with self._lock:
            clients = list(self._by_device.get(device_id, ()))
        if clients:
            await self._send_batch(clients, payload)


ws_manager = ConnectionManager()
