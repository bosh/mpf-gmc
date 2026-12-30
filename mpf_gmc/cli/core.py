"""Core project discovery and addon deployment helpers for MPF-GMC."""

import os
import shutil
import sys
from pathlib import Path

IGNORE_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".godot", "addons"}

DOTFILE_NAME = ".mpf-gmc"


def get_local_dotfile_path(start_dir=None) -> Path:
    """Returns the local .mpf-gmc path at the MPF root, GMC root, or start_dir."""
    base = normalize_path(start_dir or os.getcwd())
    root = find_mpf_root(base) or find_gmc_project_root(base, allow_project_godot_fallback=True) or base
    return root / DOTFILE_NAME


def get_global_dotfile_path() -> Path:
    """Returns the user-level ~/.mpf-gmc path."""
    return Path.home() / DOTFILE_NAME


def read_dotfile(path: Path) -> dict[str, str]:
    """Parses KEY=VALUE entries from a .mpf-gmc file."""
    if not path.is_file():
        return {}
    entries: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            entries[key.strip()] = val.strip().strip('"').strip("'")
    except OSError:
        return {}
    return entries


def write_dotfile(path: Path, entries: dict[str, str]):
    """Writes KEY=VALUE entries to a .mpf-gmc file, removing it if empty."""
    if not entries:
        if path.exists():
            path.unlink()
        return
    lines = ["# MPF-GMC CLI configuration"]
    for key, val in sorted(entries.items()):
        lines.append(f"{key}={val}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_gmc_config(start_dir=None) -> tuple[dict[str, str], list[Path]]:
    """Loads merged config (global ~/.mpf-gmc overridden by local .mpf-gmc) and active file paths."""
    merged: dict[str, str] = {}
    sources: list[Path] = []

    global_path = get_global_dotfile_path()
    if global_path.is_file():
        merged.update(read_dotfile(global_path))
        sources.append(global_path)

    local_path = get_local_dotfile_path(start_dir)
    if local_path != global_path and local_path.is_file():
        merged.update(read_dotfile(local_path))
        sources.append(local_path)

    return merged, sources


def get_godot_executable(start_dir=None) -> tuple[str | None, str]:
    """Resolves the Godot binary from .mpf-gmc config first, then system PATH.

    Returns (resolved_path_or_none, source_label).
    """
    cfg, _ = load_gmc_config(start_dir)
    configured = cfg.get("GODOT_PATH")
    if configured:
        return resolve_godot_executable(configured), "configured via .mpf-gmc"

    which_godot = shutil.which("godot")
    if which_godot:
        return resolve_godot_executable(which_godot), "system PATH"

    return None, "not configured or in system PATH"


def normalize_path(p) -> Path:
    """Resolves symlinks and strips Windows extended-length \\\\?\\ prefixes."""
    resolved = str(Path(p).resolve())
    if resolved.startswith("\\\\?\\UNC\\"):
        resolved = "\\" + resolved[7:]
    elif resolved.startswith("\\\\?\\"):
        resolved = resolved[4:]
    return Path(resolved)


def find_mpf_root(start_dir=None) -> Path | None:
    """Locates the top-level MPF YAML game root by walking up for config/."""
    base = normalize_path(start_dir or os.getcwd())
    for candidate in (base, *base.parents):
        if (candidate / "config").is_dir():
            return candidate
    return None


def find_gmc_project_root(start_dir=None, allow_project_godot_fallback=True) -> Path | None:
    """Locates the GMC/Godot project root (where gmc.cfg, project.godot, and addons/mpf-gmc live)."""
    base = normalize_path(start_dir or os.getcwd())
    if not base.is_dir():
        return None

    def has_gmc_files(folder: Path) -> bool:
        addon = folder / "addons" / "mpf-gmc"
        return (folder / "gmc.cfg").is_file() or addon.exists() or addon.is_symlink()

    mpf_root = find_mpf_root(base)

    # 1. Check current directory and ancestors up to mpf_root (handles running from nested subfolders)
    ancestors = [base]
    if mpf_root and mpf_root in base.parents:
        for parent in base.parents:
            ancestors.append(parent)
            if parent == mpf_root:
                break

    for candidate in ancestors:
        if has_gmc_files(candidate):
            return candidate

    # 2. Walk downward breadth-first style (root first, then sorted subfolders)
    search_root = mpf_root if (mpf_root and mpf_root in base.parents) else base
    for root, dirs, _ in os.walk(search_root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and not d.startswith("."))
        current = Path(root)
        if has_gmc_files(current):
            return normalize_path(current)

    # 3. Fallback to project.godot (ancestors first, then breadth-first walk)
    if allow_project_godot_fallback:
        for candidate in ancestors:
            if (candidate / "project.godot").is_file():
                return candidate
        for root, dirs, _ in os.walk(search_root):
            dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and not d.startswith("."))
            current = Path(root)
            if (current / "project.godot").is_file():
                return normalize_path(current)

    return None


def remove_existing_addon(target_path: Path):
    """Safely removes an existing addon directory or symlink."""
    if os.path.islink(target_path) or target_path.is_symlink() or target_path.is_file():
        os.unlink(target_path)
    elif target_path.is_dir():
        shutil.rmtree(target_path)


def initialize_gmc(source_addon_path, target_project_path, force_copy=False, force=False):
    """Deploys or links the embedded wheel core assets directly into the game workspace."""
    target_addon_dir = normalize_path(target_project_path) / "addons" / "mpf-gmc"
    is_junction = hasattr(target_addon_dir, "is_junction") and target_addon_dir.is_junction()

    if os.path.islink(target_addon_dir) or target_addon_dir.exists() or target_addon_dir.is_symlink() or is_junction:
        if not force:
            print(f"Error: Destination already exists at {target_addon_dir}. Use --force to overwrite.", file=sys.stderr)
            sys.exit(1)
        print("Cleaning old deployment assets at destination...")
        remove_existing_addon(target_addon_dir)

    target_addon_dir.parent.mkdir(parents=True, exist_ok=True)

    if force_copy:
        print("Deploying framework via hard copy mode...")
        shutil.copytree(source_addon_path, target_addon_dir)
        print("Deployment complete.")
        return

    try:
        print(f"Linking folder: {target_addon_dir} -> {source_addon_path}")
        os.symlink(source_addon_path, target_addon_dir, target_is_directory=True)
        print("\nInitialization complete via automated Symlink! Future updates will apply instantly.")
    except (PermissionError, OSError) as exc:
        print(f"\nError: Operating system rejected symlink creation ({exc}).", file=sys.stderr)
        if sys.platform == "win32":
            print("Tip: Enable Windows Developer Mode, run as Administrator, or pass '--copy' to copy files instead.", file=sys.stderr)
        else:
            print("Tip: Check directory permissions or pass '--copy' to copy files instead.", file=sys.stderr)
        sys.exit(1)


def resolve_godot_executable(raw_path: str) -> str:
    """Resolves a user-supplied Godot binary path, including PATH names and macOS .app bundles."""
    if not any(sep in raw_path for sep in ("/", "\\")) and not raw_path.startswith("~"):
        which_path = shutil.which(raw_path)
        if which_path:
            return str(Path(which_path).resolve())

    path = Path(raw_path).expanduser().resolve()
    if sys.platform == "darwin" and path.suffix == ".app" and path.is_dir():
        macos_dir = path / "Contents" / "MacOS"
        if macos_dir.is_dir():
            candidates = sorted(
                p for p in macos_dir.iterdir()
                if not p.name.startswith(".") and p.is_file() and os.access(p, os.X_OK)
            )
            if candidates:
                return str(candidates[0])
    return str(path)
