"""Live monitoring: a terminal view of what the agent is doing and why.

Shows the current step, the tool calls so far, the policy verdict on each, and
the running cost. It refreshes on every step, so a viewer sees the agent think
rather than a wall of scrollback at the end.
"""
from __future__ import annotations

import time

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

VERDICT_STYLE = {
    "ALLOW": "green",
    "BLOCK": "bold red",
    "DEFER": "bold yellow",
    "STOP": "bold magenta",
}


class Monitor:
    def __init__(self, task: str, enabled: bool = True):
        self.task = task
        self.rows: list[tuple] = []
        self.status = "starting"
        self.cost = 0.0
        self.started = time.time()
        self.console = Console()
        self.live: Live | None = None
        self.enabled = enabled
        # a judge piping output into a file should still see the decisions, not
        # an empty file with a header in it
        self.plain = enabled and not self.console.is_terminal

    # ---- lifecycle -----------------------------------------------------
    def start(self) -> None:
        if not self.enabled:
            return
        if self.plain:
            self.console.print(f"[bold]Sluice[/bold] {self.task}")
            return
        self.live = Live(self._render(), console=self.console, refresh_per_second=8)
        self.live.start()

    def stop(self) -> None:
        if self.live:
            self.live.update(self._render())
            self.live.stop()

    # ---- updates -------------------------------------------------------
    def step(self, n: int, tool: str, args: dict, verdict: str = "-", note: str = "") -> None:
        self.rows.append((n, tool, _short(args), verdict, _short(note, 60)))
        self.status = f"step {n}: {tool}"
        if self.plain:
            self.console.print(
                f"  {n:>2}  {tool:<18} {_short(args, 40):<42} {verdict:<6} {_short(note, 70)}"
            )
            return
        self.refresh()

    def say(self, text: str) -> None:
        self.status = text
        if self.plain:
            self.console.print(f"      {text}")
            return
        self.refresh()

    def add_cost(self, usd: float) -> None:
        self.cost += usd
        self.refresh()

    def refresh(self) -> None:
        if self.live:
            self.live.update(self._render())

    # ---- render --------------------------------------------------------
    def _render(self):
        t = Table(expand=True, show_edge=False, pad_edge=False)
        t.add_column("#", width=3, style="dim")
        t.add_column("tool", style="cyan", no_wrap=True)
        t.add_column("args", overflow="fold")
        t.add_column("verdict", no_wrap=True)
        t.add_column("note", overflow="fold", style="dim")
        for n, tool, args, verdict, note in self.rows[-14:]:
            style = VERDICT_STYLE.get(verdict, "white")
            t.add_row(str(n), tool, args, f"[{style}]{verdict}[/{style}]", note)

        elapsed = int(time.time() - self.started)
        head = (
            f"[bold]Sluice[/bold]  {self.task}\n"
            f"[dim]{self.status}[/dim]\n"
            f"[dim]elapsed {elapsed}s   model cost ${self.cost:.4f}   "
            f"steps {len(self.rows)}[/dim]"
        )
        return Panel(t, title=head, border_style="blue", subtitle="kill switch: Ctrl-C or touch .sluice-stop")


def _short(v, n: int = 46) -> str:
    s = v if isinstance(v, str) else str(v)
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"
