#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bin_dir="${HOME}/.local/bin"
python_bin="${GURA_LOOP_PYTHON:-${HOME}/.local/bin/python3.11}"

mkdir -p "$bin_dir"

cat > "${bin_dir}/loopctl" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export GURA_LOOP_HOME="\${GURA_LOOP_HOME:-${repo_root}}"
export GURA_LOOP_PYTHON="\${GURA_LOOP_PYTHON:-${python_bin}}"
export PYTHONPATH="\${GURA_LOOP_HOME}/src\${PYTHONPATH:+:\${PYTHONPATH}}"
exec "\${GURA_LOOP_PYTHON}" -m gura_loop.cli "\$@"
EOF

cat > "${bin_dir}/gura-loop" <<EOF
#!/usr/bin/env bash
set -euo pipefail
exec "${bin_dir}/loopctl" "\$@"
EOF

cat > "${bin_dir}/guraloop" <<EOF
#!/usr/bin/env bash
set -euo pipefail
exec "${bin_dir}/loopctl" "\$@"
EOF

chmod +x "${bin_dir}/loopctl" "${bin_dir}/gura-loop" "${bin_dir}/guraloop"

echo "Installed loopctl, gura-loop, and guraloop into ${bin_dir}"

