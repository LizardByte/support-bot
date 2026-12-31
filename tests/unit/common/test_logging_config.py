"""
Unit tests for the logging configuration module.
"""

# standard imports
import asyncio
from io import StringIO
import logging
import os
from unittest.mock import AsyncMock, Mock, patch

# lib imports
import pytest

# local imports
from src.common import logging_config


class TestDiscordHandler:
    """Test the DiscordHandler class."""

    def test_discord_handler_initialization(self):
        """Test that Discord handler initializes correctly."""
        handler = logging_config.DiscordHandler(level=logging.WARNING)

        assert handler.bot is None
        assert handler.channel_id is None
        assert handler._setup_complete is False

    def test_discord_handler_setup_with_channel_id(self):
        """Test Discord handler setup with explicit channel ID."""
        handler = logging_config.DiscordHandler()
        mock_bot = Mock()

        handler.setup(mock_bot, channel_id=123456789)

        assert handler.bot == mock_bot
        assert handler.channel_id == 123456789
        assert handler._setup_complete is True

    def test_discord_handler_setup_with_env_variable(self):
        """Test Discord handler setup with environment variable."""
        handler = logging_config.DiscordHandler()
        mock_bot = Mock()

        with patch.dict(os.environ, {'DISCORD_LOG_CHANNEL_ID': '987654321'}):
            handler.setup(mock_bot)

        assert handler.bot == mock_bot
        assert handler.channel_id == 987654321
        assert handler._setup_complete is True

    def test_discord_handler_emit_not_setup(self):
        """Defer delivery while the bot is starting."""
        handler = logging_config.DiscordHandler()
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname="test.py",
            lineno=1,
            msg="Test message",
            args=(),
            exc_info=None
        )

        handler.emit(record)
        assert len(handler._message_queue) == 1

    @pytest.mark.asyncio
    async def test_discord_handler_emit_sends_message(self):
        """Deliver queued and live embeds on the bot loop, retaining the original call site."""
        handler = logging_config.DiscordHandler()
        bot = Mock(loop=asyncio.get_running_loop(), async_send_message=AsyncMock())
        record = logging.LogRecord("test", logging.WARNING, "test.py", 42, "Before %s", ("setup",), None, "start")
        handler.handle(record)
        record.args = ("mutation",)
        handler.setup(bot, channel_id=123456789)
        handler.handle(logging.LogRecord("test", logging.ERROR, "test.py", 43, "After setup", (), None, "run"))

        await asyncio.gather(*handler._pending_tasks)
        calls = bot.async_send_message.await_args_list
        assert len(calls) == 2
        assert all(call.kwargs["channel_id"] == 123456789 for call in calls)
        before, after = [call.kwargs["embed"] for call in calls]
        assert before.title == "WARNING"
        assert "[WARN] [test] [thread=" in before.description
        assert "[test.py:42] Before setup" in before.description
        assert [field.value for field in before.fields] == ["test", "test.py:42", "start"]
        assert after.title == "ERROR"
        assert "[test.py:43] After setup" in after.description
        assert not handler._message_queue
        assert not handler._pending_tasks

    @pytest.mark.asyncio
    async def test_discord_worker_thread(self):
        """Schedule messages produced outside the Discord event loop on that loop."""
        handler = logging_config.DiscordHandler()
        loop = asyncio.get_running_loop()
        delivered = loop.create_future()

        async def send(*, channel_id, embed):
            delivered.set_result((asyncio.get_running_loop(), channel_id, embed))

        handler.setup(Mock(loop=loop, async_send_message=send), channel_id=42)
        record = logging.LogRecord("worker", logging.ERROR, "worker.py", 1, "Background", (), None)
        await asyncio.to_thread(handler.handle, record)
        sending_loop, channel, embed = await asyncio.wait_for(delivered, timeout=5)
        assert sending_loop is loop
        assert channel == 42
        assert "[ERROR] [worker]" in embed.description

    def test_discord_handler_emit_handles_exceptions(self):
        """A stopped loop must not leak an unawaited coroutine or propagate an exception."""
        handler = logging_config.DiscordHandler()
        loop = asyncio.new_event_loop()
        loop.close()
        handler.setup(Mock(loop=loop, async_send_message=AsyncMock()), channel_id=123456789)
        record = logging.LogRecord("test", logging.ERROR, "test.py", 1, "Test message", (), None)
        with patch.object(handler, "handleError") as report:
            handler.handle(record)
        report.assert_called_once_with(record)
        assert not handler._pending_tasks

    def test_discord_description_limit(self):
        """Keep the formatted message and both code fences inside the embed limit."""
        handler = logging_config.DiscordHandler()
        handler.handle(logging.LogRecord("test", logging.ERROR, "test.py", 1, "x" * 5000, (), None))
        description = handler._message_queue[0].description
        assert description.startswith("```\n")
        assert description.endswith("…\n```")
        assert len(description) <= 4096

    def test_discord_handler_queues_messages_before_setup(self):
        """Test that messages are queued before bot is ready."""
        handler = logging_config.DiscordHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))

        # Create some log records before setup
        record1 = logging.LogRecord(
            name="test",
            level=logging.WARNING,
            pathname="test.py",
            lineno=1,
            msg="Message 1",
            args=(),
            exc_info=None
        )
        record2 = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname="test.py",
            lineno=2,
            msg="Message 2",
            args=(),
            exc_info=None
        )

        # Emit before setup - should be queued
        handler.emit(record1)
        handler.emit(record2)

        # Verify messages were queued
        assert len(handler._message_queue) == 2
        assert 'Message 1' in handler._message_queue[0].description
        assert 'Message 2' in handler._message_queue[1].description

    def test_discord_queue_continues_after_failed_send(self):
        """A failure to schedule one startup warning should not drop the next one."""
        handler = logging_config.DiscordHandler()
        for message in ("first", "second"):
            handler.handle(logging.LogRecord("test", logging.WARNING, "test.py", 1, message, (), None))
        with patch.object(handler, "_send_to_discord", side_effect=[RuntimeError, None]) as send:
            handler.setup(Mock(), channel_id=42)
        assert send.call_count == 2
        assert "second" in send.call_args.args[0].description
        assert not handler._message_queue

    def test_discord_handler_queue_size_limit(self):
        """Test that queue size is limited to prevent memory issues."""
        handler = logging_config.DiscordHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))

        # Try to queue more than max_queue_size messages
        for i in range(handler._max_queue_size + 10):
            record = logging.LogRecord(
                name="test",
                level=logging.WARNING,
                pathname="test.py",
                lineno=i,
                msg=f"Message {i}",
                args=(),
                exc_info=None
            )
            handler.emit(record)

        # Should not exceed max_queue_size
        assert len(handler._message_queue) == handler._max_queue_size == 50
        assert "Message 0" in handler._message_queue[0].description
        assert "Message 49" in handler._message_queue[-1].description


