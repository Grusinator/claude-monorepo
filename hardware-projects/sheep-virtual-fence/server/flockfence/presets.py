"""Configuration presets per use case (docs/00-use-cases.md).

A preset NEVER enables the stimulus: it always sets stim_enabled=False. Enabling the pulse is a
separate, explicit step.
"""
from __future__ import annotations

from .protocol import CollarConfig

PRESETS: dict[str, dict] = {
    "training": {
        "title": "Training (U1)",
        "desc": "Virtual line 2-5 m inside a physical fence; sound only; frequent reports.",
        "values": dict(learning_mode=True, warn_dist_m=6, near_dist_m=20, min_audio_ms=5000,
                       report_interval_s=300, far_interval_s=20, rest_interval_s=600),
    },
    "standard": {
        "title": "Standard paddock (U2)",
        "desc": "Day-to-day containment with balanced battery use.",
        "values": dict(learning_mode=True, warn_dist_m=10, near_dist_m=30, min_audio_ms=5000,
                       report_interval_s=600, far_interval_s=30, rest_interval_s=900),
    },
    "strip_grazing": {
        "title": "Strip grazing (U3)",
        "desc": "Fence moved often; slightly shorter zone, normal reporting.",
        "values": dict(learning_mode=True, warn_dist_m=8, near_dist_m=25, min_audio_ms=5000,
                       report_interval_s=600, far_interval_s=30, rest_interval_s=900),
    },
    "conservation": {
        "title": "Conservation grazing (U4)",
        "desc": "Remote, large areas: wide zone, long warning, maximum battery life.",
        "values": dict(learning_mode=True, warn_dist_m=15, near_dist_m=35, min_audio_ms=8000,
                       report_interval_s=900, far_interval_s=60, rest_interval_s=1800),
    },
    "tracking_only": {
        "title": "Tracking only (U5)",
        "desc": "No cues in practice; positions, activity and alarms only.",
        "values": dict(learning_mode=True, warn_dist_m=3, near_dist_m=8, min_audio_ms=30000,
                       report_interval_s=900, far_interval_s=120, rest_interval_s=1800),
    },
}


def apply_preset(cfg: CollarConfig, name: str) -> CollarConfig:
    if name not in PRESETS:
        raise KeyError(name)
    d = cfg.to_dict()
    d.update(PRESETS[name]["values"])
    d["stim_enabled"] = False  # never via a preset
    return CollarConfig.from_dict(d).clamp()
