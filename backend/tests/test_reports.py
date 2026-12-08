from app import reports


def test_failed_ai_preserves_clinician_eye_review_in_pdf(tmp_path, monkeypatch):
    document = reports.SimpleDocTemplate
    monkeypatch.setattr(reports, 'SimpleDocTemplate', lambda *args, **kwargs: document(*args, **kwargs, pageCompression=0))
    record = {
        'id': 'test-screening', 'created_at': '2026-11-18T00:00:00Z', 'status': 'failed',
        'review_status': 'reviewed', 'revision': 1,
        'eyes': [{'image_id': 'test-image', 'eye': 'left', 'analysis': None}],
        'reviews': [{'reviewer_id': 'test-reviewer', 'created_at': '2026-11-18T01:00:00Z',
                     'referral_status': 'referred', 'comment': 'Human review completed',
                     'eye_results': [{'image_id': 'test-image', 'grade': 'moderate',
                                      'comment': 'Recorded despite unavailable AI'}]}],
    }
    pdf = reports.screening_pdf(record, tmp_path)
    assert pdf.startswith(b'%PDF-')
    assert b'Clinician recorded grade: moderate' in pdf
    assert b'Clinician comment: Recorded despite unavailable AI' in pdf
    assert b'AI analysis unavailable' in pdf
    assert b'No disease classification is recorded' not in pdf
