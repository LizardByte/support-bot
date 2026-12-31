<div align="center">
  <img
    src="https://raw.githubusercontent.com/LizardByte/.github/refs/heads/master/branding/logos/logo.svg"
    alt="LizardByte icon"
    width="256"
  />
  <h1 align="center">support-bot</h1>
  <h4 align="center">Discord and reddit bot to help manage LizardByte communities.</h4>
</div>

<div align="center">
  <a href="https://github.com/LizardByte/support-bot/actions/workflows/ci.yml?query=branch%3Amaster"><img src="https://img.shields.io/github/actions/workflow/status/lizardbyte/support-bot/ci.yml.svg?branch=master&label=build&logo=github&style=for-the-badge" alt="GitHub Workflow Status"></a>
  <a href="https://codecov.io/gh/LizardByte/support-bot"><img src="https://img.shields.io/endpoint.svg?url=https%3A%2F%2Fapp.lizardbyte.dev%2Fdashboard%2Fshields%2Fcodecov%2Fsupport-bot.json&style=for-the-badge&logo=codecov" alt="Codecov"></a>
  <a href="https://sonarcloud.io/project/overview?id=LizardByte_support-bot"><img src="https://img.shields.io/sonar/quality_gate/LizardByte_support-bot.svg?server=https%3A%2F%2Fsonarcloud.io&style=for-the-badge&logo=sonarqubecloud&label=sonarcloud" alt="SonarCloud"></a>
</div>

## Overview

Support bot written in python to help manage LizardByte communities. The current focus is Discord and Reddit, but other
platforms such as GitHub discussions/issues might be added in the future.

### Discord Slash Commands

| command  | description                                              |
|----------|----------------------------------------------------------|
| /help    | Return help message, for a list of all possible commands |

### Mark as Solution

In an active Discord thread or forum post, right-click the answer and choose **Apps → Mark as Solution**.
Only the thread creator or a member with **Manage Threads** in that channel can use it. Discord may show the
command elsewhere in the server, but the bot rejects it outside threads.

The bot reacts to the answer, pins it, prefixes the thread title with `[Solved]` and archives the thread
without locking it. If the parent forum has a `solved` tag, the bot also applies it and uses its emoji.
It matches tag names regardless of case, replaces an `unsolved` tag and keeps other tags. If adding the tag
would exceed the five-tag limit, the bot asks you to make room before changing anything. Without a tag emoji,
it uses the server's `:solved:` emoji or ✅.

Grant the bot **Read Message History**, **Add Reactions**, **Pin Messages** and **Manage Threads** in the
parent channel. This command requires no privileged intents and does not store message content.

## Instructions

### Discord

