"""Admin backup page in Cài đặt: list automatic backups, back up now, download a copy (ZIP)."""
import os
import tempfile
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.services import auto_backup

router = APIRouter(prefix='/api/v1/backups', tags=['backups'])


@router.get('')
def list_backups():
    config = auto_backup.settings()
    return {'enabled': config['interval_hours'] > 0, 'interval_hours': config['interval_hours'], 'keep': config['keep'],
            'last_error': auto_backup.state['last_error'], 'items': auto_backup.listing()}


@router.post('', status_code=201)
def back_up_now():
    try:
        return auto_backup.create()
    except auto_backup.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(400, f'Không sao lưu được: {exc}'[:300]) from exc


@router.get('/{name}/download')
def download(name: str):
    """A ZIP of one backup to keep off the server volume. It holds password hashes and conversations."""
    folder = auto_backup.settings()['directory'] / name
    if not auto_backup.NAME.fullmatch(name) or not (folder / 'manifest.json').is_file():
        raise HTTPException(404, 'Không tìm thấy bản sao lưu.')
    handle, path = tempfile.mkstemp(suffix='.zip')
    os.close(handle)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(folder.rglob('*')):
            if file.is_file():
                archive.write(file, f'{name}/{file.relative_to(folder).as_posix()}')
    return FileResponse(path, media_type='application/zip', filename=f'{name}.zip',
                        headers={'Cache-Control': 'no-store'}, background=BackgroundTask(os.unlink, path))
