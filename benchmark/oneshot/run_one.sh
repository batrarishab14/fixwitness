#!/usr/bin/env bash
# usage: run_one.sh NAME URL COMMIT [WORKDIR]. Fresh venv -> install -> one command. Prints timings (seconds).
set -u
name=$1; url=$2; c=$3; w=${4:-/tmp/oneshot}; rm -rf "$w/$name" "$w/venv_$name"; mkdir -p "$w"
src=${FW_SRC:-git+https://github.com/batrarishab14/fixwitness}
t0=$(date +%s)
python3 -m venv "$w/venv_$name" && "$w/venv_$name/bin/pip" -q install "fixwitness-data[all] @ $src" >"$w/$name.install.log" 2>&1
t1=$(date +%s)
git clone -q "$url" "$w/$name" && git -C "$w/$name" checkout -q "$c"
t2=$(date +%s)
cd "$w/$name" && timeout 900 "$w/venv_$name/bin/fixwitness" check --base "$c^" >"$w/$name.out" 2>&1; rc=$?
t3=$(date +%s)
echo -e "$name\tinstall=$((t1-t0))s\tclone=$((t2-t1))s\trun=$((t3-t2))s\ttotal=$((t3-t0))s\texit=$rc"
