import subprocess, sys
p = subprocess.Popen(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File","ocr.ps1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
for n, f in (("perf","after match personal performance"),("score","after match scoreboard"),("prog","after match progression"),("ped","finals team performance")):
    p.stdin.write(f"f {f}.png\n"); p.stdin.flush()
    open(f"fixtures/{n}.json","w",encoding="utf-8").write(p.stdout.readline())
p.stdin.write("q\n"); p.stdin.flush()
