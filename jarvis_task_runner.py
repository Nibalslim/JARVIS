#!/usr/bin/env python3
import argparse
from jarvis import JarvisAgent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--command", required=True)
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()

    agent = JarvisAgent(args.config)
    try:
        result = agent.process_input(args.command)
        if isinstance(result, dict) and not result.get("success", True):
            print("Task failed. Review the local application status.")
            import sys
            sys.exit(1)
    finally:
        try:
            agent.shutdown()
        except Exception:
            pass

if __name__ == "__main__":
    main()
