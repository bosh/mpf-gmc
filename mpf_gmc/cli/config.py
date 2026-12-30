"""'config' subcommand to view or set persistent .mpf-gmc settings."""

import argparse
import os
import sys
from pathlib import Path

from .core import (
    get_global_dotfile_path,
    get_godot_executable,
    get_local_dotfile_path,
    load_gmc_config,
    read_dotfile,
    resolve_godot_executable,
    write_dotfile,
)


def register(subparsers):
    """Register the 'config' subcommand on the CLI parser."""
    cfg_parser = subparsers.add_parser(
        "config",
        help="View or update persistent .mpf-gmc CLI settings (such as Godot binary path).",
        description="Manages local (.mpf-gmc) or user-wide (~/.mpf-gmc) configuration overrides.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    cfg_parser.add_argument(
        "--godot",
        metavar="PATH",
        default=None,
        help="Set the Godot executable (or macOS .app bundle) path.",
    )
    cfg_parser.add_argument(
        "--clear",
        action="store_true",
        help="Remove the configured GODOT_PATH override from the target .mpf-gmc file.",
    )
    cfg_parser.add_argument(
        "--global", "-g",
        dest="is_global",
        action="store_true",
        help="Read/write ~/.mpf-gmc instead of the local project .mpf-gmc.",
    )
    cfg_parser.set_defaults(func=execute, needs_addon=False)


def execute(command, args, _source_addon_path):
    """Execute the 'config' subcommand."""
    base_dir = command.machine_path or os.getcwd()
    target_file = get_global_dotfile_path() if args.is_global else get_local_dotfile_path(base_dir)

    if args.clear:
        entries = read_dotfile(target_file)
        if "GODOT_PATH" in entries:
            del entries["GODOT_PATH"]
            write_dotfile(target_file, entries)
            print(f"Cleared GODOT_PATH from {target_file}")
        else:
            print(f"No GODOT_PATH entry found in {target_file}")
        return

    if args.godot:
        resolved = resolve_godot_executable(args.godot)
        if not Path(resolved).is_file():
            print(f"Error: Resolved Godot binary does not exist: {resolved}", file=sys.stderr)
            sys.exit(1)
        entries = read_dotfile(target_file)
        entries["GODOT_PATH"] = resolved
        write_dotfile(target_file, entries)
        print(f"Saved GODOT_PATH={resolved} to {target_file}")
        return

    # Default: display active configuration
    merged, sources = load_gmc_config(base_dir)
    godot_bin, godot_source = get_godot_executable(base_dir)

    print("=== MPF-GMC Configuration ===")
    print(f"Active Config Files : {', '.join(str(s) for s in sources) if sources else 'None'}")
    print(f"Configured GODOT_PATH: {merged.get('GODOT_PATH', '(not set)')}")
    print(f"Effective Godot Bin : {godot_bin or 'Not found'} ({godot_source})")
