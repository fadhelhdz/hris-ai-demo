import socket

import pytest

from hris import create_app
from hris.assistants import DemoAssistant
from hris.database import create_database


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("Tests must stay offline.")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "hris.sqlite"
    create_database(path)
    return path


@pytest.fixture
def client(db_path):
    return create_app(db_path, DemoAssistant()).test_client()
