# IntegrateAI Isolated Sandbox Image

Builds the minimal non-root Python runtime image used by `DockerSandboxRunner`.

```bash
docker build -t integrateai-sandbox:latest ./backend/sandbox
```

Security defaults applied at runtime:
- `--network=none`
- `--read-only` root filesystem with ephemeral `--tmpfs` `/workspace` and `/tmp`
- `--cpus=0.5`, `--memory=256m`, `--memory-swap=256m`, `--pids-limit=64`
- `--cap-drop=ALL`, `--security-opt=no-new-privileges`
- Zero host bind mounts (`-v` / `--mount`) and zero Docker socket access
