from pathlib import Path

import environ


BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

env = environ.Env()

env_file = ROOT_DIR / ".env"

if env_file.is_file():
    environ.Env.read_env(env_file)