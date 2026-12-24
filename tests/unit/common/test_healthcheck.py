from http import HTTPStatus

import pytest

from src.common import healthcheck


@pytest.fixture
def probe_dependencies(mocker):
    ssl = mocker.patch.object(healthcheck, "ssl", autospec=True)
    connect = mocker.patch.object(healthcheck, "HTTPSConnection", autospec=True)
    return ssl.create_default_context, connect


@pytest.mark.parametrize(
    ("status", "exit_code", "output"),
    [
        (HTTPStatus.OK, 0, ""),
        (HTTPStatus.SERVICE_UNAVAILABLE, 1, "Status endpoint returned HTTP 503\n"),
    ],
)
def test_healthcheck_reports_http_status(probe_dependencies, capsys, status, exit_code, output):
    create_context, connect = probe_dependencies
    connection = connect.return_value
    connection.getresponse.return_value.status = status

    assert healthcheck.main() == exit_code

    create_context.assert_called_once_with(cafile="/data/cert.pem")
    connect.assert_called_once_with("localhost", 8080, timeout=3, context=create_context.return_value)
    connection.request.assert_called_once_with("GET", "/status")
    connection.close.assert_called_once_with()
    assert capsys.readouterr().out == output


def test_healthcheck_closes_connection_when_listener_is_down(probe_dependencies):
    _, connect = probe_dependencies
    connection = connect.return_value
    connection.request.side_effect = ConnectionRefusedError("listener is down")

    with pytest.raises(ConnectionRefusedError, match="listener is down"):
        healthcheck.main()

    connection.getresponse.assert_not_called()
    connection.close.assert_called_once_with()
