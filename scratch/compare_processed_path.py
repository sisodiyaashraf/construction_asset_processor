import sys, os
sys.path.insert(0, os.path.abspath("."))
import hashlib
from core.database import db

def sha256(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()

a51 = db.get_asset(51)
print("Asset 51:")
print("original_path:", a51['original_path'])
print("  hash:", sha256(a51['original_path']))
print("processed_path:", a51['processed_path'])
print("  hash:", sha256(a51['processed_path']))

a55 = db.get_asset(55)
print("Asset 55:")
print("original_path:", a55['original_path'])
print("  hash:", sha256(a55['original_path']))
print("processed_path:", a55['processed_path'])
print("  hash:", sha256(a55['processed_path']))
