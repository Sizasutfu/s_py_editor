#!/usr/bin/env bash
# publish.sh — build and upload s-py-editor directly to PyPI
# Usage: ./publish.sh

set -euo pipefail
cd "$(dirname "$0")"

rm -rf dist build *.egg-info src/*.egg-info

python -m build
python -m twine check dist/*
python -m twine upload dist/*

echo "Published."