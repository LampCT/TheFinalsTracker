"""python build.py -> dist/FinalsTracker.pyz (one portable file, stdlib only)"""
import os, shutil, tempfile, zipapp
HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("__main__.py", "install.py", "watch.py", "tracker.py", "box.py", "ocr.ps1", "rapid.py")
stage = tempfile.mkdtemp()
for f in FILES: shutil.copy(os.path.join(HERE, f), stage)
shutil.copytree(os.path.join(HERE, "web"), os.path.join(stage, "web"))  # the history page
os.makedirs(os.path.join(HERE, "dist"), exist_ok=True)
out = os.path.join(HERE, "dist", "FinalsTracker.pyz")
zipapp.create_archive(stage, out); shutil.rmtree(stage)
print(f"built {out} ({os.path.getsize(out) // 1024} KB)")
