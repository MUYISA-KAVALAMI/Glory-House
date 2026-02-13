from app import create_app
import json
from pathlib import Path

def load_config(path: str) -> dict:
    p = Path(path)
    if p.exists():
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {}

if __name__ == "__main__":
    app = create_app()
    cfg = load_config("config.json")
    if cfg:
        app.config.update(cfg)
    
    # Utiliser localhost au lieu de 127.0.0.1
    app.run(host="localhost", port=5000, debug=False)