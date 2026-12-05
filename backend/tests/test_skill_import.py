"""Skills from this computer: a zip of the skill folder (any zip tool, Windows backslashes included) or a SKILL.md."""
import io
import zipfile


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


SKILL = "---\nname: carousel-design\ndescription: Make carousels\n---\n# Carousel\nSteps"


def _up(client, name, data, overwrite=False):
    return client.post("/api/skills/import", files={"file": (name, data)}, data={"overwrite": str(overwrite).lower()})


def test_zip_with_folder_and_extra_files(client):
    data = _zip({"carousel-design/SKILL.md": SKILL, "carousel-design/scripts/render.mjs": "x",
                 "carousel-design/templates/01.html": "<p>", "__MACOSX/._SKILL.md": "junk"})
    r = _up(client, "carousel-design-skill.zip", data)
    assert r.status_code == 200, r.text
    assert r.json()["slug"] == "carousel-design" and r.json()["files"] == 3
    skills = {s["slug"]: s for s in client.get("/api/skills").json()}
    assert skills["carousel-design"]["description"] == "Make carousels" and skills["carousel-design"]["enabled"]

    # same name again: asks first, then replaces
    r = _up(client, "carousel-design-skill.zip", data)
    assert r.status_code == 409 and "Ghi đè" in r.json()["detail"]
    assert _up(client, "carousel-design-skill.zip", data, overwrite=True).status_code == 200


def test_zip_at_root_backslashes_and_single_md(client):
    r = _up(client, "my-tool-v1.2.0.zip", _zip({"SKILL.md": "# No front matter\nDo it", "refs" + chr(92) + "a.md": "ref"}))
    assert r.status_code == 200, r.text
    assert r.json()["slug"] == "my-tool" and r.json()["files"] == 2  # name from the zip, version dropped
    r = _up(client, "SKILL.md", b"---\nname: Viet Bai\ndescription: d\n---\nbody")
    assert r.status_code == 200 and r.json()["slug"] == "viet-bai"


def test_rejects_bad_files(client):
    assert _up(client, "x.zip", _zip({"../evil/SKILL.md": SKILL})).status_code == 400
    assert _up(client, "x.zip", _zip({"readme.txt": "no skill"})).status_code == 400
    assert _up(client, "x.zip", _zip({"a/SKILL.md": SKILL, "b/SKILL.md": SKILL})).status_code == 400
    assert _up(client, "x.zip", b"not a zip").status_code == 400
    assert _up(client, "x.exe", b"MZ").status_code == 400
