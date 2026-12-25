# Security

fixwitness executes the scripts you give it. It runs each one in a fresh temporary directory
with a minimal environment and a timeout, and it never uses a shell to build the command line.
That is process isolation, not a sandbox: the scripts run as your user.

## What is isolated (each line has a test in `tests/test_runner_safety.py`)

- **Environment:** the script gets only `PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `PYTHONDONTWRITEBYTECODE`,
  `PYTHONHASHSEED`, `TZ` and the variables you name with `--pass-env` / `pass_env`. Tested with fake `AWS_ACCESS_KEY_ID`,
  `GITHUB_TOKEN`, `SNOWFLAKE_PASSWORD`, `DATABRICKS_TOKEN` and `OPENAI_API_KEY` set in the parent: none reach the script
  unless named. (`PATH` is copied from your environment.)
- **Working directory:** each case runs in its own directory with `HOME` and `TMPDIR` pointing into it; a script that
  writes a relative path writes there, not into your repository (tested for file mode, where the script's working
  directory is that folder).
- **Memory (opt-in):** `--max-memory-mb N` / `max_memory_mb = N` sets `RLIMIT_AS` (virtual memory) on each script run
  (Linux tested; macOS uses the same call and is untested). Default is off: polars did not import under 1 GB and DuckDB
  failed at 1 GB in a measurement, so no default is safe. Not applied to the DataFrame/script server fast path, which forks
  from a long-running server process.
- **Timeout** per run, and the whole process group is killed.
- **Network:** blocked only with `--no-network` (Linux user namespaces, off by default).

## What is NOT isolated

A script can still read any file your user can read (SSH keys, cloud credentials in `~/.aws`, other repositories),
write anywhere your user can write outside its own directory using absolute paths, use the network unless
`--no-network` is set, and spawn processes. There is no filesystem sandbox and no syscall filter. Environment variables
are filtered, files are not.

- Run fixwitness inside a container or a CI runner when the scripts are not trusted.
- The built-in attack payloads only try to create an empty marker file in the temporary directory.
- The MCP server refuses programs outside the built-in allow-list (python, bash, sh, node, ...).

To report a vulnerability in fixwitness itself, open a GitHub security advisory on this repository.