* Setup an application at [discord developer portal](https://discord.com/developers/applications).
* On the `Bot` page, copy the `Token`.
* Do not enable privileged gateway intents. The bot uses non-privileged message events and fetches individual server
  members on demand.

### Reddit

* Set up an application at [reddit apps](https://www.reddit.com/prefs/apps/).
  * The redirect uri should be https://localhost:8080
  * Take note of the `client_id` and `client_secret`

### Environment Variables

* Add the following as environment variables or in a `.env` file (use `sample.env` as an example).

> [!TIP]
> If using Docker, these can be arguments.

> [!WARNING]
> Never publicly expose your tokens, secrets, or ids.

| variable                         | required | default                                              | description                                                                                |
|----------------------------------|----------|------------------------------------------------------|--------------------------------------------------------------------------------------------|
| DATA_REPO                        | False    | `https://github.com/LizardByte/support-bot-data`     | Repository to store persistent data. This repository should be private!                    |
| DATA_REPO_BRANCH                 | False    | `master`                                             | Branch to store persistent data.                                                           |
| DISCORD_AUTOBAN_CHANNEL_ID       | False    | `None`                                               | Channel ID where any message posted results in an automatic ban (7-day message deletion).  |
| DISCORD_BOT_TOKEN                | True     | `None`                                               | Token from Bot page on discord developer portal.                                           |
| DISCORD_CLIENT_ID                | True     | `None`                                               | Discord OAuth2 client id.                                                                  |
| DISCORD_CLIENT_SECRET            | True     | `None`                                               | Discord OAuth2 client secret.                                                              |
| DISCORD_GITHUB_STATUS_CHANNEL_ID | True     | `None`                                               | Channel ID to send GitHub status updates to.                                               |
| DISCORD_LEVEL_UP_CHANNEL_ID      | False    | `None`                                               | Channel ID to send user level up messages to.                                              |
| DISCORD_LOG_CHANNEL_ID           | False    | `None`                                               | Channel ID to send bot log messages to. This should be a private channel.                  |
| DISCORD_REDDIT_CHANNEL_ID        | True     | `None`                                               | Channel ID to send Reddit post updates to.                                                 |
| DISCORD_REDIRECT_URI             | False    | `https://localhost:8080/discord/callback`            | The redirect uri for OAuth2. Must be publicly accessible.                                  |
| DISCORD_SPONSORS_CHANNEL_ID      | True     | `None`                                               | Channel ID to send sponsorship updates to.                                                 |
| GIT_USER_EMAIL                   | True     | `None`                                               | Email address for git commits.                                                             |
| GIT_USER_NAME                    | True     | `None`                                               | Username for git commits.                                                                  |
| GIT_TOKEN                        | True     | `None`                                               | GitHub personal access token. Must have `repo` write access. Falls back to `GITHUB_TOKEN`. |
| GITHUB_CLIENT_ID                 | True     | `None`                                               | GitHub OAuth2 client id.                                                                   |
| GITHUB_CLIENT_SECRET             | True     | `None`                                               | GitHub OAuth2 client secret.                                                               |
| GITHUB_REDIRECT_URI              | False    | `https://localhost:8080/github/callback`             | The redirect uri for OAuth2. Must be publicly accessible.                                  |
| GITHUB_TOKEN                     | True     | `None`                                               | GitHub personal access token. Must have `read:org`                                         |
| GITHUB_WEBHOOK_SECRET_KEY        | True     | `None`                                               | A secret value to ensure webhooks are from trusted sources.                                |
| GRAVATAR_EMAIL                   | False    | `None`                                               | Gravatar email address for bot avatar.                                                     |
| PRAW_CLIENT_ID                   | True     | `None`                                               | `client_id` from reddit app setup page.                                                    |
| PRAW_CLIENT_SECRET               | True     | `None`                                               | `client_secret` from reddit app setup page.                                                |
| PRAW_SUBREDDIT                   | True     | `None`                                               | Subreddit to monitor (reddit user should be moderator of the subreddit)                    |
| REDDIT_USERNAME                  | True     | `None`                                               | Reddit username                                                                            |
| REDDIT_PASSWORD                  | True     | `None`                                               | Reddit password                                                                            |
| SUPPORT_COMMANDS_REPO            | False    | `https://github.com/LizardByte/support-bot-commands` | Repository for support commands.                                                           |
| SUPPORT_COMMANDS_BRANCH          | False    | `master`                                             | Branch for support commands.                                                               |

### Logging

The bot writes the same UTC log records to stdout and `data/logs/support-bot.log`. Only terminal output uses color.
Files use UTF-8 and LF. At 10 MiB, rotation keeps the five most recent backups as `support-bot.1.log` through
`support-bot.5.log`. Older `support-bot.log.1` style backups are left untouched.

Set `DISCORD_LOG_CHANNEL_ID` to a private channel to receive warnings and errors. The bot queues the first 50
notifications during startup. Long messages are shortened for Discord only. The log file retains the complete message.

### Install

Install Git, then use uv to install the project and its dependencies:

```bash
uv sync --locked
```

For development (includes test dependencies):

```bash
uv sync --locked --extra dev
```

Run tests:

```bash
uv run --locked --extra dev pytest
```

### Start

```bash
uv run --locked python -m src
```

* Invite bot to server:
  * `https://discord.com/api/oauth2/authorize?client_id=<the client id of the bot>&permissions=8&scope=bot%20applications.commands`
