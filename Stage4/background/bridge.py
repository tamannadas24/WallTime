"""Only the tray worker writes settings or changes the desktop."""
import json
import os
from pathlib import Path
import time
import uuid


def publish(path, data):
    tmp = path.with_suffix('.' + uuid.uuid4().hex)
    try:
        tmp.write_text(json.dumps(data), encoding='utf8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def edit(cfg, request):
    if request['action'] == 'times':
        for key in ('college', 'home'):
            cfg.get_mode(key).start_time = request[key]
        cfg.manual_override = None
    elif request['action'] == 'picture':
        from system.wallpaper import validate_image
        image = validate_image(request['path'])
        if not image.success:
            raise ValueError(image.error)
        cfg.get_mode(request['mode']).wallpaper_path = image.applied_path
    else:
        raise ValueError('Unknown setting')
    cfg.validate()


def dispatch(worker, request):
    action = request['action']
    if action in ('times', 'picture'):
        cfg = worker.store.load()
        edit(cfg, request)
        worker.store.save(cfg)
        worker.last = worker.failed = None
        return worker.step()
    if action in ('home', 'college', 'pause', 'resume', 'disable', 'startup'):
        return worker.step(action)
    raise ValueError('Unknown action')


def poll(worker):
    folder = worker.store.path.parent
    path = folder / 'dashboard-request.json'
    if not path.exists():
        return worker.step()
    request = json.loads(path.read_text(encoding='utf8'))
    path.unlink()
    reply = {'id': request['id']}
    try:
        if abs(time.time() - request['time']) > 20:
            raise ValueError('Request expired. Try again.')
        status = dispatch(worker, request)
    except Exception as exc:
        reply['error'] = str(exc)
        raise
    finally:
        publish(folder / 'dashboard-reply.json', reply)
    return status
