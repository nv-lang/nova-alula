# Sourced by check-linux-release.sh. Keep stdout deterministic for cmp.
release_inputs() {
    local tool path status
    for path in "$root" "$js"; do
        if [[ "$path" == "$js" && ! -e "$path/.git" ]]; then continue; fi
        git -C "$path" rev-parse HEAD 'HEAD^{tree}' || return 1
        status=$(git -C "$path" status --porcelain --untracked-files=all) || return 1
        if [[ -n "$status" ]]; then
            printf 'Dirty release input %s\n%s\n' "$path" "$status" >&2
            return 1
        fi
    done
    sha256sum -- "$cli" "$old_cli" "$identity" "$js/src/index.mjs" "$root/oracle.pin" || return 1
    for tool in nova git python3 strace; do
        path=$(type -P "$tool") || return 1
        sha256sum -- "$path" || return 1
    done
}

release_result() {
    local name=$1 log=$2 count
    case "$name" in
        examples) count=117 ;;
        release-pins) count=4 ;;
        process-plan-refusals|service037-tests) count=3 ;;
        review-turn|review-issuance|child-single|child-batch)
            # Ordered, deterministic case transcripts. Review any change with the probe.
            local expected actual
            case "$name" in
                review-turn) expected=1154d768e978a7c422f11cc6d645fede7aa8852a736261b2416762598449a4cf ;;
                review-issuance) expected=b5a05df50bde56612a3e8ec16ec5be31abe02d8e5955b989614b3b9b2dc0ec1d ;;
                child-single) expected=efe500b58fb74718e80d47cd307732fb88e98c9ff297c7c868efcb04a6521477 ;;
                child-batch) expected=36495ed45b5669a96cf99457484adca502d57ca3b7f4beed2973a3a78a875796 ;;
            esac
            actual=$(sha256sum < "$log") || return 1
            [[ ${actual%% *} == "$expected" ]]
            return ;;
        service-adapters-native|service-https-native|service-store-native|service-store-native-strict)
            awk '/^PASS / {n++} /^PASS:/ {s++}
                END {exit !(s==1 && n>0 && NF==4 && $1=="PASS:" && $2==n && $3=="FAIL:" && $4=="0")}' "$log"
            return ;;
        *) return 0 ;;
    esac
    awk -v n="$count" '/tests passed$/ {s++}
        END {exit !(s==1 && $0==n " of " n " tests passed")}' "$log"
}

check() {
    local name=$1 rc=0
    shift
    local log="$logs/$name.log"
    if release_inputs | cmp -s - "$logs/inputs.log"; then
        "$@" > "$log" 2>&1 || rc=$?
        if (( rc == 0 )) && ! release_result "$name" "$log"; then
            echo "Missing or unexpected test evidence" >> "$log"
            rc=65
        fi
    else
        echo "Inputs changed before launch" > "$log"
        rc=66
    fi
    if ! release_inputs | cmp -s - "$logs/inputs.log"; then
        echo "Inputs changed at completion" >> "$log"
        if (( rc == 0 )); then rc=66; fi
    fi
    sha256sum -- "$log" >> "$logs/steps.sha256"
    printf '%s\t%s\n' "$name" "$rc" >> "$logs/results.tsv"
    if (( rc != 0 )); then
        printf 'FAIL %s (%s) — %s\n' "$name" "$rc" "$logs/$name.log"
        failed=1
    else
        printf 'PASS %s\n' "$name"
    fi
}

release_complete() {
    awk -F '\t' 'NR==FNR {plan[++n]=$0; next}
        FNR==1 {if ($0!="step\texit") bad=1; next}
        {i++; if (NF!=2 || $1!=plan[i] || $2 !~ /^0$/) bad=1}
        END {exit (bad || !n || i!=n)}' "$2" "$1"
}
