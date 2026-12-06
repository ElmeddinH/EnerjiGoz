#!/usr/bin/env bash
# EnerjiGöz — oflayn quraşdırma paketi. İnternet olan yerdə bir dəfə işə salın.
# Sonra internetsiz: pip install --no-index --find-links wheels -r requirements.txt
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip download -r requirements.txt -d wheels
echo "Hazırdır: $(pwd)/wheels ($(ls wheels | wc -l) fayl)"
