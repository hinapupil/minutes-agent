from __future__ import annotations

import asyncio
import json
import unittest
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException

from minutes_agent.config import Settings
from minutes_agent.firestore import FirestoreRepository
from minutes_agent.models import ActionItem, MeetingRecord
from minutes_agent.workflow import MinutesWorkflow


def _run(coroutine: Any) -> Any:
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coroutine)
    finally:
        loop.close()


class _Snapshot:
    def __init__(self, data: dict[str, Any] | None) -> None:
        self.exists = data is not None
        self._data = data

    def to_dict(self) -> dict[str, Any] | None:
        return dict(self._data) if self._data is not None else None


class _Document:
    def __init__(self, docs: dict[str, dict[str, Any]], key: str) -> None:
        self._docs = docs
        self._key = key

    def get(self) -> _Snapshot:
        return _Snapshot(self._docs.get(self._key))

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        self._docs[self._key] = {**self._docs.get(self._key, {}), **data}


class _Query:
    def __init__(self, docs: dict[str, dict[str, Any]], rows: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._rows = rows

    def document(self, key: str) -> _Document:
        return _Document(self._docs, key)

    def where(self, field: str, op: str, value: Any) -> _Query:
        match = {
            ">=": lambda x: x >= value,
            "<": lambda x: x < value,
            "in": lambda x: x in value,
        }[op]
        return _Query(self._docs, [row for row in self._rows if match(row[field])])

    def limit(self, count: int) -> _Query:
        return _Query(self._docs, self._rows[:count])

    def stream(self) -> list[_Snapshot]:
        return [_Snapshot(row) for row in self._rows]


class _Client:
    def __init__(self, items: list[ActionItem]) -> None:
        self.docs = {item.action_id: item.model_dump(mode="python") for item in items}

    def collection(self, name: str) -> _Query:
        return _Query(self.docs, sorted(self.docs.values(), key=lambda row: row["action_id"]))


def _item(action_id: str, title: str = "資料を作る", **kwargs: Any) -> ActionItem:
    return ActionItem(action_id=action_id, meeting_id="m1", title=title, **kwargs)


def _repository(*items: ActionItem) -> FirestoreRepository:
    repository = FirestoreRepository.__new__(FirestoreRepository)
    repository._client = _Client(list(items))
    return repository


def _statuses(repository: FirestoreRepository) -> dict[str, str]:
    return {key: row["status"] for key, row in repository._client.docs.items()}


class _Request:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.headers = {"X-Signature-Ed25519": "s", "X-Signature-Timestamp": "t"}
        self._body = json.dumps(payload).encode("utf-8")

    async def body(self) -> bytes:
        return self._body


def _interact(repository: FirestoreRepository, name: str, **options: str) -> dict[str, Any]:
    from api import interactions

    payload = {
        "type": 2,
        "data": {"name": name, "options": [{"name": k, "value": v} for k, v in options.items()]},
    }
    with (
        patch.object(interactions, "verify_discord_signature", return_value=True),
        patch.object(
            interactions,
            "MinutesWorkflow",
            lambda settings: MinutesWorkflow(settings, repository=repository),
        ),
    ):
        response = _run(
            interactions.handle_interaction(
                _Request(payload), None, Settings(discord_public_key="k")
            )
        )
    return response["data"]


class ActionDoneInteractionTest(unittest.TestCase):
    def test_unique_prefix_completes_item(self) -> None:
        repository = _repository(_item("f9bec8167f63"), _item("a1b2c3d4e5f6"))

        data = _interact(repository, "action-done", id="f9be")

        self.assertEqual(data["content"], "✅ `f9bec8` 資料を作る を完了にしました")
        self.assertNotIn("flags", data)
        self.assertEqual(
            _statuses(repository), {"f9bec8167f63": "completed", "a1b2c3d4e5f6": "open"}
        )

    def test_uppercase_prefix_is_accepted(self) -> None:
        repository = _repository(_item("f9bec8167f63"))

        _interact(repository, "action-done", id=" F9BE ")

        self.assertEqual(_statuses(repository), {"f9bec8167f63": "completed"})

    def test_ambiguous_prefix_lists_candidates_and_changes_nothing(self) -> None:
        repository = _repository(
            _item("f9be00000001", "議事録を送る"),
            _item("f9be00000002", "会場を予約する", status="completed"),
        )

        data = _interact(repository, "action-done", id="f9be")

        self.assertIn("`f9be00000001` 議事録を送る", data["content"])
        self.assertIn("`f9be00000002` 会場を予約する（完了済み）", data["content"])
        self.assertEqual(data["flags"], 64)
        self.assertEqual(
            _statuses(repository), {"f9be00000001": "open", "f9be00000002": "completed"}
        )

    def test_many_candidates_stay_under_discord_limit(self) -> None:
        repository = _repository(*[_item(f"f9be{i:08x}", "長" * 1000) for i in range(30)])

        data = _interact(repository, "action-done", id="f9be")

        self.assertEqual(data["content"].count("\n- `"), 5)
        self.assertIn("ほかにも", data["content"])
        self.assertLessEqual(len(data["content"]), 2000)
        self.assertEqual(set(_statuses(repository).values()), {"open"})

    def test_prefix_shorter_than_four_is_rejected(self) -> None:
        repository = _repository(_item("f9bec8167f63"))

        data = _interact(repository, "action-done", id="f9b")

        self.assertIn("4桁以上", data["content"])
        self.assertEqual(_statuses(repository), {"f9bec8167f63": "open"})

    def test_non_hex_input_is_not_found(self) -> None:
        repository = _repository(_item("f9bec8167f63"))

        data = _interact(repository, "action-done", id="f9be/x")

        self.assertIn("見つかりませんでした", data["content"])
        self.assertEqual(_statuses(repository), {"f9bec8167f63": "open"})


class ShortIdDisplayTest(unittest.TestCase):
    def test_actions_command_shows_six_characters(self) -> None:
        data = _interact(_repository(_item("f9bec8167f63")), "actions")

        self.assertIn("`f9bec8` 資料を作る", data["content"])
        self.assertNotIn("f9bec8167f63", data["content"])

    def test_minutes_post_and_reminder_show_six_characters(self) -> None:
        from minutes_agent.discord import DiscordNotifier

        notifier = DiscordNotifier(Settings(discord_webhook_url="https://example.invalid/hook"))
        items = [_item("f9bec8167f63")]
        meeting = MeetingRecord(guild_id="g", channel_id="c")
        with patch.object(DiscordNotifier, "_post_json") as post:
            notifier.post_minutes(meeting, items)
            notifier.post_action_reminder(items)

        for call in post.call_args_list:
            content = call.args[1]["content"]
            self.assertIn("`f9bec8`", content)
            self.assertNotIn("f9bec8167f63", content)


class _Context:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.followup = self

    async def defer(self, ephemeral: bool = False) -> None:
        pass

    async def send(self, content: str, ephemeral: bool = False) -> None:
        self.sent.append(content)


class GatewayBotTest(unittest.TestCase):
    def _run_action_done(self, repository: FirestoreRepository, action_id: str) -> str:
        from api import main
        from api.tasks import CompleteActionRequest
        from bot.commands.actions import ActionsCog
        from minutes_agent.api_client import AgentApiClient

        settings = Settings(agent_api_token="token", agent_api_base_url="http://api.invalid")

        def urlopen(request: Any, timeout: int) -> Any:
            import io
            import urllib.error

            try:
                body = main.action_done_command(
                    CompleteActionRequest(**json.loads(request.data)), None, "token", None
                )
            except HTTPException as exc:
                raise urllib.error.HTTPError(
                    request.full_url,
                    exc.status_code,
                    "error",
                    None,
                    io.BytesIO(json.dumps({"detail": exc.detail}).encode("utf-8")),
                ) from exc
            return io.BytesIO(json.dumps(body).encode("utf-8"))

        context = _Context()
        with (
            patch.object(main, "get_settings", return_value=settings),
            patch.object(
                main,
                "MinutesWorkflow",
                lambda s: MinutesWorkflow(s, repository=repository),
            ),
            patch("minutes_agent.api_client.urllib.request.urlopen", urlopen),
        ):
            cog = ActionsCog(settings)
            self.assertIsInstance(cog._client, AgentApiClient)
            _run(ActionsCog.action_done.callback(cog, context, action_id))
        return context.sent[0]

    def test_unique_prefix(self) -> None:
        repository = _repository(_item("f9bec8167f63"))

        self.assertEqual(
            self._run_action_done(repository, "f9be"), "`f9bec8` 資料を作る を完了にしました"
        )

    def test_ambiguous_prefix_shows_readable_candidates(self) -> None:
        repository = _repository(
            _item("f9be00000001", "議事録を送る"), _item("f9be00000002", "会場を予約する")
        )

        content = self._run_action_done(repository, "f9be")

        self.assertIn("`f9be00000001` 議事録を送る", content)
        self.assertIn("`f9be00000002` 会場を予約する", content)
        self.assertNotIn("HTTP", content)

    def test_list_shows_six_characters(self) -> None:
        from bot.commands.actions import _format_actions

        content = _format_actions([_item("f9bec8167f63").model_dump(mode="json")])

        self.assertIn("`f9bec8`", content)
        self.assertNotIn("f9bec8167f63", content)


if __name__ == "__main__":
    unittest.main()
