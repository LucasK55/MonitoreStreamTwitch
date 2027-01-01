"""Pruebas de avisos duplicados. Ejecutar con: python -m unittest"""

import asyncio
import logging
import queue
import unittest
from types import SimpleNamespace
from unittest import mock

import bot_core

REAL_SLEEP = asyncio.sleep


class FakeClient:
    """Cliente de Discord sin red: guarda los eventos y corre el guion de la prueba."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.user = "bot"

    def event(self, fn):
        setattr(self, fn.__name__, fn)
        return fn

    def is_closed(self):
        return False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def start(self, token):
        await self.on_ready()
        await self.scenario()


class FakeTwitch:
    """API de Twitch que responde lo que indica la prueba, una respuesta por consulta."""

    def __init__(self):
        self.answers = queue.Queue()
        self.queries = []

    def get_live_streams(self, channels):
        self.queries.append(list(channels))
        live = self.answers.get(timeout=5)
        return {c: {"title": ""} for c in live if c in channels}


class DuplicateAlertsTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.twitch = FakeTwitch()
        self.opened = []

    def run_bot(self, scenario, channels=("foo",)):
        async def script():
            await self.until_queries(1)
            await scenario()

        runner = bot_core.BotRunner({"discord_token": "x", "twitch_channels": list(channels)})
        runner._make_twitch_api = lambda: self.twitch
        with mock.patch.object(bot_core.discord, "Client", lambda **kw: self.client), \
                mock.patch.object(bot_core, "open_stream_and_send_message",
                                  lambda url, cfg, paste: self.opened.append(url)), \
                mock.patch.object(bot_core.asyncio, "sleep", lambda s: REAL_SLEEP(0)):
            self.client = FakeClient(script)

            async def main():
                try:
                    await asyncio.wait_for(runner._main(), 10)
                finally:
                    self.twitch.answers.put([])  # libera el hilo de la consulta pendiente

            asyncio.run(main())

    async def until_queries(self, n):
        for _ in range(1000):
            if len(self.twitch.queries) >= n:
                return
            await REAL_SLEEP(0.005)
        self.fail("el monitor no volvió a consultar a Twitch")

    async def api(self, *live):
        """Twitch responde estos canales en vivo; espera a que el bot lo procese."""
        n = len(self.twitch.queries)
        self.twitch.answers.put(live)
        await self.until_queries(n + 1)

    async def discord(self, url):
        await self.client.on_message(SimpleNamespace(author="otro", content=f"@everyone {url}"))

    def test_discord_first_then_api_opens_once(self):
        async def scenario():
            await self.discord("https://www.twitch.tv/Foo?ref=x")
            await self.api("foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 1)

    def test_api_first_then_discord_opens_once(self):
        async def scenario():
            await self.api("foo")
            await self.discord("<https://twitch.tv/foo>")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 1)

    def test_api_still_offline_after_discord_does_not_reopen(self):
        async def scenario():
            await self.discord("https://twitch.tv/foo")
            await self.api()
            await self.api("foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 1)

    def test_next_stream_opens_again(self):
        async def scenario():
            await self.discord("https://twitch.tv/foo")
            await self.api("foo")
            await self.api()
            await self.discord("https://twitch.tv/foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 2)

    def test_short_stream_seen_once_by_api_does_not_block_the_next(self):
        async def scenario():
            await self.api("foo")
            await self.api()
            await self.discord("https://twitch.tv/foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 2)

    def test_discord_channel_outside_list_is_followed_until_it_ends(self):
        async def scenario():
            await self.discord("https://twitch.tv/bar")
            await self.api()  # consulta que ya estaba en curso
            await self.api("bar")
            await self.discord("https://twitch.tv/bar")
            self.assertEqual(len(self.opened), 1)
            await self.api()
            await self.discord("https://twitch.tv/bar")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 2)

    def test_unconfirmed_discord_alert_expires(self):
        async def scenario():
            await self.discord("https://twitch.tv/foo")
            later = bot_core.time.time() + 3600
            with mock.patch.object(bot_core.time, "time", lambda: later):
                await self.discord("https://twitch.tv/foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 2)

    def test_links_that_are_not_a_channel_always_open(self):
        async def scenario():
            await self.discord("https://www.twitch.tv/foo/clip/abc")
            await self.discord("https://www.twitch.tv/videos/1")
            await self.discord("https://www.twitch.tv/videos/2")
            await self.api("foo")
        self.run_bot(scenario)
        self.assertEqual(len(self.opened), 4)


if __name__ == "__main__":
    unittest.main()
