Drop files here while `--watch inbox/incoming` is running.

    python -m sluice.run --watch inbox/incoming --interval 3

Anything new that lands is picked up once, processed, and left at the gate. This
is the folder the demo uses, because it makes "unattended" visible: the agent is
already running before the file exists.
