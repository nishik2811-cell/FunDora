"""Model architecture shared by training (ml/finetune.py) and serving. State-dict keys depend on it.

Backbones: any timm CNN name, or "retfound_mae" = RETFound (ViT-L/16, MAE-pretrained on 1.6M colour fundus photos,
Zhou et al., Nature 2023; weights CC BY-NC 4.0). Its pretrained weights are only needed for training: point
RETFOUND_WEIGHTS at RETFound_mae_natureCFP.pth. Serving loads our fine-tuned state dict instead.
"""
import os

import timm
import torch
import torch.nn as nn

GRADES = ["no_dr", "mild", "moderate", "severe_pdr"]
RETFOUND = "retfound_mae"


def _retfound(pretrained: bool) -> nn.Module:
    m = timm.create_model("vit_large_patch16_224", pretrained=False, num_classes=0, global_pool="avg", drop_path_rate=0.2)
    if pretrained:
        path = os.environ.get("RETFOUND_WEIGHTS")
        if not path:
            raise RuntimeError("Set RETFOUND_WEIGHTS to RetFound_mae_natureCFP.pth to train from RETFound")
        ckpt = torch.load(path, map_location="cpu", weights_only=False)
        state = ckpt.get("model", ckpt)
        # MAE checkpoint: drop decoder/mask/head; the final norm becomes the pooled-feature norm (fresh fc_norm is the
        # RETFound fine-tuning recipe too), so it is left out and fc_norm trains from scratch.
        state = {k: v for k, v in state.items() if not k.startswith(("decoder", "mask_token", "head", "norm."))}
        missing, unexpected = m.load_state_dict(state, strict=False)
        if [k for k in missing if not k.startswith("fc_norm")] or unexpected:
            raise RuntimeError(f"RETFound weights do not match: missing={missing[:5]} unexpected={unexpected[:5]}")
    return m


class Net(nn.Module):
    """Pretrained backbone with three heads: grade (4-way), DME (binary), gradable (binary)."""

    def __init__(self, name: str, pretrained: bool = True):
        super().__init__()
        self.is_vit = name == RETFOUND
        if self.is_vit:
            self.backbone = _retfound(pretrained)
        else:
            self.backbone = timm.create_model(name, pretrained=pretrained, num_classes=0, drop_rate=0.3)
        d = getattr(self.backbone, "head_hidden_size", None) or self.backbone.num_features  # MobileNetV3: conv head widens 960 -> 1280
        self.grade = nn.Linear(d, len(GRADES))
        self.dme = nn.Linear(d, 1)
        self.gradable = nn.Linear(d, 1)

    def heads(self, pooled):
        return self.grade(pooled), self.dme(pooled).squeeze(1), self.gradable(pooled).squeeze(1)

    def forward(self, x):
        return self.heads(self.backbone(x))

    def forward_with_features(self, x):
        """Returns (spatial feature map [B, C, H, W], head outputs) so Grad-CAM can take gradients w.r.t. the map.
        For the ViT, patch tokens are reshaped into their 14x14 grid and pooled from that same tensor."""
        if self.is_vit:
            b = self.backbone
            tokens = b.forward_features(x)[:, b.num_prefix_tokens:]
            n = int(tokens.shape[1] ** 0.5)
            fmap = tokens.transpose(1, 2).reshape(tokens.shape[0], tokens.shape[2], n, n)
            pooled = b.fc_norm(fmap.flatten(2).mean(-1))
            return fmap, self.heads(pooled)
        fmap = self.backbone.forward_features(x)
        pooled = self.backbone.forward_head(fmap, pre_logits=True)
        return fmap, self.heads(pooled)
