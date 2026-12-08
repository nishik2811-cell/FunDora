"""Opt-in integration using local weights and a training image; NOT an accuracy test.

DR_TEST_REAL_MODEL=1 PYTHONPATH=backend backend/.venv/bin/python backend/tests/run_sandbox.py backend/tests/test_live_inference.py -q
All records, uploads and checkpoints use pytest's temporary directory.
"""
import os
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select
from app.models import ModelVersion, Prediction, Screening, User
from test_auth_api import client, signin
from test_screening_api import headers

pytestmark = pytest.mark.skipif(os.environ.get('DR_TEST_REAL_MODEL') != '1', reason='opt-in local-model integration')


@pytest.mark.parametrize('client', [True], indirect=True, ids=['background-worker'])
def test_real_model_http_review_report_and_provenance(client, monkeypatch):
    import torch
    from app import inference

    # Bound CPU use for this test process; do not replace any model computation.
    original_threads = torch.get_num_threads()
    set_threads = torch.set_num_threads
    monkeypatch.setattr(torch, 'set_num_threads', lambda requested: set_threads(1))
    set_threads(1)
    try:
        info = inference.model_info()
        assert info['ready'], 'Opt-in integration requires a real local artifact'
        sample = Path(__file__).resolve().parents[2] / 'ml/data/images/0000_1915.png'
        assert sample.is_file(), 'Opt-in integration requires the decoded training fixture'
        assert signin(client).status_code == 200
        response = client.post('/api/screenings', headers=headers(client),
                               data={'consent_recorded': 'true', 'patient_ref': 'ISOLATED-REAL-MODEL-TEST'},
                               files={'left': ('fundus.png', sample.read_bytes(), 'image/png')})
        assert response.status_code == 202, response.text
        sid = response.json()['id']
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            run = client.get(f'/api/screenings/{sid}/agent-run')
            assert run.status_code == 200
            if run.json()['awaiting_review']:
                break
            time.sleep(.1)
        else:
            pytest.fail('Worker did not reach clinician review before timeout')
        record = client.get(f'/api/screenings/{sid}').json()
        eye = record['eyes'][0]
        analysis = eye['analysis']
        assert record['status'] == 'completed'
        assert analysis['model_version'] == info['version']
        assert analysis['pipeline_version'] == info['pipeline_version']
        assert analysis['quality']['gradable'], 'This integration fixture must exercise classification and Grad-CAM'
        assert analysis['referable_threshold'] == info['thresholds']['referable']
        assert analysis['dme_threshold'] == info['thresholds']['dme']
        assert analysis['grade'] in info['supported_grades']
        assert abs(sum(analysis['grade_probs'].values()) - 1) < 1e-4
        assert eye['cam_url']
        original = client.get(eye['original_url'])
        heatmap = client.get(eye['cam_url'])
        assert original.status_code == heatmap.status_code == 200
        with Image.open(BytesIO(original.content)) as img, Image.open(BytesIO(heatmap.content)) as cam:
            assert img.size == cam.size
            assert cam.mode == 'RGBA'
        assert client.get(f'/api/screenings/{sid}/agent-run').json()['awaiting_review']
        with client.app.state.sessions.begin() as db:
            db.scalar(select(User)).role = 'reviewer'
            saved_model = db.get(ModelVersion, info['version']).metadata_json
            assert saved_model['members'] == info['members']
            assert len(saved_model['members']) == info['ensemble_size'] > 0
            assert all(len(member['sha256']) == 64 for member in saved_model['members'])
        response = client.post(f'/api/screenings/{sid}/reviews', headers=headers(client), json={
            'expected_revision': 0, 'eye_results': [{'image_id': eye['image_id'], 'grade': analysis['grade'],
                                                    'comment': 'Automated integration fixture, not clinical approval'}],
            'referral_status': 'referred', 'comment': 'Test-only reviewer action',
        })
        assert response.status_code == 200, response.text
        approval = {'review_id': response.json()['id'], 'expected_revision': 1}
        response = client.post(f'/api/screenings/{sid}/workflow/resume', headers=headers(client), json=approval)
        assert response.status_code == 200 and not response.json()['awaiting_review']
        replay = client.post(f'/api/screenings/{sid}/workflow/resume', headers=headers(client), json=approval)
        assert replay.status_code == 200 and replay.json()['steps'] == response.json()['steps']
        assert len(client.get(f'/api/screenings/{sid}').json()['reviews']) == 1
        report = client.get(f'/api/screenings/{sid}/report.pdf')
        assert report.status_code == 200 and report.content.startswith(b'%PDF-')
        assert client.get('/api/patients').json()['items'][0]['screenings'] == 1
        assert client.get('/api/analytics').json()['images'] == 1
        with client.app.state.sessions() as db:
            assert db.get(Prediction, eye['image_id']).analysis == analysis
            assert db.get(Screening, sid).workflow_status == 'completed'
    finally:
        inference._load.cache_clear()
        set_threads(original_threads)
