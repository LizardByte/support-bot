# standard imports
from copy import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

# lib imports
import discord
import pytest

# local imports
from src.discord_bot.cogs.base_commands import BaseCommandsCog
from src.discord_bot.cogs.solutions import SolutionsCog, setup


@pytest.fixture
def solution():
    # Exercise Pycord's actual pin, reaction and thread edit payloads without connecting to Discord.
    http = AsyncMock()
    state = SimpleNamespace(http=http, self_id=1)
    guild = Mock(id=2, emojis=[])
    guild.get_thread.return_value = None
    guild.get_channel.return_value = discord.ForumChannel(guild=guild, state=state, data={
        'id': 3, 'type': 15, 'name': 'Support',
        'available_tags': [
            {'id': 10, 'name': 'linux', 'emoji_name': None},
            {'id': 11, 'name': 'Unsolved', 'emoji_name': None},
            {'id': 13, 'name': 'windows', 'emoji_name': None},
            {'id': 12, 'name': 'solved', 'emoji_name': '✅'},
        ],
    })
    data = {
        'id': 4, 'owner_id': 5, 'parent_id': 3, 'type': 11, 'name': 'Question', 'applied_tags': [10, 11],
        'thread_metadata': {
            'archived': False, 'locked': False, 'auto_archive_duration': 60, 'archive_timestamp': None,
        },
    }
    http.edit_channel.return_value = data
    thread = discord.Thread(guild=guild, state=state, data=data)
    message = discord.Message(state=state, channel=thread, data={
        'id': 6, 'type': 0, 'content': '', 'pinned': False, 'edited_timestamp': None, 'tts': False,
        'mention_everyone': False, 'attachments': [], 'embeds': [],
    })
    ctx = SimpleNamespace(
        channel=thread,
        author=discord.Object(id=5),
        interaction=SimpleNamespace(permissions=discord.Permissions.none()),
        app_permissions=discord.Permissions.all(),
        defer=AsyncMock(), respond=AsyncMock(), edit=AsyncMock(),
    )
    cog = SolutionsCog(bot=SimpleNamespace(user=discord.Object(id=1)))
    return cog, ctx, message, http


@pytest.mark.asyncio
async def test_message_command_registration_and_help():
    bot = discord.Bot(intents=discord.Intents.default())
    setup(bot)
    command = bot.get_cog('SolutionsCog').mark_as_solution
    payload = command.to_dict()
    assert payload['type'] == 3
    assert payload['name'] == 'Mark as Solution'
    assert payload['contexts'] == [discord.InteractionContextType.guild.value]
    assert payload['integration_types'] == [discord.IntegrationType.guild_install.value]
    assert 'default_member_permissions' not in payload
    assert not bot.intents.message_content
    help_text = await BaseCommandsCog.get_command_help(ctx=SimpleNamespace(), cmd=command)
    assert 'Message → Apps → Mark as Solution' in help_text
    assert '/Mark as Solution' not in help_text


@pytest.mark.asyncio
@pytest.mark.parametrize('tag_name,tag_id,emoji', [('solved', 12, '✅'), ('Solved', 92, '☑️')])
async def test_owner_solves_forum_post(solution, tag_name, tag_id, emoji):
    cog, ctx, message, http = solution
    tag = discord.ForumTag(name=tag_name, emoji=emoji)
    tag.id = tag_id
    ctx.channel.parent.available_tags[-1] = tag
    await cog.mark_as_solution.callback(cog, ctx, message)

    ctx.defer.assert_awaited_once_with(ephemeral=True)
    assert http.mock_calls == [
        call.add_reaction(4, 6, emoji),
        call.pin_message(4, 6, reason='Mark as Solution'),
        call.edit_channel(
            4, name='[Solved] Question', applied_tags=[10, tag_id], archived=True, reason='Mark as Solution',
        ),
    ]
    ctx.edit.assert_awaited_once_with(content='Solution pinned and thread closed.')


