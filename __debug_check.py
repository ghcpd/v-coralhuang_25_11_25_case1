from models import create_app, db, Post, SearchableMixin
from sqlalchemy.pool import StaticPool
from search import INDEX

def main():
    app = create_app('sqlite:///:memory:', {'poolclass': StaticPool, 'connect_args': {'check_same_thread': False}})
    with app.app_context():
        s = db.session
        proxied = s()
        print('proxied type', type(proxied))
        p = Post(body='hi')
        s.add(p)
        SearchableMixin._collect_changes(s)
        print('info after manual collect', dict(s.info))
        s.commit()
        print('info after commit', dict(s.info))
        print('index', INDEX.log())

if __name__ == '__main__':
    main()
