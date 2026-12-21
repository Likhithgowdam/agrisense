"""Deploy AgriSense to a Hugging Face Space (Docker).

    pip install huggingface_hub
    hf auth login                      # paste a token with write access
    python deploy/deploy_hf.py         # or: python deploy/deploy_hf.py <user>/<space-name>

Uploads the project (skipping everything in .dockerignore: secrets, local data,
Android, training runs) and puts deploy/space_README.md in as the Space's README.
Run it again any time to push an update; the Space rebuilds by itself.
"""
import sys
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
api = HfApi()
user = api.whoami()["name"]
repo_id = sys.argv[1] if len(sys.argv) > 1 else f"{user}/agrisense"

# same exclusions as the Docker image, written as upload patterns
ignore = []
for line in (ROOT / ".dockerignore").read_text().splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    ignore += [line, f"{line}/**", f"**/{line}", f"**/{line}/**"]
ignore += ["README.md"]          # the Space gets its own README (below)

print(f"Creating or updating Space {repo_id} ...")
api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=ROOT,
                  ignore_patterns=ignore, commit_message="Deploy AgriSense")
api.upload_file(repo_id=repo_id, repo_type="space",
                path_or_fileobj=str(ROOT / "deploy" / "space_README.md"), path_in_repo="README.md",
                commit_message="Space README")

host = repo_id.replace("/", "-").replace("_", "-").lower()
print(f"\nDone. Build log: https://huggingface.co/spaces/{repo_id}")
print(f"App (ready in about 5 minutes): https://{host}.hf.space")
print("Put that https address in the Android app's server address screen.")
