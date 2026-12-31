"""
Logging configuration module for the support bot.

This module provides a centralized logging configuration with multiple handlers:
- Console output with color support
- Rotating file handler (rotates when file reaches max size, keeps 5 files)
- Discord channel handler for warnings and errors
"""

# standard imports
import asyncio
from datetime import UTC, datetime
import logging
import os
from typing import Optional

# lib imports
import discord
from lizardbyte_common.logging import BACKUP_COUNT, MAX_BYTES, Formatter, RollingFileHandler, console_handler


class DiscordHandler(logging.Handler):
    """
    Custom logging handler that sends log messages to a Discord channel.

    Messages logged before the bot is ready are queued and sent once the bot is initialized.
    """

    def __init__(self, level=logging.WARNING, *, project_root: str = ""):
        super().__init__(level)
        self.setFormatter(Formatter(project_root))
        self.bot = None
        self.channel_id = None
        self._setup_complete = False
        self._message_queue = []  # Queue for messages before bot is ready
        self._max_queue_size = 50  # Limit queue size to prevent memory issues
        self._pending_tasks = set()  # Track active tasks to prevent garbage collection

    def setup(self, bot, channel_id: Optional[int] = None):
        """
        Setup the Discord handler with a bot instance and channel ID.

        After setup, any queued messages will be sent to Discord.

        Parameters
        ----------
        bot : discord.Bot or Bot
            The Discord bot instance.
        channel_id : int, optional
            The Discord channel ID to send logs to. If not provided, will use environment variable.
        """
        with self.lock:
            self.bot = bot
            channel = channel_id or os.getenv("DISCORD_LOG_CHANNEL_ID")
            self.channel_id = int(channel) if channel else None
            self._setup_complete = bool(self.channel_id)
            if self._setup_complete:
                self._flush_queue()

    def emit(self, record: logging.LogRecord):
        """Format on the producer thread so the startup queue never retains mutable arguments or tracebacks."""
        if not self._setup_complete and len(self._message_queue) >= self._max_queue_size:
            return
        try:
            embed = self._make_embed(record, self.format(record))
            if self._setup_complete:
                self._send_to_discord(embed)
            else:
                self._message_queue.append(embed)
        except Exception:
            self.handleError(record)

    @staticmethod
    def _make_embed(record: logging.LogRecord, message: str) -> discord.Embed:
        """Keep Discord metadata from the record alongside the shared, uncolored message."""
        # Discord limits descriptions to 4096 characters, including the code fences.
        limit = 4096 - len("```\n\n```")
        if len(message) > limit:
            message = message[:limit - 1] + "…"

        color_map = {
            logging.DEBUG: 0x0000FF,  # Blue
            logging.INFO: 0x00FF00,  # Green
            logging.WARNING: 0xFFFF00,  # Yellow
            logging.ERROR: 0xFFA500,  # Orange
            logging.CRITICAL: 0xFF0000,  # Red
        }

        embed = discord.Embed(
            title=record.levelname,
            description=f"```\n{message}\n```",
            color=color_map.get(record.levelno, 0x808080),
            timestamp=datetime.fromtimestamp(record.created, tz=UTC)  # Discord auto-formats as "X minutes ago"
        )

        embed.add_field(name="Logger", value=record.name, inline=True)
        module_info = f"{record.filename}:{record.lineno}"
        embed.add_field(name="Module", value=module_info, inline=True)
        embed.add_field(name="Function", value=record.funcName, inline=True)

        return embed

    def _send_to_discord(self, embed: discord.Embed):
        """Schedule a formatted embed on the bot loop without blocking the logging thread."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        send = self.bot.async_send_message(channel_id=self.channel_id, embed=embed)
        try:
            if loop is not None and loop is self.bot.loop:
                future = loop.create_task(send)
            else:
                future = asyncio.run_coroutine_threadsafe(send, self.bot.loop)
        except Exception:
            # A stopped bot loop cannot take ownership of the coroutine.
            send.close()
            raise
        self._pending_tasks.add(future)
        future.add_done_callback(self._pending_tasks.discard)

    def _flush_queue(self):
        """Send startup messages in order when the bot becomes ready."""
        for embed in self._message_queue:
            try:
                self._send_to_discord(embed)
            except Exception:
                # A failed notification must not block the rest of the queue.
                continue
        self._message_queue.clear()


def setup_logging(
        log_level: int = logging.INFO,
        log_file: str = "support-bot.log",
        max_bytes: int = MAX_BYTES,
        backup_count: int = BACKUP_COUNT,
) -> DiscordHandler:
    """
    Setup logging configuration with multiple handlers.

    Parameters
    ----------
    log_level : int, optional
        The logging level (default: logging.INFO).
    log_file : str, optional
        The log file name (default: "support-bot.log").
    max_bytes : int, optional
        Maximum size of each log file before rotation (default: 10 MiB).
    backup_count : int, optional
        Number of backup log files to keep (default: 5).

    Returns
    -------
    DiscordHandler
        The Discord handler instance that needs to be configured later.
    """
    # Compute data_dir locally to avoid circular imports
    # Get the application directory
    app_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    data_dir = os.path.join(app_dir, "data")

    # Create logs directory
    logs_dir = os.path.join(data_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)

    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    # Remove any existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    console = console_handler(app_dir, level=log_level)
    root_logger.addHandler(console)
    log_file_path = os.path.join(logs_dir, log_file)
    root_logger.addHandler(RollingFileHandler(
        log_file_path, app_dir, level=log_level, max_bytes=max_bytes, backup_count=backup_count,
    ))

    # The transport needs the original record fields for the embed as well as the formatted text.
    discord_handler = DiscordHandler(project_root=app_dir)
    root_logger.addHandler(discord_handler)

    # Set logging levels for noisy libraries
    logging.getLogger('discord').setLevel(logging.WARNING)
    logging.getLogger('discord.http').setLevel(logging.WARNING)
    logging.getLogger('discord.gateway').setLevel(logging.WARNING)
    logging.getLogger('discord.client').setLevel(logging.INFO)
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('werkzeug').setLevel(logging.INFO)
    logging.getLogger('prawcore').setLevel(logging.WARNING)
    logging.getLogger('praw').setLevel(logging.WARNING)

    root_logger.info("Logging system initialized")
    root_logger.info(f"Log file: {log_file_path}")
    root_logger.info(f"Console color support: {'enabled' if console.formatter.color else 'disabled'}")

    return discord_handler


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance with the specified name.

    Parameters
    ----------
    name : str
        The name of the logger.

    Returns
    -------
    logging.Logger
        The logger instance.
    """
    return logging.getLogger(name)
