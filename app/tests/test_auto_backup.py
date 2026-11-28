"""Automatic online backups: database + knowledge files, retention, restore with re-indexing, admin API."""
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
import zipfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.backup import restore, verify
from app.core.auth import COOKIE_NAME, token_hash
from app.db.migrations import migrate
from app.db.session import get_db
from app.main import app
from app.models.support import AuthSession, KnowledgeDocument, User
from app.services import auto_backup


class AutoBackupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        database = self.root / 'data.db'
        self.engine = create_engine(f'sqlite:///{database}', connect_args={'check_same_thread': False})
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)
        with Session(self.engine) as db:
            db.add_all([User(id=uid, username=uid, display_name=uid, role=role, password_hash='unused')
                        for uid, role in (('admin', 'admin'), ('agent', 'agent'))])
            db.flush()
            db.add_all([AuthSession(token_hash=token_hash(uid), user_id=uid, expires_at=int(time.time()) + 300) for uid in ('admin', 'agent')])
            db.add(KnowledgeDocument(id='d1', filename='bao-hanh.md', status='indexed', index_version='v1'))
            db.commit()
        (self.root / 'kb').mkdir()
        (self.root / 'kb' / 'd1.md').write_text('Bảo hành 12 tháng.', encoding='utf-8')
        env = patch.dict(os.environ, {'DATABASE_URL': f'sqlite:///{database}', 'KNOWLEDGE_PATH': str(self.root / 'kb'),
                                      'BACKUP_DIR': str(self.root / 'backups'), 'BACKUP_INTERVAL_HOURS': '24', 'BACKUP_KEEP': '2'})
        env.start(); self.addCleanup(env.stop)
        auto_backup.state.update(last_error=None, last_run=None)

        def db_session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = db_session
        self.addCleanup(app.dependency_overrides.clear)

    def backups(self):
        return self.root / 'backups'

    def test_backup_copies_database_and_knowledge_and_restores_with_reindex(self):
        self.assertTrue(auto_backup.due(self.backups(), 24))
        item = auto_backup.create()
        folder = self.backups() / item['name']
        self.assertEqual(item['documents'], 1)
        manifest = verify(folder)
        self.assertEqual((manifest['format'], manifest['vectors']), (2, 'rebuild'))
        self.assertEqual(set(manifest['files']), {'database.sqlite', 'knowledge/d1.md'})
        self.assertFalse(auto_backup.due(self.backups(), 24))
        self.assertTrue(auto_backup.due(self.backups(), 24, datetime.now(timezone.utc) + timedelta(hours=25)))
        restored = self.root / 'restored'
        restore(folder, restored)
        self.assertTrue((restored / 'vectors').is_dir())
        self.assertIn('re-index', (restored / 'RESTORED.txt').read_text(encoding='utf-8'))
        with closing(sqlite3.connect(restored / 'database.sqlite')) as db:
            self.assertEqual(db.execute('SELECT status, index_version FROM knowledge_documents').fetchall(), [('failed', None)])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0], 0)
        # A tampered knowledge file is caught by the manifest.
        (folder / 'knowledge' / 'd1.md').write_text('Bảo hành 1 tháng.', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify(folder)

    def test_retention_keeps_the_newest_and_drops_stale_partials(self):
        names = []
        for day in (1, 2, 3):
            item = auto_backup.create()
            older = f'auto-2026110{day}-000000'
            (self.backups() / item['name']).rename(self.backups() / older)
            names.append(older)
        stale = self.backups() / '.partial-auto-20261101-000000'
        stale.mkdir()
        os.utime(stale, (time.time() - 2 * 86400,) * 2)
        auto_backup.prune(self.backups(), 2)
        self.assertEqual([item['name'] for item in auto_backup.listing()], names[:0:-1])
        self.assertFalse(stale.exists())

    def test_admin_api_lists_creates_and_downloads(self):
        admin, agent = [TestClient(app, headers={'X-CSRF-Protection': '1'}) for _ in range(2)]
        for client, uid in ((admin, 'admin'), (agent, 'agent')):
            client.cookies.set(COOKIE_NAME, uid, path='/api')
            self.addCleanup(client.close)
        self.assertEqual(agent.get('/api/v1/backups').status_code, 403)
        self.assertEqual(admin.post('/api/v1/backups', headers={'X-CSRF-Protection': ''}).status_code, 403)
        created = admin.post('/api/v1/backups')
        self.assertEqual(created.status_code, 201, created.text)
        listing = admin.get('/api/v1/backups').json()
        self.assertEqual((listing['enabled'], listing['interval_hours'], listing['keep']), (True, 24, 2))
        self.assertEqual([item['name'] for item in listing['items']], [created.json()['name']])
        download = admin.get(f"/api/v1/backups/{created.json()['name']}/download")
        self.assertEqual(download.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
        self.assertIn(f"{created.json()['name']}/database.sqlite", names)
        self.assertIn(f"{created.json()['name']}/manifest.json", names)
        for bad in ('..', 'auto-1', 'auto-20261101-000000'):
            self.assertEqual(admin.get(f'/api/v1/backups/{bad}/download').status_code, 404, bad)
        self.assertEqual(agent.get(f"/api/v1/backups/{created.json()['name']}/download").status_code, 403)

    def test_disabled_without_interval_or_sqlite(self):
        with patch.dict(os.environ, {'BACKUP_INTERVAL_HOURS': '0'}):
            self.assertIsNone(auto_backup.start())
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://x/y'}):
            self.assertIsNone(auto_backup.start())
            with self.assertRaises(ValueError):
                auto_backup.create()


if __name__ == '__main__':
    unittest.main()
