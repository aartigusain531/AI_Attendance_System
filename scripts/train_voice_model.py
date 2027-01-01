import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from app import app, build_voice_profiles


def train_voice_model():
    with app.app_context():
        profiles = build_voice_profiles(force=True)

    if not profiles:
        raise SystemExit(
            "No usable voice recordings found in the configured voice dataset."
        )

    students = {roll_number for roll_number, _ in profiles}
    print(
        f"Built {len(profiles)} voice embeddings for {len(students)} students."
    )
    print(
        "Profile cache: "
        f"{os.path.join(config.VOICE_MODEL_CACHE_DIR, 'voice_profiles.npz')}"
    )


if __name__ == "__main__":
    train_voice_model()