class TestSetupLogging:
    """Test the setup_logging function."""

    @pytest.fixture(autouse=True)
    def cleanup_handlers(self):
        """Fixture to clean up logging handlers after each test."""
        yield
        # Clean up all handlers after test
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            try:
                h.close()
            except Exception:
                pass
            try:
                root_logger.removeHandler(h)
            except Exception:
                pass

    def test_setup_logging_returns_discord_handler(self, tmp_path):
        """Test that setup_logging returns a DiscordHandler."""
        # Create proper directory structure
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True)

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            handler = logging_config.setup_logging(log_file="test-bot.log")

        assert isinstance(handler, logging_config.DiscordHandler)

    def test_setup_logging_configures_root_logger(self, tmp_path):
        """Test that setup_logging configures the root logger."""
        # Create proper directory structure
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True)

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            logging_config.setup_logging(log_level=logging.DEBUG, log_file="test-bot2.log")

        # Check root logger level
        root_logger = logging.getLogger()
        assert root_logger.level == logging.DEBUG

        # Check handlers were added
        assert len(root_logger.handlers) >= 3  # Console, File, Discord

    def test_setup_logging_sets_third_party_log_levels(self, tmp_path):
        """Test that setup_logging sets appropriate levels for third-party loggers."""
        # Create proper directory structure
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True)

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            logging_config.setup_logging(log_file="test-bot3.log")

        # Check third-party library log levels
        assert logging.getLogger('discord').level == logging.WARNING
        assert logging.getLogger('urllib3').level == logging.WARNING
        assert logging.getLogger('werkzeug').level == logging.INFO
        assert logging.getLogger('discord.client').level == logging.INFO
        for name in ('discord.http', 'discord.gateway', 'prawcore', 'praw'):
            assert logging.getLogger(name).level == logging.WARNING

    @pytest.mark.parametrize("tty", [False, True])
    def test_shared_output(self, tmp_path, tty):
        """Share the same record with stdout, the file and Discord. Only the terminal gets color."""
        stream = StringIO()
        with patch.object(stream, "isatty", return_value=tty), patch("sys.stdout", stream), \
                patch.object(logging_config, "__file__", str(tmp_path / "src/common/logging_config.py")):
            handler = logging_config.setup_logging()
            log = logging.getLogger("bot.worker")
            log.info("ordinary message")
            log.warning("Café Ω\r\nsecond line")
        content = (tmp_path / "data/logs/support-bot.log").read_bytes()
        assert b"\r" not in content
        assert b"\x1b" not in content
        lines = content.decode("utf-8").splitlines()
        assert lines[-2].endswith(" Café Ω")
        assert lines[-1].endswith(" second line")
        assert all("Z [WARN] [bot.worker] [thread=" in line for line in lines[-2:])
        assert ("\x1b[" in stream.getvalue()) == tty
        if not tty:
            assert stream.getvalue() == content.decode("utf-8")
        assert len(handler._message_queue) == 1
        assert handler._message_queue[0].description == "```\n" + "\n".join(lines[-2:]) + "\n```"
        file_handler = next(h for h in logging.getLogger().handlers if isinstance(h, logging.FileHandler))
        assert file_handler.maxBytes == 10 * 1024 * 1024
        assert file_handler.backupCount == 5

    def test_setup_logging_creates_rotating_file_handler(self, tmp_path):
        """Test that setup_logging creates a rotating file handler."""
        # Create logs directory
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            logging_config.setup_logging(log_file="test-rotation.log", max_bytes=1024, backup_count=3)

        # Check that log file was created
        log_file = logs_dir / "test-rotation.log"
        assert log_file.exists()


