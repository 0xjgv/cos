`tests/live_profile.py`, a by-hand live test, runs the real `cos profile poteto` against the real `claude` binary.
It checks that the packaged `poteto` profile reaches the session: the model, permission mode, plugin, agent and memory directory Claude Code reports, and a four-line canary answer that only the profile's terms and inlined files can give.
Until now every `cos profile` test stubbed `claude`.
