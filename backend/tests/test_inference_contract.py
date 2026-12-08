"""Independent adapter regression tests; synthetic logits test arithmetic, not accuracy."""
import pytest

np = pytest.importorskip('numpy')
torch = pytest.importorskip('torch')
pytest.importorskip('cv2')
from app import inference as inf


def test_fold_calibration_follows_seed_and_view_logit_averaging(monkeypatch):
    class FixedNet:
        def __init__(self, offset):
            self.offset = offset

        def __call__(self, x):
            assert x.shape[0] == 2
            return (torch.tensor([[1., 2., 4., 0.], [4., 1., 0., 3.]]) + self.offset,
                    torch.tensor([-4., 2.]) + self.offset,
                    torch.tensor([1., -3.]) + self.offset)

    cal_a = {'T_grade': 2., 'T_dme': 2., 'T_gradable': 3.}
    cal_b = {'T_grade': 1., 'T_dme': 1., 'T_gradable': 1.}
    members = [(FixedNet(0.), cal_a, 0), (FixedNet(2.), cal_a, 0), (FixedNet(-1.), cal_b, 1)]
    monkeypatch.setattr(inf, '_load', lambda: (members, {'input_size': 8}))
    monkeypatch.setattr(inf.pp, 'prepare', lambda rgb, size: (np.zeros((3, size, size), np.float32), (0, 0, size), None))
    result, _, _ = inf._forward(np.zeros((8, 8, 3), np.uint8))
    for fold, (selected, cal) in enumerate(((members[:2], cal_a), (members[2:], cal_b))):
        outputs = [model(torch.zeros((2, 3, 8, 8))) for model, _, _ in selected]
        grade, dme, quality = [torch.stack([out[i] for out in outputs]).mean((0, 1)) for i in range(3)]
        np.testing.assert_allclose(result['grade'][fold], torch.softmax(grade / cal['T_grade'], 0), atol=1e-6)
        np.testing.assert_allclose(result['dme'][fold], torch.sigmoid(dme / cal['T_dme']), atol=1e-6)
        np.testing.assert_allclose(result['gradable'][fold], torch.sigmoid(quality / cal['T_gradable']), atol=1e-6)
    assert result['grade'].shape == (2, 4)
    assert result['ref_views'].shape == (2, 2)


def test_learned_quality_rejection_does_not_invent_blur(monkeypatch):
    monkeypatch.setattr(inf.pp, 'quality_metrics', lambda rgb: {
        'coverage': .8, 'red_ratio': .6, 'brightness': 120., 'overexposed': 0., 'sharpness': 100.,
    })
    quality = inf._quality(np.zeros((8, 8, 3), np.uint8), {'calibration': {'thr_gradable': .5}}, .1)
    assert not quality.gradable and quality.issues == ['low_quality']
