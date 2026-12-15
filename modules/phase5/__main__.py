"""Transfer Phase 4 memories between two paired devices."""
import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from .memory_sync import MemorySynchronizer, _valid_timeout
from .node_mesh import MeshNode
from ..phase4.memory_consolidator import MemoryConsolidator


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    key = commands.add_parser("pair-key", help="create a new private 32-byte pairing file")
    key.add_argument("file", type=Path)
    for name in ("receive", "sync"):
        p = commands.add_parser(name)
        p.add_argument("--device", required=True)
        p.add_argument("--peer", required=True)
        p.add_argument("--folder", type=Path, required=True, help="shared memory exchange directory")
        p.add_argument("--key", type=Path, required=True)
        p.add_argument("--db", type=Path, required=True, help="Phase 4 memory database")
        if name == "sync":
            p.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)
    if args.command == "pair-key":
        fd = os.open(args.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(os.urandom(32))
        return 0
    if args.command == "sync" and not _valid_timeout(args.timeout):
        parser.error("--timeout must be a positive number of seconds within the platform limit")
    if args.key.resolve().is_relative_to(args.folder.resolve()) or args.db.resolve().is_relative_to(args.folder.resolve()):
        parser.error("keep the private key and local database outside the exchange folder")
    node = MeshNode(args.device, args.folder, {args.peer: args.key.read_bytes()})
    with MemoryConsolidator(args.db) as db, MemorySynchronizer(node, db) as sync:
        node.start()
        try:
            if args.command == "sync":
                report = sync.sync_with_peer(args.peer, timeout=args.timeout)
                print(json.dumps(vars(report)))
                return 0 if report.success else 1
            print("Receiving memory updates. Press Ctrl+C to stop.", flush=True)
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            if args.command == "sync":
                print("Sync interrupted. A request already sent may still be delivered.", file=sys.stderr)
                return 130
            return 0
        finally:
            node.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error) as exc:
        sys.exit(str(exc))
