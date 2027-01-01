"""DM-only bot owner administration commands."""

from __future__ import annotations

import logging
from collections.abc import Iterable

import discord
from discord import app_commands

log = logging.getLogger(__name__)

CONFIRM_TIMEOUT = 300
MAX_MESSAGE_LENGTH = 2000


def parse_owner_ids(value: str | None) -> frozenset[int]:
    """Parse a comma-separated list of Discord snowflake user IDs."""
    if not value or not value.strip():
        return frozenset()
    owner_ids: set[int] = set()
    for raw in value.split(","):
        token = raw.strip()
        if not token:
            continue
        parsed = parse_snowflake(token)
        if parsed is None:
            raise ValueError("BOT_OWNER_IDS must be a comma-separated list of Discord user IDs")
        owner_ids.add(parsed)
    return frozenset(owner_ids)


def parse_snowflake(value: str) -> int | None:
    """Return a validated positive 64-bit signed Discord snowflake ID, or None."""
    token = value.strip()
    if not (token.isascii() and token.isdigit() and 15 <= len(token) <= 21):
        return None
    number = int(token)
    return number if number < 2**63 else None


def is_bot_owner(owner_ids: frozenset[int], interaction: discord.Interaction) -> bool:
    """Return True only for configured bot owners in a private DM with the bot."""
    return interaction.guild_id is None and interaction.user.id in owner_ids


async def require_bot_owner(
    owner_ids: frozenset[int], interaction: discord.Interaction
) -> bool:
    """Enforce DM context and bot-owner authorization, replying ephemerally on failure."""
    if interaction.guild_id is not None:
        await interaction.response.send_message(
            "This command can only be used in a private DM with the bot.",
            ephemeral=True,
        )
        return False
    if interaction.user.id not in owner_ids:
        await interaction.response.send_message(
            "Only a configured bot owner can use this command in a private DM.",
            ephemeral=True,
        )
        return False
    return True


def _server_label(guild: discord.Guild) -> str:
    name = discord.utils.escape_markdown(guild.name)
    return f"**{name}** (`{guild.id}`)"


def paginate_lines(lines: list[str], limit: int = MAX_MESSAGE_LENGTH) -> list[str]:
    """Pack lines into Discord-sized message chunks."""
    pages: list[str] = []
    page = ""
    for line in lines:
        if not page:
            page = line
        elif len(page) + 1 + len(line) > limit:
            pages.append(page)
            page = line
        else:
            page += "\n" + line
    if page:
        pages.append(page)
    return pages


def server_list_pages(
    guilds: Iterable[discord.Guild], limit: int = MAX_MESSAGE_LENGTH
) -> list[str]:
    """Format currently connected servers into one or more Discord messages."""
    connected = sorted(guilds, key=lambda guild: (guild.name.casefold(), guild.id))
    lines = [f"**Active servers ({len(connected)})**"]
    if connected:
        for guild in connected:
            members = (
                f"{guild.member_count:,}" if getattr(guild, "member_count", None) is not None else "?"
            )
            lines.append(f"- {_server_label(guild)} — {members} members")
    else:
        lines.append("- *(none)*")
    lines.append("")
    lines.append(
        "*This bot does not store persistent per-server data, so no left servers have saved data.*"
    )
    return paginate_lines(lines, limit=limit)


