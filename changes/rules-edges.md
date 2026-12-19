When a `cos set ... kinds` rule starts or ends, the PR's next read alone decides what goes out, and sends the kinds that then show once.
Until that read no wake of the PR is sent, timed, replayed or popped up, so a missed wake no longer goes twice after a rule ends.
A session resumed meanwhile is shown nothing and is no longer marked offline for not answering, and the wake it gets next shows each thread as last read.
