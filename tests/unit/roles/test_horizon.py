from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_horizon_cache_prefix_tracks_image():
    vars_data = yaml.safe_load(
        (ROOT / "roles/horizon/vars/main.yml").read_text()
    )

    raw = vars_data["_horizon_helm_values"]["conf"]["horizon"][
        "local_settings"
    ]["config"]["raw"]

    prefix = raw["CACHES['default']['KEY_PREFIX']"]

    assert "atmosphere_images['horizon']" in prefix
    assert "hash('sha256')" in prefix