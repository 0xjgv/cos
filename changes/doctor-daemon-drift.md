`cos doctor` reports a loaded LaunchDaemon that differs from the job `cos install-launchd` last staged in `<state root>/boot/`, ignoring variables staged empty, since launchd treats those as unset.
That is the state an update leaves when its `install-launchd --refresh` printed admin commands no admin ran: `cos serve` keeps running the old job until then.