class LeaveConfirmView(discord.ui.View):
    """Confirmation view for /admin leave."""

    def __init__(
        self,
        client: discord.Client,
        owner_ids: frozenset[int],
        operator_id: int,
        guild_id: int,
        server_text: str,
    ):
        super().__init__(timeout=CONFIRM_TIMEOUT)
        self.client = client
        self.owner_ids = owner_ids
        self.operator_id = operator_id
        self.guild_id = guild_id
        self.server_text = server_text
        self._acted = False
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is not None:
            await interaction.response.send_message(
                "This command can only be used in a private DM with the bot.",
                ephemeral=True,
            )
            return False
        if interaction.user.id != self.operator_id or interaction.user.id not in self.owner_ids:
            await interaction.response.send_message(
                "Only the bot owner who started this action can use these buttons.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Leave server", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if self._acted:
            return
        self._acted = True
        self.stop()
        await interaction.response.defer()
        guild = self.client.get_guild(self.guild_id)
        if guild is None:
            await interaction.edit_original_response(
                content=f"The bot is not currently in server `{self.guild_id}`.",
                view=None,
            )
            return
        await guild.leave()
        log.info(
            "Owner %s removed bot from server %s (%s)",
            interaction.user.id,
            guild.name,
            guild.id,
        )
        await interaction.edit_original_response(
            content=f"Left server {self.server_text}.",
            view=None,
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if self._acted:
            return
        self._acted = True
        self.stop()
        await interaction.response.edit_message(
            content=f"Canceled; the bot stayed in {self.server_text}.",
            view=None,
        )

    async def on_timeout(self) -> None:
        if self._acted or self.message is None:
            return
        try:
            await self.message.edit(
                content="Leave request expired; the bot stayed in the server.",
                view=None,
            )
        except discord.HTTPException:
            pass


def register_admin_commands(
    client: discord.Client,
    tree: app_commands.CommandTree,
    owner_ids: frozenset[int],
) -> app_commands.Group:
    """Register DM-only /admin commands on the command tree."""
    admin_group = app_commands.Group(
        name="admin",
        description="Bot owner server administration commands (DM only)",
        allowed_contexts=app_commands.AppCommandContext(
            guild=False, dm_channel=True, private_channel=False
        ),
        allowed_installs=app_commands.AppInstallationType(guild=True, user=False),
    )

    async def active_servers_autocomplete(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if not is_bot_owner(owner_ids, interaction):
            return []
        query = current.strip().casefold()
        choices: list[app_commands.Choice[str]] = []
        for guild in sorted(client.guilds, key=lambda item: (item.name.casefold(), item.id)):
            if query and query not in guild.name.casefold() and query not in str(guild.id):
                continue
            label = f"{guild.name[:70]} ({guild.id})"[:100]
            choices.append(app_commands.Choice(name=label, value=str(guild.id)))
            if len(choices) >= 25:
                break
        return choices

    @admin_group.command(
        name="servers",
        description="List all servers the bot is currently in",
    )
    async def admin_servers(interaction: discord.Interaction) -> None:
        if not await require_bot_owner(owner_ids, interaction):
            return
        await interaction.response.defer(thinking=True)
        for page in server_list_pages(client.guilds):
            await interaction.followup.send(page)

    @admin_group.command(
        name="leave",
        description="Make the bot leave a server",
    )
    @app_commands.describe(server="Server ID (pick from the list or paste an ID)")
    @app_commands.autocomplete(server=active_servers_autocomplete)
    async def admin_leave(interaction: discord.Interaction, server: str) -> None:
        if not await require_bot_owner(owner_ids, interaction):
            return
        guild_id = parse_snowflake(server)
        if guild_id is None:
            await interaction.response.send_message(
                "Enter a valid Discord server ID.",
                ephemeral=True,
            )
            return
        guild = client.get_guild(guild_id)
        if guild is None:
            await interaction.response.send_message(
                f"The bot is not currently in server `{guild_id}`.",
                ephemeral=True,
            )
            return
        await interaction.response.defer(thinking=True)
        label = _server_label(guild)
        members = (
            f"{guild.member_count:,}" if getattr(guild, "member_count", None) is not None else "?"
        )
        view = LeaveConfirmView(client, owner_ids, interaction.user.id, guild_id, label)
        view.message = await interaction.followup.send(
            f"**Leave server?**\n**Server**: {label}\n**Members**: {members}",
            view=view,
            wait=True,
        )

    tree.add_command(admin_group)
    return admin_group
