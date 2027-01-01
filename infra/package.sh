#!/usr/bin/env bash
# Build the Lambda package in infra/build/package. Needs data/, from `python -m ingest`.
set -euo pipefail
cd "$(dirname "$0")/.."
package=infra/build/package
rm -rf "$package"
mkdir -p "$package/data"
cp data/regulations.json data/handbook.json "$package/data/"
cp -R api assistant ingest config.toml "$package/"
# boto3 comes with the Lambda runtime.
uv export --quiet --locked --no-dev --no-hashes --output-file infra/build/requirements.txt
uv pip install --quiet --requirement infra/build/requirements.txt --target "$package" \
  --python-version 3.13 --python-platform aarch64-manylinux2014 --only-binary :all:
find "$package" -name __pycache__ -type d -prune -exec rm -rf {} +
