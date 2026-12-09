# test_wakes_deliver.py

Covers a pass of `cos/bin/wakes.py` with the real outside, `wakes.Effects`: the request each wake, end notice and close sends reaches `deliver.act`, `deliver.close` and `deliver.popup` as they run, with stub `reason-network`, `rex`, `claude`, `rex-agents` and `gh`.
`RealOutsideTests` ports the `tests/test_durable_two_machines.py` `TwoMachineTests` cases that still hold on one machine, and the notify pop-up of `tests/test_durable_decide.py`.

- `RealOutsideTests`: a live session sent its WAKE over Reason, a gone session resumed with it as its prompt, an end notice reaching a push-only session and the close request after it answered by `deliver.close`, and a ready pop-up sent to the person `machine.json` names as `notify`.