@pytest.mark.asyncio
async def test_manager_solves_regular_thread_with_server_emoji(solution):
    cog, ctx, message, http = solution
    ctx.author = discord.Object(id=7)
    ctx.interaction.permissions.manage_threads = True
    guild = ctx.channel.guild
    guild.get_channel.return_value = Mock(spec=discord.TextChannel)
    guild.emojis = [discord.GuildEmoji(guild=guild, state=Mock(), data={'id': 99, 'name': 'solved'})]

    await cog.mark_as_solution.callback(cog, ctx, message)

    http.add_reaction.assert_awaited_once_with(4, 6, 'solved:99')
    http.edit_channel.assert_awaited_once_with(4, name='[Solved] Question', archived=True, reason='Mark as Solution')


@pytest.mark.asyncio
@pytest.mark.parametrize('title', ['Question', '[Solved] Question'])
async def test_custom_tag_emoji_and_existing_solved_tag(solution, title):
    cog, ctx, message, http = solution
    ctx.channel.name = title
    guild = ctx.channel.guild
    ctx.channel.parent.available_tags.pop()
    tag = ctx.channel.parent.get_tag(11)
    tag.name = 'solved'
    tag.emoji = discord.PartialEmoji(name='', id=71)
    guild.get_emoji.return_value = discord.GuildEmoji(guild=guild, state=Mock(), data={'id': 71, 'name': 'check'})
    message.pinned = True
    ctx.app_permissions.pin_messages = False

    await cog.mark_as_solution.callback(cog, ctx, message)

    http.add_reaction.assert_awaited_once_with(4, 6, 'check:71')
    http.pin_message.assert_not_awaited()
    assert http.edit_channel.await_args.kwargs['applied_tags'] == [10, 11]
    assert http.edit_channel.await_args.kwargs.get('name', title) == '[Solved] Question'
    assert http.edit_channel.await_args.kwargs['archived'] is True


@pytest.mark.asyncio
async def test_full_forum_tag_list_does_not_drop_tags(solution, mocker):
    cog, ctx, message, http = solution
    mocker.patch.object(discord.Thread, 'applied_tags', [discord.ForumTag(name=str(i)) for i in range(5)])

    await cog.mark_as_solution.callback(cog, ctx, message)

    assert 'Remove a tag' in ctx.respond.await_args.args[0]
    assert ctx.respond.await_args.kwargs['ephemeral']
    assert not http.mock_calls


@pytest.mark.asyncio
@pytest.mark.parametrize('title,expected', [
    ('[Solved] Question', '[Solved] Question'),
    ('A' * 100, '[Solved] ' + 'A' * 91),
])
async def test_regular_thread_title_and_default_reaction(solution, title, expected):
    cog, ctx, message, http = solution
    ctx.channel.guild.get_channel.return_value = Mock(spec=discord.TextChannel)
    ctx.channel.name = title
    message.reactions = [SimpleNamespace(me=False, emoji='✅')]
    ctx.app_permissions.add_reactions = False

    await cog.mark_as_solution.callback(cog, ctx, message)

    http.add_reaction.assert_awaited_once_with(4, 6, '✅')
    assert http.edit_channel.await_args.kwargs.get('name', title) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['outside', 'other_thread', 'answer_author', 'archived', 'in_progress'])
async def test_refuse_invalid_selection(solution, case):
    cog, ctx, message, http = solution
    if case == 'outside':
        ctx.channel = Mock(spec=discord.TextChannel)
    elif case == 'other_thread':
        message.channel = discord.Object(id=8)
    elif case == 'answer_author':
        message.author = ctx.author = discord.Object(id=7)
    elif case == 'archived':
        ctx.channel.archived = True
    else:
        cog._solving.add(ctx.channel.id)

    await cog.mark_as_solution.callback(cog, ctx, message)

    assert ctx.respond.await_args.kwargs['ephemeral']
    ctx.defer.assert_not_awaited()
    assert not http.mock_calls


