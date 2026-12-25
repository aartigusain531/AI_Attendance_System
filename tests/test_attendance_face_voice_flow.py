from pathlib import Path


def test_face_success_marks_attendance_without_starting_voice_recording():
    template = (
        Path(__file__).resolve().parents[1] / "templates" / "attendance.html"
    ).read_text(encoding="utf-8")

    recognized_branch = template[
        template.index("if (data.recognized && data.student)")
        : template.index("} else if (data.ambiguous)")
    ]

    assert "Marking attendance..." in recognized_branch
    assert "submitFaceFallback()" in recognized_branch
    assert "recordVoiceAndSubmit()" not in recognized_branch


def test_face_not_recognized_starts_voice_fallback():
    template = (
        Path(__file__).resolve().parents[1] / "templates" / "attendance.html"
    ).read_text(encoding="utf-8")

    assert 'statusEl.textContent = "Face not recognized. Switching to voice recognition...";' in template
    assert "await recordVoiceFallback();" in template
