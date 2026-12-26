import hashlib
import json
from tempfile import NamedTemporaryFile
from pathlib import Path

PRESETS = {
    "Personal Calendar": "Choose visually appealing photos for a personal memory calendar. Prioritize meaningful activities, natural expressions, clear subjects and pleasant composition. Avoid screenshots, documents and severe blur. Do not invent identities or relationships.",
    "Family Memories": "Prioritize candid expressions, shared activities, celebrations and everyday memories. A meaningful moment can outweigh minor technical imperfections. Avoid inventing identities or relationships.",
    "Travel Calendar": "Prioritize distinctive landscapes, places, landmarks and travel experiences. Prefer clear composition and varied scenes.",
    "Pets": "Prioritize engaging, clear photos of animals, expressive poses and natural moments.",
    "Photography": "Prioritize composition, lighting, sharpness, exposure and visual appeal."
}
DEFAULT = PRESETS["Personal Calendar"]

def read(folder):
    path = Path(folder)/"prompt.json"
    if not path.exists(): return DEFAULT
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        raise ValueError("Invalid project prompt.json.")
    return data["prompt"]

def save(folder, prompt):
    with NamedTemporaryFile("w", dir=folder, encoding="utf-8", delete=False) as handle:
        temp = Path(handle.name)
        json.dump({"prompt": prompt}, handle, indent=2)
    try:
        temp.replace(Path(folder) / "prompt.json")
    finally:
        temp.unlink(missing_ok=True)

def version(prompt):
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()
