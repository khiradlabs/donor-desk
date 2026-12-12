#!/bin/sh
# Proof that reading a check needs no network. macOS sandbox-exec blocks every
# network call for the process. Run from the checks/ folder:  sh prove_offline.sh
cd "$(dirname "$0")"
DENY='(version 1)(allow default)(deny network*)'
PY=.venv/bin/python

echo "1. Control: inside the sandbox, a network call must fail."
sandbox-exec -p "$DENY" $PY -c "
import socket
try:
    socket.create_connection(('1.1.1.1', 443), timeout=3); print('   NETWORK REACHABLE - sandbox is not blocking')
except OSError as e:
    print('   blocked as expected:', e)"

echo "2. Apple Vision reader inside the same sandbox:"
sandbox-exec -p "$DENY" $PY -c "
import sys, json
from read_check import read_check
r = read_check('fake/check_02.png')
print('   read ok:', r['payer_name'], '|', r['amount_digits'], '| amounts_agree =', r['amounts_agree'])
bad = sorted(m for m in sys.modules if m.split('.')[0] in
             ('socket','ssl','http','urllib3','requests','httpx','aiohttp','anthropic','openai','boto3'))
print('   network modules loaded by the Vision path:', bad or 'none')"

echo "3. Whole evaluation (Vision reader) inside the sandbox:"
sandbox-exec -p "$DENY" $PY evaluate.py vision | grep -E "every field right|Bank strip"

if $PY -c "import torch, transformers" 2>/dev/null; then
  echo "4. TrOCR reader inside the sandbox (model loads from .hf_cache):"
  sandbox-exec -p "$DENY" $PY -c "
from read_check import read_check
r = read_check('fake/check_02.png', reader='trocr')
print('   read ok:', r['payer_name'], '|', r['amount_words'])" 2>&1 | grep -v -E "Warning|Loading weights"
fi
