`tests/test_ingress.py`: `ingress.request`'s timeout bounds the whole request.
A reply sent a part every 0.4 s (1.6 s in all, no one socket read waiting the 1 s timeout) ends near 1 s with a `timed out` error.
A host that resolves to three addresses whose connects stall ends near 1 s, not after a full timeout per address.
An address whose family the machine refuses (an IPv6 one, say) is skipped for the next one, which answers.
