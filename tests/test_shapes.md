`tests/test_shapes.py`: a stored subscriber entry against `wakes.DEFAULTS`, the one list of a subscriber's fields `wakes.subscribers()` fills: a full entry reads back as written;
an entry lacking any one field but `conv` reads back with that field at its default and the rest as written;
and the writer, `wakes.subscriber()`, writes exactly `conv` and the fields `DEFAULTS` names, so a field it gains without a default fails here.
