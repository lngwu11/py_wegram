import asyncio


class MessageHub:
    def __init__(self):
        self.clients = {}
        self.lock = asyncio.Lock()

    async def register(self, ws, account_id: str = "") -> None:
        async with self.lock:
            self.clients[ws] = account_id or ""

    async def unregister(self, ws) -> None:
        async with self.lock:
            self.clients.pop(ws, None)

    async def publish(self, item: dict) -> None:
        try:
            from admin.accounts import current_id
            account = item.get("account") or current_id()
        except Exception:
            account = item.get("account") or ""
        payload = dict(item)
        if account:
            payload["account"] = account
        async with self.lock:
            clients = list(self.clients.items())
        dead = []
        for ws, subscribed in clients:
            if account and subscribed and subscribed != account:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.unregister(ws)


hub = MessageHub()
