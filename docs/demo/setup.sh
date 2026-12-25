#!/usr/bin/env bash
# Prepares the README demo (docs/demo/demo.tape): a project "on Overleaf" (a folder, see demo_overleaf.py) and a
# local copy that were synced once, then changed on both sides. Usage: source docs/demo/setup.sh <empty folder>
set -e
DEMO_DIR="$1"
DEMO_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/demo_overleaf.py"
export OLSYNC_DEMO_REMOTE="$DEMO_DIR/overleaf"
mkdir -p "$OLSYNC_DEMO_REMOTE/chapters" "$OLSYNC_DEMO_REMOTE/figures" "$DEMO_DIR/thesis"
cd "$OLSYNC_DEMO_REMOTE"

cat > main.tex <<'EOF'
\documentclass{article}
\title{Learning to Sync}
\begin{document}
\maketitle
\input{chapters/intro}
\input{chapters/results}
\bibliography{references}
\end{document}
EOF
printf '\\section{Introduction}\nKeeping files in sync is hard.\n' > chapters/intro.tex
printf '\\section{Results}\nTBD\n' > chapters/results.tex
printf '@article{knuth1984, title={Literate Programming}, author={Knuth, Donald}}\n' > references.bib
python3 -c "import sys; sys.stdout.buffer.write(b'\x89PNG\r\n\x1a\n' + bytes(range(256)))" > figures/pipeline.png

cp -r . "$DEMO_DIR/thesis"
cd "$DEMO_DIR/thesis"
python3 -c "from olsync import auth; auth.save_auth('.olauth', {'overleaf_session2': 'demo'}, 'demo', 'https://www.overleaf.com')"
ols() { OLSYNC_DEMO_DELAY=0 python3 "$DEMO_SCRIPT" "$@"; }
ols < /dev/null > /dev/null

# A co-author works on Overleaf ...
printf '\\section{Introduction}\nKeeping files in sync is hard, but it does not have to be.\n' \
  > "$OLSYNC_DEMO_REMOTE/chapters/intro.tex"
sed -i 's/Learning to Sync/Learning to Sync Everywhere/' "$OLSYNC_DEMO_REMOTE/main.tex"
# ... while you work locally
printf '\\section{Results}\nOur method syncs 10x faster.\n' > chapters/results.tex
sed -i 's/Learning to Sync/Learning to Sync Anywhere/' main.tex
cp figures/pipeline.png figures/accuracy.png

ols() { python3 "$DEMO_SCRIPT" "$@"; }
PS1=$'\\[\e[1;36m\\]~/thesis\\[\e[0m\\] \\[\e[1;35m\\]❯\\[\e[0m\\] '
set +e
