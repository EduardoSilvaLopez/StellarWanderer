"""One-off conversion of the savefiles made before the pilot had a rising and contacts (ContactsDialog). The game reads
only the current format, so the saves are converted here, to new files; the originals are never touched.

    python tools/migrate_saves_contacts.py SOURCE_DIR TARGET_DIR

Every save gets the rising Family and no contacts. A save that already has them is copied unchanged. Each new file keeps
the modification time of its source.
"""

from __future__ import annotations

import json
import os
import sys
from typing import List


def migrate_file(source: str, target: str) -> List[str]:
    """Converts the savefile `source` into the new file `target` (which must not exist). Returns what was changed, in
    words."""
    if os.path.exists(target):
        raise FileExistsError(target)
    with open(source, encoding='utf-8') as file:
        data = json.load(file)
    player: dict = data['player']
    changed: List[str] = []
    if 'rising' not in player:
        player['rising'] = 'FAMILY'
        changed.append('added the rising Family')
    if 'contacts' not in player:
        player['contacts'] = []
        changed.append('added the contacts (none)')
    with open(target, 'w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=4)
    status = os.stat(source)
    os.utime(target, ns=(status.st_atime_ns, status.st_mtime_ns))
    return changed


def main(source_dir: str, target_dir: str) -> None:
    os.makedirs(target_dir, exist_ok=True)
    for name in sorted(os.listdir(source_dir)):
        if not name.endswith('.json'):
            continue
        print(name)
        for message in migrate_file(os.path.join(source_dir, name), os.path.join(target_dir, name)):
            print(f"    {message}")


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
