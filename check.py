import importlib
mods = ["flask", "faster_whisper", "pymupdf", "fastembed", "faiss",
        "rank_bm25", "numpy", "webview", "PyInstaller", "pytest"]
for m in mods:
    try:
        importlib.import_module(m)
        print("OK     ", m)
    except Exception as e:
        print("MISSING", m, "-", e)