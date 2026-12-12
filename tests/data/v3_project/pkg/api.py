import asyncio

timeout = 30


class Client:
    def get(self, url, *, retries=3, verify=True):
        return self.send(url, retries)

    def put(self, url, key, /, data=None):
        return self.send(url, key)

    def old(self, a=1):
        return a

    def old(self, a=2):
        return a

    def send(self, url, retries):
        return timeout


async def fetch_all(source, lock):
    async for item in source:
        print(item)
    async with lock:
        await asyncio.sleep(timeout)
    with open("x") as handle:
        handle.read()
