#!/usr/bin/env python3
"""
convert_obsidian_links.py

Walks a vault directory and rewrites Obsidian-specific markdown syntax into
standard markdown that GitHub can render:

  ![[../../Images/foo bar.png]]        -> ![foo bar.png](../../Images/foo%20bar.png)
  ![[../../Images/foo.png|My Alt]]     -> ![My Alt](../../Images/foo.png)
  [[Some Note]]                        -> [Some Note](relative/path/Some%20Note.md)
  [[Some Note|Display Text]]           -> [Display Text](relative/path/Some%20Note.md)

Notes:
- For image embeds, the path inside [[ ]] is used as-is (relative to the
  current file, same as Obsidian resolves it), just URL-encoded.
- For note links [[Some Note]], Obsidian resolves by filename anywhere in
  the vault. This script builds an index of all .md files up front and
  matches by filename (case-insensitive) to figure out the real relative
  path from the current file to the target.
- If a [[Some Note]] link can't be resolved to an existing file, it is left
  untouched and printed as a warning so you can fix it by hand.
- Run with --dry-run first to preview changes without writing anything.

Usage:
    python convert_obsidian_links.py /path/to/vault
    python convert_obsidian_links.py /path/to/vault --dry-run
"""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import quote

IMAGE_EMBED_RE = re.compile(r"!\[\[([^\]]+)\]\]")
WIKILINK_RE = re.compile(r"(?<!!)\[\[([^\]]+)\]\]")

MD_SUFFIX = ".md"


def build_note_index(vault_root: Path):
    """Map lowercase filename (without extension) -> Path, for all .md files."""
    index = {}
    for md_file in vault_root.rglob("*.md"):
        key = md_file.stem.lower()
        # If duplicate filenames exist, keep the first but warn later on use.
        index.setdefault(key, []).append(md_file)
    return index


def encode_path(path_str: str) -> str:
    """URL-encode a relative path but keep the slashes intact."""
    parts = path_str.split("/")
    return "/".join(quote(p) for p in parts)


def convert_image_embed(match, current_file: Path):
    inner = match.group(1)
    if "|" in inner:
        path_part, alt_part = inner.split("|", 1)
    else:
        path_part, alt_part = inner, Path(inner).name

    path_part = path_part.strip()
    alt_part = alt_part.strip()
    encoded = encode_path(path_part)
    return f"![{alt_part}]({encoded})"


def convert_wikilink(match, current_file: Path, note_index: dict, vault_root: Path, warnings: list):
    inner = match.group(1)
    if "|" in inner:
        target_part, display_part = inner.split("|", 1)
    else:
        target_part, display_part = inner, inner

    target_part = target_part.strip()
    display_part = display_part.strip()

    # Obsidian note links usually omit the .md extension and may include a
    # relative/vault path already. Try direct resolution first, then fall
    # back to filename lookup across the vault.
    candidate = Path(target_part)
    if candidate.suffix.lower() != MD_SUFFIX:
        candidate_name = candidate.name
    else:
        candidate_name = candidate.stem

    key = candidate_name.lower()
    matches = note_index.get(key)

    if not matches:
        warnings.append(
            f"  [UNRESOLVED] {current_file}: could not find target for [[{target_part}]]"
        )
        return match.group(0)  # leave untouched

    if len(matches) > 1:
        warnings.append(
            f"  [AMBIGUOUS] {current_file}: multiple notes named '{candidate_name}', "
            f"using {matches[0]} (candidates: {[str(m) for m in matches]})"
        )

    target_file = matches[0]
    rel_path = Path(
        relative_to(current_file.parent, target_file)
    )
    encoded = encode_path(str(rel_path).replace("\\", "/"))
    return f"[{display_part}]({encoded})"


def relative_to(from_dir: Path, to_file: Path) -> str:
    """Compute a relative path from from_dir to to_file (os-independent)."""
    import os
    return os.path.relpath(to_file, start=from_dir)


def process_file(md_file: Path, vault_root: Path, note_index: dict, dry_run: bool, warnings: list):
    original = md_file.read_text(encoding="utf-8")
    text = original

    text = IMAGE_EMBED_RE.sub(lambda m: convert_image_embed(m, md_file), text)
    text = WIKILINK_RE.sub(
        lambda m: convert_wikilink(m, md_file, note_index, vault_root, warnings), text
    )

    if text != original:
        if dry_run:
            print(f"[WOULD CHANGE] {md_file}")
        else:
            md_file.write_text(text, encoding="utf-8")
            print(f"[CHANGED] {md_file}")
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description="Convert Obsidian links to GitHub-flavored markdown.")
    parser.add_argument("vault_path", type=str, help="Path to the Obsidian vault root")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    args = parser.parse_args()

    vault_root = Path(args.vault_path).resolve()
    if not vault_root.is_dir():
        print(f"Error: {vault_root} is not a directory", file=sys.stderr)
        sys.exit(1)

    note_index = build_note_index(vault_root)

    changed_count = 0
    warnings = []
    for md_file in vault_root.rglob("*.md"):
        if process_file(md_file, vault_root, note_index, args.dry_run, warnings):
            changed_count += 1

    print(f"\n{changed_count} file(s) {'would be' if args.dry_run else 'were'} modified.")

    if warnings:
        print(f"\n{len(warnings)} warning(s):")
        for w in warnings:
            print(w)


if __name__ == "__main__":
    main()
