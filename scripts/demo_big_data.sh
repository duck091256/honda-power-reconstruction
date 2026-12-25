#!/usr/bin/env bash
# Start the presentation from any working directory, without network access.
set -eu
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
    echo "Cần môi trường .venv của dự án. Xem README.md để cài đặt." >&2
    exit 1
fi
if [ ! -f runs/t23_delivery_r4/bundle/bundle_manifest.json ] || [ ! -f runs/t14_full/coverage.csv ]; then
    echo "Cần nhánh dev có dữ liệu T14 và T23 r4. Xem README.md." >&2
    exit 1
fi
exec .venv/bin/python -m streamlit run app/defense.py \
    --server.address 127.0.0.1 --server.port 8517 "$@"
