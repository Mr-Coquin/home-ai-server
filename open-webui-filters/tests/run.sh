#!/bin/bash
# Все проверки фильтров. Нужны только: pip install aiohttp httpx pydantic
cd "$(dirname "$0")" || exit 1
code=0
for t in test_*.py; do
  out=$(python3 "$t" 2>&1) && echo "$t: $(grep -o "всего.*" <<<"$out" | tail -1)" || { echo "$out" | tail -40; code=1; }
done
exit $code
