"""Unit tests for DM-only bot owner /admin commands."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from discord import app_commands

from admin import (
    LeaveConfirmView,
    parse_owner_ids,
    parse_snowflake,
    register_admin_commands,
    server_list_pages,
)


def _make_client_and_tree(owner_ids: frozenset[int], guilds: list[SimpleNamespace] | None = None):
    client = discord.Client(intents=discord.Intents.default())
    client._connection._guilds = {g.id: g for g in (guilds or [])}
    tree = app_commands.CommandTree(client)
    group = register_admin_commands(client, tree, owner_ids)
    return client, tree, group


def _dm_interaction(user_id: int, guild_id: int | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        guild_id=guild_id,
        user=SimpleNamespace(id=user_id),
        response=SimpleNamespace(
            send_message=AsyncMock(),
            defer=AsyncMock(),
            edit_message=AsyncMock(),
        ),
        followup=SimpleNamespace(send=AsyncMock(return_value=AsyncMock())),
        edit_original_response=AsyncMock(),
    )


def test_parse_owner_ids():
    assert parse_owner_ids(None) == frozenset()
    assert parse_owner_ids("   ") == frozenset()
    assert parse_owner_ids("84770870936997888") == frozenset({84770870936997888})
    assert parse_owner_ids(
        " 111111111111111111, 222222222222222222 , 111111111111111111, "
    ) == frozenset({111111111111111111, 222222222222222222})
    for bad in ("abc", "0", "-5", "12345", "111111111111111111 222222222222222222", str(2**63)):
        with pytest.raises(ValueError, match="BOT_OWNER_IDS"):
            parse_owner_ids(bad)


def test_parse_snowflake():
    assert parse_snowflake(" 84770870936997888 ") == 84770870936997888
    assert parse_snowflake("123456789012345678") == 123456789012345678
    for bad in ("", "0", "-1", "123", "abc", str(2**63)):
        assert parse_snowflake(bad) is None


def test_admin_group_registration_contexts_and_installs():
    client, _tree, group = _make_client_and_tree(frozenset({84770870936997888}))
    assert group.name == "admin"
    assert {cmd.name for cmd in group.commands} == {"servers", "leave"}
    assert (
        group.allowed_contexts.guild,
        group.allowed_contexts.dm_channel,
        group.allowed_contexts.private_channel,
    ) == (False, True, False)
    assert (group.allowed_installs.guild, group.allowed_installs.user) == (True, False)
    asyncio.run(client.close())


def test_server_list_pages_escapes_markdown_sorts_and_paginates():
    guilds = [
        SimpleNamespace(id=200000000000000000, name="Zeta", member_count=42),
        SimpleNamespace(id=100000000000000000, name="Alpha *Guild*", member_count=7),
    ]
    pages = server_list_pages(guilds)
    assert len(pages) == 1
    body = pages[0]
    assert "**Active servers (2)**" in body
    assert "- **Alpha \\*Guild\\*** (`100000000000000000`) — 7 members" in body
    assert "- **Zeta** (`200000000000000000`) — 42 members" in body
    assert body.index("Alpha") < body.index("Zeta")

    split = server_list_pages(guilds, limit=95)
    assert len(split) > 1
    assert all(len(page) <= 95 for page in split)


def test_admin_servers_enforces_dm_and_owner():
    async def run():
        owner = 84770870936997888
        guild = SimpleNamespace(id=100000000000000001, name="Test Guild", member_count=5)
        client, _tree, group = _make_client_and_tree(frozenset({owner}), [guild])
        servers_cmd = group.get_command("servers")

        in_guild = _dm_interaction(owner, guild_id=guild.id)
        await servers_cmd.callback(in_guild)
        in_guild.response.send_message.assert_awaited_once()
        assert "private DM" in in_guild.response.send_message.await_args.args[0]

        stranger = _dm_interaction(999999999999999999)
        await servers_cmd.callback(stranger)
        stranger.response.send_message.assert_awaited_once()
        assert "configured bot owner" in stranger.response.send_message.await_args.args[0]

        valid = _dm_interaction(owner)
        await servers_cmd.callback(valid)
        valid.followup.send.assert_awaited_once()
        assert "Test Guild" in valid.followup.send.await_args.args[0]
        await client.close()

    asyncio.run(run())


def test_admin_leave_autocomplete_confirm_cancel_and_timeout():
    async def run():
        owner = 84770870936997888
        gid = 500000000000000001
        guild = SimpleNamespace(id=gid, name="Leave Me", member_count=15, leave=AsyncMock())
        client, _tree, group = _make_client_and_tree(frozenset({owner}), [guild])
        leave_cmd = group.get_command("leave")
        leave_ac = leave_cmd._params["server"].autocomplete

        # Autocomplete denies non-owners and guild invocations.
        assert await leave_ac(_dm_interaction(999999999999999999), "") == []
        assert await leave_ac(_dm_interaction(owner, guild_id=gid), "") == []
        choices = await leave_ac(_dm_interaction(owner), "leave")
        assert [(c.value, "Leave Me" in c.name) for c in choices] == [(str(gid), True)]

        # Rejects invalid ID and unknown guild.
        bad = _dm_interaction(owner)
        await leave_cmd.callback(bad, "not-an-id")
        assert "valid Discord server ID" in bad.response.send_message.await_args.args[0]

        missing = _dm_interaction(owner)
        await leave_cmd.callback(missing, "500000000000000099")
        assert "not currently in server" in missing.response.send_message.await_args.args[0]

        # Confirm flow leaves the guild once and blocks double-clicks.
        event = _dm_interaction(owner)
        await leave_cmd.callback(event, str(gid))
        view = event.followup.send.await_args.kwargs["view"]
        assert isinstance(view, LeaveConfirmView)

        other_owner = _dm_interaction(999999999999999999)
        assert not await view.interaction_check(other_owner)

        click = _dm_interaction(owner)
        assert await view.interaction_check(click)
        await view.confirm.callback(click)
        await view.confirm.callback(click)
        guild.leave.assert_awaited_once()
        assert "Left server" in click.edit_original_response.await_args.kwargs["content"]

        # Cancel flow leaves the bot in the guild.
        guild.leave.reset_mock()
        cancel_event = _dm_interaction(owner)
        await leave_cmd.callback(cancel_event, str(gid))
        cancel_view = cancel_event.followup.send.await_args.kwargs["view"]
        cancel_click = _dm_interaction(owner)
        await cancel_view.cancel.callback(cancel_click)
        guild.leave.assert_not_awaited()
        assert "Canceled" in cancel_click.response.edit_message.await_args.kwargs["content"]

        # Timeout marks the message expired and removes buttons.
        timeout_view = LeaveConfirmView(client, frozenset({owner}), owner, gid, "**Leave Me**")
        timeout_view.message = SimpleNamespace(edit=AsyncMock())
        await timeout_view.on_timeout()
        timeout_view.message.edit.assert_awaited_once()
        assert "expired" in timeout_view.message.edit.await_args.kwargs["content"]
        await client.close()

    asyncio.run(run())
