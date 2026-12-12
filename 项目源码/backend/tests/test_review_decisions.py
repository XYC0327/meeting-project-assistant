from test_t1 import client, applied
from test_tracking import project, choices


def ready(c, monkeypatch):
    _, meeting = applied(c, monkeypatch)
    p = project(c)
    response = c.post(f'/api/v1/projects/{p["id"]}/action-items', json={
        'meeting_id': meeting['id'], 'expected_revision': p['revision']})
    assert response.status_code == 200
    return response.json()['data']


def submit(c, p, decisions):
    return c.post(f'/api/v1/projects/{p["id"]}/batches/{p["batches"][0]["id"]}/confirm',
                  json={'expected_revision': p['revision'], 'choices': decisions})


def test_all_deferred_do_not_write_or_close_batch(client, monkeypatch):
    p = ready(client, monkeypatch)
    decisions = choices(p['batches'][0], False)
    for choice in decisions: choice['defer'] = True
    saved = submit(client, p, decisions).json()['data']
    assert saved == p
    assert saved['batches'][0]['status'] == 'ready'


def test_partial_confirmation_keeps_later_and_is_repeat_safe(client, monkeypatch):
    p = ready(client, monkeypatch)
    decisions = choices(p['batches'][0], False)
    decisions[0].update(accept=True, content='人工补充的任务内容')
    decisions[1]['defer'] = True
    first = submit(client, p, decisions)
    assert first.status_code == 200, first.text
    first = first.json()['data']
    assert len(first['tasks']) == len(first['changes']) == 1
    assert first['batches'][0]['status'] == 'ready'
    assert len(first['batches'][0]['choices']) == 1
    assert '需复核' not in first['changes'][0]['reason']
    assert '等待人工确认' not in first['changes'][0]['reason']
    assert submit(client, first, decisions).json()['data'] == first
    assert client.get('/api/v1/projects').json()['data'][0]['pending_count'] == 1
    decisions[1]['defer'] = False
    final = submit(client, first, decisions).json()['data']
    assert final['batches'][0]['status'] == 'applied'
    assert len(final['tasks']) == len(final['changes']) == 1
    assert len(final['batches'][0]['choices']) == 2
    assert submit(client, final, decisions).json()['data'] == final


def test_resolved_choice_cannot_be_changed_during_later_processing(client, monkeypatch):
    p = ready(client, monkeypatch)
    decisions = choices(p['batches'][0], False)
    decisions[0]['accept'] = True
    decisions[1]['defer'] = True
    first = submit(client, p, decisions).json()['data']
    decisions[0]['content'] = '不应覆盖已确认内容'
    decisions[1]['defer'] = False
    assert submit(client, first, decisions).status_code == 409
    assert client.get('/api/v1/projects/' + p['id']).json()['data'] == first


def test_accept_and_defer_are_mutually_exclusive(client, monkeypatch):
    p = ready(client, monkeypatch)
    decisions = choices(p['batches'][0])
    decisions[0]['defer'] = True
    assert submit(client, p, decisions).status_code == 422
    assert client.get('/api/v1/projects/' + p['id']).json()['data'] == p
