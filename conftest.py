import os
import shutil
import tempfile
import pytest

from flask import Flask

import models


@pytest.fixture(scope='session')
def tmp_db_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp('dbs')
    yield d
    # cleanup not strictly necessary for CI-like runs


@pytest.fixture(scope='function')
def app(tmp_db_dir):
    app = Flask(__name__)
    db_path = tmp_db_dir / 'test.db'
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    models.db.init_app(app)

    # Ensure fresh DB between tests
    with app.app_context():
        models.db.drop_all()
        models.db.create_all()
        models.INDEX.clear()

    yield app

    # cleanup
    with app.app_context():
        models.db.session.remove()
        models.db.drop_all()


@pytest.fixture(scope='function')
def session(app):
    # Provide access to the flask app context and the db.session
    with app.app_context():
        yield models.db.session
        models.db.session.remove()
