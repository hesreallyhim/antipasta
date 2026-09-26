"""Main CLI entry point for antipasta.

``antipasta [PATH]...`` runs the report. ``config``, ``vcs`` and ``test-health``
are subcommands; anything else on the command line belongs to the report.
"""

from __future__ import annotations

from typing import Any

import click

from antipasta import __version__
from antipasta.cli.config import config as config_group
from antipasta.cli.config.config_generate import generate as generate_cmd
from antipasta.cli.config.config_validate import validate as validate_cmd
from antipasta.cli.report import report as report_cmd
from antipasta.cli.test_health import test_health as test_health_cmd
from antipasta.cli.vcs import vcs as vcs_cmd

GROUP_ONLY = frozenset({"--help", "--version"})


class ReportGroup(click.Group):
    """A group whose default command is the report.

    Tokens that do not name a subcommand are handed to ``report``, so
    ``antipasta src/ --html`` and ``antipasta --top 5`` both work without a
    command word. The report's options are declared on the group as well so
    that ``antipasta --help`` documents them.
    """

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if args and args[0] not in self.commands and args[0] not in GROUP_ONLY:
            args = ["report", *args]
        return super().parse_args(ctx, args)

    def collect_usage_pieces(self, ctx: click.Context) -> list[str]:
        return ["[OPTIONS]", "[PATH]..."]


@click.group(cls=ReportGroup, invoke_without_command=True)
@click.version_option(version=__version__, prog_name="antipasta")
@click.pass_context
def cli(ctx: click.Context, /, **kwargs: Any) -> None:
    """Report code metrics for PATH (files and directories; default: the current directory).

    The terminal table is the default; --html writes a self-contained dashboard
    and --json prints the snapshot behind it. Thresholds from the configuration
    color the report; they never affect the exit status.
    """
    if ctx.invoked_subcommand is None:
        ctx.invoke(report_cmd, **kwargs)


cli.params = [
    *(param for param in report_cmd.params if isinstance(param, click.Option)),
    *cli.params,
]

cli.add_command(report_cmd, name="report")
cli.add_command(config_group, name="config")
cli.add_command(vcs_cmd, name="vcs")
cli.add_command(test_health_cmd)


# Deprecated command aliases, hidden from help; each warns and delegates.
def create_deprecated_command(new_cmd_path: str, old_function: click.Command) -> click.Command:
    """Create a deprecated command wrapper."""

    @click.command(hidden=True)  # Hidden from help text
    @click.pass_context
    def deprecated_wrapper(ctx: click.Context, /, **kwargs: Any) -> None:
        click.echo(
            f"⚠️  Warning: This command is deprecated. "
            f"Please use 'antipasta {new_cmd_path}' instead.",
            err=True,
        )
        ctx.invoke(old_function, **kwargs)

    # Copy over options and arguments from original command
    deprecated_wrapper.params = old_function.params.copy()
    return deprecated_wrapper


# Create deprecated aliases
generate_config_deprecated = create_deprecated_command("config generate", generate_cmd)
validate_config_deprecated = create_deprecated_command("config validate", validate_cmd)

cli.add_command(generate_config_deprecated, name="generate-config")
cli.add_command(validate_config_deprecated, name="validate-config")


def main(argv: list[str] | None = None) -> None:
    """Main entry point for the CLI."""
    cli(argv)
