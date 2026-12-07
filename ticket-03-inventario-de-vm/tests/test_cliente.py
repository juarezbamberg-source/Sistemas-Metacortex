import sys, os, subprocess
sys.path.insert(0,"/home/ethos/.assistant/workspace/work/metacortex")
import metavm

os.environ["PATH"]="/home/ethos/.assistant/workspace/work/ssh-lab/fakebin:"+os.environ["PATH"]
log="/home/ethos/.assistant/workspace/work/ssh-lab/chamadas.log"

casos=[
 ("ssh",       "ssh",      ["-o","BatchMode=yes","-o","UserKnownHostsFile="], "cliente OpenSSH"),
 ("dbclient",  "dbclient", ["-y","-T"], "cliente dropbear"),
 ("auto",      "auto",     ["-o","BatchMode=yes"], "auto escolhe o do PATH"),
 ("caminho",   "/home/ethos/.assistant/workspace/work/ssh-lab/fakebin/ssh", ["-o","BatchMode=yes"], "caminho absoluto"),
]
falhas=0
for rotulo, cmd, deveConter, desc in casos:
    if os.path.exists(log): os.remove(log)
    h=metavm.Host("t","127.0.0.1",2222,"ethos","/tmp/k",cmd)
    metavm.ssh_exec(h,"hostname")
    linha=open(log).read() if os.path.exists(log) else ""
    ok=all(t in linha for t in deveConter)
    print(f"{'OK   ' if ok else 'FALHA'} {rotulo:10} ({desc})")
    if not ok:
        falhas+=1
        print(f"        esperava {deveConter} em: {linha[:100]}")
print()
print("RESULTADO:", "TODOS OK" if falhas==0 else f"{falhas} falha(s)")
sys.exit(1 if falhas else 0)