@pytest.mark.asyncio
@pytest.mark.parametrize('permission', ['pin_messages', 'manage_threads', 'read_message_history', 'add_reactions'])
async def test_missing_bot_permission_leaves_thread_untouched(solution, permission):
    cog, ctx, message, http = solution
    setattr(ctx.app_permissions, permission, False)

    await cog.mark_as_solution.callback(cog, ctx, message)

    assert ctx.respond.await_args.kwargs['ephemeral']
    assert permission.replace('_', ' ').title() in ctx.respond.await_args.args[0]
    assert not http.mock_calls


@pytest.mark.asyncio
@pytest.mark.parametrize('title,tag_ids', [
    ('Revised question', [10, 11]),
    ('Question', [10, 11, 13]),
    ('Revised question', [10, 11, 13]),
])
async def test_thread_edits_during_pin_cancel_solution(solution, title, tag_ids):
    cog, ctx, message, http = solution

    def update_thread(*args, **kwargs):
        # Pycord applies gateway updates to the cached thread while the pin request is pending.
        ctx.channel._update({'name': title, 'applied_tags': tag_ids})

    http.pin_message.side_effect = update_thread
    await cog.mark_as_solution.callback(cog, ctx, message)

    http.edit_channel.assert_not_awaited()
    http.unpin_message.assert_awaited_once_with(4, 6, reason='Could not mark solution')
    http.remove_own_reaction.assert_awaited_once_with(4, 6, '✅')
    assert 'try again' in ctx.edit.await_args.kwargs['content']
    assert not cog._solving


@pytest.mark.asyncio
@pytest.mark.parametrize('replace_cached_thread', [False, True])
async def test_thread_edit_preserves_existing_pin_and_reaction_on_retry(solution, replace_cached_thread):
    cog, ctx, message, http = solution
    message.pinned = True
    message.reactions = [SimpleNamespace(me=True, emoji='✅')]
    current = copy(ctx.channel) if replace_cached_thread else ctx.channel

    def rename_thread(**kwargs):
        current.name = 'Revised question'
        current.guild.get_thread.return_value = current

    ctx.defer.side_effect = rename_thread
    await cog.mark_as_solution.callback(cog, ctx, message)
    assert not http.mock_calls

    ctx.channel = current
    ctx.defer.side_effect = None
    await cog.mark_as_solution.callback(cog, ctx, message)
    assert http.mock_calls == [
        call.edit_channel(
            4, name='[Solved] Revised question', applied_tags=[10, 12], archived=True, reason='Mark as Solution',
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize('operation', ['add_reaction', 'pin_message', 'edit_channel'])
async def test_failed_solution_undoes_only_completed_steps(solution, operation):
    cog, ctx, message, http = solution
    getattr(http, operation).side_effect = discord.Forbidden(Mock(status=403, reason='Forbidden'), 'Denied')

    await cog.mark_as_solution.callback(cog, ctx, message)

    assert http.edit_channel.await_count == (operation == 'edit_channel')
    assert http.unpin_message.await_count == (operation == 'edit_channel')
    assert http.remove_own_reaction.await_count == (operation != 'add_reaction')
    assert 'could not' in ctx.edit.await_args.kwargs['content']
    assert not cog._solving


@pytest.mark.asyncio
async def test_existing_pin_and_reaction_survive_failure(solution):
    cog, ctx, message, http = solution
    message.pinned = True
    message.reactions = [SimpleNamespace(me=True, emoji='✅')]
    http.edit_channel.side_effect = discord.NotFound(Mock(status=404, reason='Not found'), 'Missing')

    await cog.mark_as_solution.callback(cog, ctx, message)

    assert http.mock_calls == [
        call.edit_channel(4, name='[Solved] Question', applied_tags=[10, 12], archived=True, reason='Mark as Solution'),
    ]