class TestGetLogger:
    """Test the get_logger function."""

    def test_get_logger_returns_logger_instance(self):
        """Test that get_logger returns a Logger instance."""
        logger = logging_config.get_logger("test_logger")

        assert isinstance(logger, logging.Logger)
        assert logger.name == "test_logger"

    def test_get_logger_returns_same_instance(self):
        """Test that get_logger returns the same instance for same name."""
        logger1 = logging_config.get_logger("test_logger")
        logger2 = logging_config.get_logger("test_logger")

        assert logger1 is logger2


class TestLogFormatting:
    """Test log message formatting."""

    @pytest.fixture(autouse=True)
    def cleanup_handlers(self):
        """Fixture to clean up logging handlers after each test."""
        yield
        # Clean up all handlers after test
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            try:
                h.close()
            except Exception:
                pass
            try:
                root_logger.removeHandler(h)
            except Exception:
                pass

    def test_log_format_includes_file_and_line_number(self, tmp_path):
        """Test that log messages include file and line number."""
        # Create logs directory
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            # Setup logging
            logging_config.setup_logging(log_file="format-test.log")

        # Log a message
        logger = logging.getLogger("test_format")
        logger.info("Test message")

        # Flush handlers
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            if hasattr(h, 'flush'):
                h.flush()

        # Read log file
        log_file = logs_dir / "format-test.log"
        log_content = log_file.read_text()

        # Check format includes file and line number
        assert "[" in log_content
        assert "]" in log_content
        assert "test_format" in log_content
        assert "Test message" in log_content


class TestRotatingFileHandler:
    """Test the rotating file handler functionality."""

    @pytest.fixture(autouse=True)
    def cleanup_handlers(self):
        """Fixture to clean up logging handlers after each test."""
        yield
        # Clean up all handlers after test
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            try:
                h.close()
            except Exception:
                pass
            try:
                root_logger.removeHandler(h)
            except Exception:
                pass

    def test_file_rotation_when_size_exceeded(self, tmp_path):
        """Test that log files rotate when they exceed max size."""
        # Create logs directory
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True)

        # Set very small max size to trigger rotation
        max_bytes = 500  # 500 bytes

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            logging_config.setup_logging(log_file="rotation-test.log", max_bytes=max_bytes, backup_count=2)

        logger = logging.getLogger("rotation_test")

        # Write enough messages to exceed max_bytes
        for i in range(50):
            logger.info(f"This is test message number {i} with some additional text to make it longer")

        # Force flush
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            if hasattr(h, 'flush'):
                h.flush()

        # Check that log file exists
        log_file = logs_dir / "rotation-test.log"
        assert log_file.exists()

    def test_backup_count_limit(self, tmp_path):
        """Test that only the specified number of backups are kept."""
        # Create logs directory
        logs_dir = tmp_path / "data" / "logs"
        logs_dir.mkdir(parents=True)

        # Set very small max size and only 2 backups
        max_bytes = 100
        backup_count = 2

        with patch('src.common.logging_config.os.path.dirname', return_value=str(tmp_path)):
            logging_config.setup_logging(
                log_file="backup-limit-test.log",
                max_bytes=max_bytes,
                backup_count=backup_count
            )

        logger = logging.getLogger("backup_test")

        # Write many messages to trigger multiple rotations
        for i in range(100):
            logger.error(f"Long error message number {i} to fill up the log file quickly")

        # Force flush
        root_logger = logging.getLogger()
        for h in root_logger.handlers:
            if hasattr(h, 'flush'):
                h.flush()

        # Count backup files
        backup_files = sorted(path.name for path in logs_dir.glob("backup-limit-test.*.log"))
        assert backup_files == ["backup-limit-test.1.log", "backup-limit-test.2.log"]
        for number, index in [(99, ""), (98, ".1"), (97, ".2")]:
            data = (logs_dir / f"backup-limit-test{index}.log").read_text(encoding="utf-8")
            assert f"message number {number} " in data
