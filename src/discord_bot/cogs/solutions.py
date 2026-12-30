# standard imports
from contextlib import AsyncExitStack

# lib imports
import discord


def _solved_tag(thread: discord.Thread) -> discord.ForumTag | None:
    parent = thread.parent
    if isinstance(parent, discord.ForumChannel):
        return discord.utils.find(lambda tag: tag.name.strip().casefold() == 'solved', parent.available_tags)
    return None


def _solved_emoji(guild: discord.Guild, tag: discord.ForumTag | None) -> discord.GuildEmoji | str:
    if tag and tag.emoji:
        if tag.emoji.id is None:
            return tag.emoji.name
        # Discord omits the name of a custom tag emoji, but reactions need it.
        emoji = guild.get_emoji(tag.emoji.id)
        if emoji and emoji.is_usable():
            return emoji
    solved = discord.utils.find(lambda item: item.name.casefold() == 'solved' and item.is_usable(), guild.emojis)
    return solved or '✅'


def _solved_fields(thread: discord.Thread, tag: discord.ForumTag | None) -> dict | None:
    fields = {}
    if not thread.name.casefold().startswith('[solved]'):
        fields['name'] = f'[Solved] {thread.name}'[:100]

    if tag:
        tags = [item for item in thread.applied_tags if item.name.strip().casefold() != 'unsolved']
        if tag not in tags:
            tags.append(tag)
        # Discord permits five tags per post. Never drop an unrelated tag to make room.
        if len(tags) > 5:
            return None
        fields['applied_tags'] = tags

    return fields


class SolutionsCog(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._solving: set[int] = set()

    @discord.message_command(
        name='Mark as Solution',
        contexts={discord.InteractionContextType.guild},
        integration_types={discord.IntegrationType.guild_install},
    )
    async def mark_as_solution(self, ctx: discord.ApplicationContext, message: discord.Message):
        """The thread creator or a member with Manage Threads can pin an answer and close the thread."""
        thread = ctx.channel
        if not isinstance(thread, discord.Thread) or message.channel.id != thread.id:
            await ctx.respond('Select a message inside a thread to mark it as a solution.', ephemeral=True)
            return
        if ctx.author.id != thread.owner_id and not ctx.interaction.permissions.manage_threads:
            await ctx.respond(
                'Only the thread creator or someone with Manage Threads can mark a solution.',
                ephemeral=True,
            )
            return
        if thread.archived or thread.id in self._solving:
            await ctx.respond('This thread is already closed or being marked as solved.', ephemeral=True)
            return

        self._solving.add(thread.id)
        try:
            await self._solve(ctx, thread, message)
        finally:
            self._solving.discard(thread.id)

    async def _solve(self, ctx: discord.ApplicationContext, thread: discord.Thread, message: discord.Message):
        tag = _solved_tag(thread)
        fields = _solved_fields(thread, tag)
        if fields is None:
            await ctx.respond('Remove a tag to make room for the solved tag, then try again.', ephemeral=True)
            return

        emoji = _solved_emoji(thread.guild, tag)
        reaction = discord.utils.get(message.reactions, emoji=emoji)
        required = discord.Permissions(
            manage_threads=True,
            read_message_history=True,
            add_reactions=reaction is None,
            pin_messages=not message.pinned,
        )
        missing = [name.replace('_', ' ').title() for name, enabled in required - ctx.app_permissions if enabled]
        if missing:
            await ctx.respond(f"I need {', '.join(missing)} to mark a solution.", ephemeral=True)
            return

        await ctx.defer(ephemeral=True)
        try:
            async with AsyncExitStack() as rollback:
                if reaction is None or not reaction.me:
                    await message.add_reaction(emoji)
                    rollback.push_async_callback(message.remove_reaction, emoji, self.bot.user)
                if not message.pinned:
                    await message.pin(reason='Mark as Solution')
                    rollback.push_async_callback(message.unpin, reason='Could not mark solution')

                # Gateway updates can change the title or tags while the reaction and pin are in flight.
                current = thread.guild.get_thread(thread.id) or thread
                if _solved_fields(current, _solved_tag(current)) != fields:
                    result = 'The thread changed while marking the solution. Please try again.'
                else:
                    await current.edit(archived=True, reason='Mark as Solution', **fields)
                    rollback.pop_all()
                    result = 'Solution pinned and thread closed.'
        except discord.HTTPException as error:
            result = f'Discord could not mark the solution (error {error.code}). Please try again.'
        await ctx.edit(content=result)


def setup(bot: discord.Bot):
    bot.add_cog(SolutionsCog(bot=bot))
