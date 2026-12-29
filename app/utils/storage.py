import os
import secrets
from pathlib import PurePosixPath
from urllib.parse import quote

import requests
from flask import current_app
from werkzeug.utils import secure_filename


def new_object_key(folder, user_id, filename):
    safe_name = secure_filename(filename) or 'upload'
    return f'{folder}/{user_id}/{secrets.token_hex(16)}_{safe_name}'


def store_object(key, data, content_type):
    key = _normalize_key(key)
    if current_app.config['STORAGE_BACKEND'] == 'supabase':
        url = _storage_url(key)
        response = requests.post(
            url,
            headers=_storage_headers(content_type, upsert=True),
            data=data,
            timeout=30,
        )
        response.raise_for_status()
        return key

    path = _local_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as upload:
        upload.write(data)
    return key


def read_object(key):
    if _is_legacy_local_path(key):
        with open(_legacy_local_path(key), 'rb') as upload:
            return upload.read()

    key = _normalize_key(key)
    if current_app.config['STORAGE_BACKEND'] == 'supabase':
        response = requests.get(
            _storage_url(key, '/object/'),
            headers=_storage_headers(),
            timeout=30,
        )
        response.raise_for_status()
        return response.content

    with open(_local_path(key), 'rb') as upload:
        return upload.read()


def delete_object(key):
    if not key:
        return
    if _is_legacy_local_path(key):
        try:
            os.remove(_legacy_local_path(key))
        except FileNotFoundError:
            return
        return

    key = _normalize_key(key)
    if current_app.config['STORAGE_BACKEND'] == 'supabase':
        bucket = quote(current_app.config['SUPABASE_STORAGE_BUCKET'], safe='')
        response = requests.delete(
            f"{current_app.config['SUPABASE_URL']}/storage/v1/object/{bucket}",
            headers=_storage_headers(),
            json={'prefixes': [key]},
            timeout=30,
        )
        response.raise_for_status()
        return

    try:
        os.remove(_local_path(key))
    except FileNotFoundError:
        return


def _normalize_key(key):
    normalized = str(key).replace('\\', '/')
    path = PurePosixPath(normalized)
    if path.is_absolute() or not normalized or any(part in ('', '.', '..') for part in path.parts):
        raise ValueError('Invalid storage object key.')
    return path.as_posix()


def _local_path(key):
    base = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
    path = os.path.abspath(os.path.join(base, *_normalize_key(key).split('/')))
    if os.path.commonpath((base, path)) != base:
        raise ValueError('Storage object key is outside the upload directory.')
    return path


def _is_legacy_local_path(key):
    return isinstance(key, str) and os.path.isabs(key)


def _legacy_local_path(key):
    path = os.path.abspath(key)
    allowed_roots = (
        os.path.abspath(current_app.config['UPLOAD_FOLDER']),
        os.path.abspath(os.path.join(current_app.root_path, 'static', 'uploads')),
    )
    if not any(os.path.commonpath((root, path)) == root for root in allowed_roots):
        raise ValueError('Legacy upload path is outside the allowed upload directories.')
    return path


def _storage_url(key, prefix='/object/'):
    bucket = quote(current_app.config['SUPABASE_STORAGE_BUCKET'], safe='')
    object_name = quote(_normalize_key(key), safe='/')
    return f"{current_app.config['SUPABASE_URL']}/storage/v1{prefix}{bucket}/{object_name}"


def _storage_headers(content_type=None, upsert=False):
    service_key = current_app.config['SUPABASE_SERVICE_ROLE_KEY']
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
    }
    if content_type:
        headers['Content-Type'] = content_type
    if upsert:
        headers['x-upsert'] = 'true'
    return headers
