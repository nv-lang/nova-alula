#!/usr/bin/env bash
# Linux, from the Alula root with the pinned SDK and NOVA_HOME loaded.
# Build a temporary in-module driver. No connection to the user's BB.
set -euo pipefail
umask 077
D=$(mktemp -d /tmp/alula-review.XXXXXXXX)
trap 'rm -rf -- "$D"' EXIT
cp -R src nova.toml nova.lock.toml "$D/"
cp probes/pilot040/issuance/attempt_review*.nv "$D/src/standard_executor/"
cp probes/pilot040/issuance/review_observation.nv "$D/src/process_runner/"
cp --parents tools/service_call_{backend,store,protection}.py probes/check_plan/{check_plan.alula.md,registry.md} "$D/"
cd "$D"
cat >src/standard_executor/attempt_probe.nv <<'EOF'
module alula.standard_executor
import std.os.{Os, Proc}
import std.text
EOF
sed -n '/^fn attempt_fixture/,/^}/p; /^fn spawn_fixture/,/^}/p' src/standard_executor/attempt_review_test.nv >>src/standard_executor/attempt_probe.nv
cat >>src/standard_executor/attempt_probe.nv <<'EOF'
export fn attempt_probe(pin str) Fs Os Proc Time -> int {
    mut a = attempt_fixture()
    ro author = spawn_fixture("thr_a", "write")
    ro reviewer = spawn_fixture("thr_r", "read")
    a.author = "thr_a"
    a.author_issue = author.completed.split("\n").collect()[0].strip_prefix("instance pilot-") ?? panic("author")
    a.reviewer_issue = reviewer.completed.split("\n").collect()[0].strip_prefix("instance pilot-") ?? panic("reviewer")
    a.reviewer = "thr_r"
    a.prompt = digest("read")
    ro b = ReviewReader { project: "proj", host: "linux", server: "server", sha256: pin }
    match read_attempt(a, b, "thr_p", author, reviewer) {
        Some(decision) => {
            if decision.turn != "t-1" { return 7 }
            if decision.approved { return 0 }
            return 2
        }
        None => return 3
    }
}
EOF
cat >src/checkattempt.nv <<'EOF'
module alula.checkattempt
import std.fs.{Fs}
import std.os.{Os, Proc, real_proc, args, exit_process}
import alula.standard_executor.{attempt_probe}
import alula.engine.{Time}
fn main() Os Fs Io Time -> () {
    ro a = args()
    ro rc = with Proc = real_proc() { attempt_probe(a[1]) }
    if rc != 0 { exit_process(rc) }
}
EOF
NOVA_MULTI_TU_JOBS=2 nova build --strict-effects --toolchain clang src/checkattempt.nv -o attempt >atb.log 2>&1 || { tail -15 atb.log; exit 1; }; tail -2 atb.log
cat >bb-attempt <<'PY'
#!/usr/bin/python3 -I
from hashlib import sha256
import sys,json
def sha(x): return sha256(x.encode()).hexdigest()
mode=open(__file__+'.mode').read()
argv=sys.argv[1:]
reviewer="thr_r"
def issue(prompt):
 manifest='"/bin/bb"\n"thr_p"\n"thread"\n"spawn"\n'+sha(prompt)
 return sha(json.dumps(dict(instruction='PilotSpawn',input=sha(manifest)),separators=(',',':')))
subject=' '.join(['7'*64,sha('\n'.join(['alula-review-v2','0'*64,'demo','1','1'*64,'2','3','4','author','thr_a',issue('write'),'reviewer',reviewer,issue('read'),sha('read'),'5'*40,'6'*40,'7'*64,'8'*64,'9'*64,'a'*64])),'a'*64])
reply=('ALULA_REJECT ' if mode=='reject' else 'ALULA_ACCEPT ')+subject
if mode=='legacy': reply='APPROVE '+'7'*64
if argv==['status','--json']:
 obj=dict(serverId='server',project=dict(id='proj'),thread=dict(id='thr_p',environment=dict(hostId='linux')))
elif argv==['thread','show',reviewer,'--json']:
 obj=dict(thread=dict(id=reviewer,parentThreadId='foreign' if mode=='parent' else 'thr_p',status='active' if mode=='busy' else 'idle',queuedMessageCount=0,projectId='proj'),environment=dict(hostId='linux'))
elif argv==['thread','output',reviewer,'--json']:
 obj=dict(output=reply)
elif argv==['thread','log',reviewer,'--all','--json']:
 def event(n,k,**d):return dict(seq=n,threadId=reviewer,scope=dict(turnId="t-1"),type=k,data=d)
 obj=[event(1,'client/turn/requested',requestId='req',source='tell' if mode=='tell' else 'spawn',input=[dict(type='text',text='wrong' if mode=='prompt' else 'read')]),event(13,'turn/started'),event(157,'item/completed',item=dict(type='agentMessage',text='other' if mode=='answer' else reply)),event(160,'turn/completed',status='completed')]
 if mode!='missing':
  obj.insert(2,event(14,'turn/input/accepted',clientRequestId='other' if mode=='foreign' else 'req'))
 if mode=='duplicate': obj.insert(3,event(15,'turn/input/accepted',clientRequestId='req'))
 if mode=='reuse':obj.append(event(163,'turn/started'))
 if mode=='partial': obj.pop()
 if mode=='huge': print(' '*1050000)
else: sys.exit(1)
print(json.dumps(obj))
PY
chmod 700 bb-attempt
export BB_CLI="$D/bb-attempt"
pin=$(sha256sum bb-attempt | cut -d' ' -f1)
for m in accept reject parent busy tell prompt answer reuse partial huge legacy missing foreign duplicate; do
 echo -n "$m" > bb-attempt.mode
 rc=0; ./attempt "$pin" || rc=$?
 echo "$m $rc"
 case "$m:$rc" in accept:0|reject:2) ;; accept:*|reject:*) exit 1;; *:3) ;; *) exit 2;; esac
done
