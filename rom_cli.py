import argparse
import os
import sys
import subprocess
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.panel import Panel

from core.models import PipelineConfig
from core.scanner import RomScanner
from core.library_manifest import (
    discover_library_manifests,
    generate_library_manifest,
    reconcile_library_manifest,
    update_library_manifest,
)
from core.pipeline import PipelineOrchestrator
from core.actions import ActionEngine
from rom_utils import ROMManager

console = Console()
manager = ROMManager()

def handle_gui(args):
    """Launches the Web GUI."""
    import run_gui
    run_gui.main()

def handle_stats(args):
    with console.status("[bold green]Scanning library..."):
        scanner = RomScanner()
        roms = scanner.scan_directory(args.path)
        systems = scanner.get_available_systems(args.path)
    
    table = Table(title=f"Library Stats: {args.path}")
    table.add_column("System", style="cyan")
    table.add_column("Game Count", justify="right", style="magenta")
    
    sorted_systems = sorted(systems.items(), key=lambda x: x[1], reverse=True)
    for system, count in sorted_systems:
        table.add_row(system, str(count))
    
    total_size = sum(r.size_bytes for r in roms)
    total_size_gb = total_size / (1024 ** 3)
    console.print(Panel(f"Total ROMs: [bold]{len(roms)}[/bold] | Total Size: [bold]{total_size_gb:.2f} GB[/bold]"))
    console.print(table)

def handle_curate(args):
    """CLI runner for the curation pipeline."""
    cfg = PipelineConfig(
        source_path=args.source,
        quarantine_path=args.quarantine,
        target_path=args.target,
        run_dedup=not args.no_dedup,
        dedup_strategy=args.strategy,
        run_1g1r=args.oneg,
        action_mode="dry_run" if args.dry_run else args.action
    )

    console.print(Panel(f"[bold cyan]Starting Curation Pipeline[/bold cyan]\nSource: {args.source}\nMode: {cfg.action_mode}"))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console
    ) as progress:
        task = progress.add_task("[cyan]Running pipeline...", total=None)

        def cb(stage, step, total_steps, msg):
            progress.update(task, description=f"[{stage}] {msg}")

        orchestrator = PipelineOrchestrator(cfg)
        plan = orchestrator.run(progress_cb=cb)

    # Report results
    table = Table(title="Curation Analysis Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Count / Value", style="magenta")

    table.add_row("Total Scanned", str(plan.total_scanned))
    table.add_row("Duplicates Found", str(plan.total_duplicates_found))
    table.add_row("1G1R Pruned", str(plan.total_pruned_1g1r))
    table.add_row("Recoverable Space", f"{plan.total_space_saved_mb:.2f} MB (~{plan.total_space_saved_bytes / (1024**3):.2f} GB)")
    console.print(table)

    if not args.dry_run and len(plan.items) > 0:
        if args.yes or input("\nProceed with execution? (y/n): ").strip().lower() == 'y':
            console.print("[bold yellow]Executing actions...[/bold yellow]")
            res = ActionEngine.execute_plan(
                plan=plan,
                mode=args.action,
                source_root=args.source,
                quarantine_root=args.quarantine,
                target_root=args.target
            )
            console.print(f"[bold green]Execution complete! Processed: {res['processed']} files.[/bold green]")
        else:
            console.print("[yellow]Execution cancelled.[/yellow]")

def handle_manifest(args):
    ext_filter = None
    if args.filter:
        ext_filter = set(f.lower() if f.startswith('.') else f'.{f.lower()}' for f in args.filter.split(','))
    
    with console.status("[bold green]Generating manifest..."):
        manifest = manager.generate_transfer_manifest(args.source, args.target, extension_filter=ext_filter)
    
    if not manifest:
        console.print("[yellow]No unique files found to transfer.[/yellow]")
        return

    table = Table(title=f"Transfer Manifest: {args.source} -> {args.target}")
    table.add_column("Filename", style="cyan")
    table.add_column("Size (MB)", justify="right", style="magenta")
    
    for item in manifest:
        table.add_row(item['filename'], f"{item['size_mb']:>8.2f}")
    
    total_size = sum(item['size_mb'] for item in manifest)
    console.print(table)
    console.print(Panel(f"Total Files: [bold]{len(manifest)}[/bold] | Total Size: [bold]{total_size:.2f} MB (~{total_size/1024:.2f} GB)[/bold]"))

def handle_inventory(args):
    if args.discover:
        with console.status("[bold green]Searching for library manifests..."):
            discovery = discover_library_manifests(args.source, args.search_root)

        recognized = Table(title="Recognized ROM Library Manifests")
        recognized.add_column("Path", style="cyan", overflow="fold")
        recognized.add_column("Version", justify="right")
        recognized.add_column("ROMs", justify="right")
        recognized.add_column("Status")
        for manifest in discovery["recognized"]:
            status = "Compatible" if manifest["compatible"] else "Unsupported or invalid"
            recognized.add_row(
                manifest["path"],
                str(manifest["version"]),
                str(manifest["file_count"] if manifest["file_count"] is not None else "-"),
                status + (" (backup)" if manifest["is_backup"] else "")
            )
        if discovery["recognized"]:
            console.print(recognized)
        else:
            console.print("[yellow]No app-format library manifests found.[/yellow]")

        candidates = Table(title="Unrecognized Manifest Candidates")
        candidates.add_column("Path", style="cyan", overflow="fold")
        candidates.add_column("Size", justify="right")
        for candidate in discovery["candidates"]:
            candidates.add_row(
                candidate["path"],
                f"{candidate['size_bytes']:,} bytes"
            )
        if discovery["candidates"]:
            console.print(candidates)
        else:
            console.print("[dim]No likely unknown manifest files found.[/dim]")

        gamelists = Table(title="RetroBat / EmulationStation Gamelists")
        gamelists.add_column("System", style="cyan")
        gamelists.add_column("Path", overflow="fold")
        for gamelist in discovery["gamelists"]:
            gamelists.add_row(gamelist["system"], gamelist["path"])
        if discovery["gamelists"]:
            console.print(gamelists)
        else:
            console.print("[dim]No gamelist.xml or gameslist.xml files found.[/dim]")

        if discovery["warnings"]:
            for warning in discovery["warnings"]:
                console.print(f"[yellow]Warning: {warning}[/yellow]")
        console.print(f"Searched {len(discovery['searched_roots'])} root(s). Discovery is read-only.")
        if args.verbose:
            for search_root in discovery["searched_roots"]:
                console.log(f"[dim]Searched:[/dim] {search_root}")
        return

    report = {}
    current_manifest = {}
    manifest = {}
    output_path = ""
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console
    ) as progress:
        task = progress.add_task("[cyan]Indexed 0 ROMs", total=None)

        def scan_progress(count, message):
            if message == "Scan complete":
                progress.update(task, description=f"[cyan]Indexed {count} ROMs (scan complete)")
                return

            progress.update(task, description=f"[cyan]Indexed {count} ROMs")
            if args.verbose:
                progress.console.log(f"[dim]Indexed {count} ROMs:[/dim] {message}")

        if args.compare is not None:
            progress.update(task, description="[cyan]Scanning library for comparison...")
            report, current_manifest = reconcile_library_manifest(
                args.source,
                args.compare,
                progress_cb=scan_progress
            )
        else:
            output_path = args.output or os.path.join(args.source, "rom-library-manifest.json")
            progress.update(task, description="[cyan]Scanning library for inventory...")
            manifest = generate_library_manifest(
                args.source,
                output_path,
                progress_cb=scan_progress
            )

    if args.compare is not None:
        counts = report["counts"]
        summary = Table(title="ROM Library Reconciliation (Dry Run)")
        summary.add_column("Status", style="cyan")
        summary.add_column("Files", justify="right", style="magenta")
        for status in ("added", "missing", "changed", "unchanged"):
            summary.add_row(status.title(), str(counts[status]))
        console.print(summary)

        for status in ("added", "missing", "changed"):
            entries = report[status]
            if not entries:
                continue
            details = Table(title=f"{status.title()} ROMs")
            details.add_column("Library-relative path", style="cyan")
            if status == "changed":
                details.add_column("Detected changes", style="yellow")
                for entry in entries:
                    details.add_row(entry["path"], ", ".join(entry["reasons"]))
            else:
                for entry in entries:
                    details.add_row(entry["path"])
            console.print(details)

        console.print(f"Compared against: [cyan]{report['baseline_manifest']}[/cyan]")
        gamelist_report = report["gamelists"]
        if gamelist_report["count"]:
            console.rule("Frontend Gamelist Cross-Check")
            for gamelist in gamelist_report["reports"]:
                counts = gamelist["counts"]
                has_discrepancies = any(
                    counts[key] > 0
                    for key in (
                        "listed_missing",
                        "listed_unindexed",
                        "unlisted_roms",
                        "invalid_paths",
                        "parse_errors",
                        "duplicate_path_groups",
                        "possible_duplicate_title_groups",
                    )
                )
                status = "Parse error" if gamelist.get("parse_error") else (
                    "Discrepancies" if has_discrepancies else "Clean"
                )
                console.print(
                    f"[cyan]{gamelist['gamelist']}[/cyan]: [bold]{status}[/bold] "
                    f"(missing={counts['listed_missing']}, "
                    f"unindexed={counts['listed_unindexed']}, "
                    f"unlisted={counts['unlisted_roms']}, "
                    f"invalid={counts['invalid_paths']}, "
                    f"duplicate paths={counts['duplicate_path_groups']}, "
                    f"possible duplicate entries="
                    f"{counts['possible_duplicate_title_entries']} "
                    f"in {counts['possible_duplicate_title_groups']} groups "
                    f"({counts['possible_duplicate_title_extras']} extra), "
                    f"XML errors={counts['parse_errors']})"
                )
        else:
            console.print("[dim]No frontend gamelists were found for cross-checking.[/dim]")
        if args.update:
            console.print("[dim]No files have been modified yet.[/dim]")
        else:
            console.print("[dim]Dry run only; no manifest or ROM files were modified.[/dim]")
        if args.update:
            answer = input(
                "\nUpdate this baseline? A .bak backup will be created and missing/returned "
                "ROM observations will be recorded. (y/N): "
            ).strip().lower()
            if answer == "y":
                result = update_library_manifest(
                    args.source,
                    args.compare,
                    report,
                    current_manifest
                )
                console.print(Panel(
                    f"Baseline updated: [cyan]{result['manifest_path']}[/cyan]\n"
                    f"Backup: [cyan]{result['backup_path']}[/cyan]\n"
                    f"Missing history: [cyan]{result['missing_history_path']}[/cyan]\n"
                    f"New history events: [bold]{result['history_events_added']}[/bold]"
                ))
            else:
                console.print("[yellow]Baseline left unchanged.[/yellow]")
        return

    total_bytes = sum(record["size_bytes"] for record in manifest["files"])
    console.print(Panel(
        f"ROM files: [bold]{len(manifest['files'])}[/bold] | "
        f"Total size: [bold]{total_bytes / (1024 ** 3):.2f} GB[/bold]\n"
        f"Manifest: [cyan]{output_path}[/cyan]"
    ))

def handle_transfer(args):
    ext_filter = None
    if args.filter:
        ext_filter = set(f.lower() if f.startswith('.') else f'.{f.lower()}' for f in args.filter.split(','))
    
    with console.status("[bold green]Analyzing transfer..."):
        manifest = manager.generate_transfer_manifest(args.source, args.target, extension_filter=ext_filter)
    
    if not manifest:
        console.print("[yellow]Nothing to transfer.[/yellow]")
        return

    can_fit, free_gb, req_gb = manager.verify_transfer_space(manifest, args.target)
    if not can_fit:
        console.print(Panel(f"[bold red]Insufficient Space![/bold red]\nRequired: {req_gb:.2f} GB | Available: {free_gb:.2f} GB", border_style="red"))
        return
    
    console.print(f"[green]Space verified: {free_gb:.2f} GB available, {req_gb:.2f} GB required.[/green]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console
    ) as progress:
        task = progress.add_task("[cyan]Transferring files...", total=len(manifest))
        copied_count, errors = manager.execute_transfer(manifest)
        progress.update(task, advance=len(manifest))
            
    console.print(Panel(f"Transfer Complete!\n[bold green]Copied: {copied_count}[/bold green] | [bold red]Errors: {len(errors)}[/bold red]"))
    for err in errors:
        console.print(f"[red]Error: {err}[/red]")

def main():
    parser = argparse.ArgumentParser(description="ROM Curation & Pruning Suite")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # GUI Command
    subparsers.add_parser("gui", help="Launch the interactive Web GUI")

    # Stats Command
    stats_parser = subparsers.add_parser("stats", help="Show library statistics")
    stats_parser.add_argument("path", help="Path to the ROM library")

    # Curate Command (CLI pipeline)
    curate_parser = subparsers.add_parser("curate", help="Run the curation pipeline (deduplication & 1G1R)")
    curate_parser.add_argument("source", help="Source ROM library directory")
    curate_parser.add_argument("--strategy", choices=["hash", "title", "both"], default="hash", help="Deduplication strategy")
    curate_parser.add_argument("--no-dedup", action="store_true", help="Disable duplicate detection")
    curate_parser.add_argument("--oneg", action="store_true", help="Enable 1G1R regional pruning")
    curate_parser.add_argument("--action", choices=["quarantine", "delete", "copy"], default="quarantine", help="Action mode")
    curate_parser.add_argument("--quarantine", default=None, help="Custom quarantine folder")
    curate_parser.add_argument("--target", default=None, help="Target folder for copy mode")
    curate_parser.add_argument("--dry-run", action="store_true", help="Analyze without modifying files")
    curate_parser.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt")

    # Manifest Command
    manifest_parser = subparsers.add_parser("manifest", help="Generate a transfer manifest")
    manifest_parser.add_argument("source", help="Source folder")
    manifest_parser.add_argument("target", help="Target folder")
    manifest_parser.add_argument("--filter", help="Comma-separated extensions", default=None)

    # Library Inventory Command
    inventory_parser = subparsers.add_parser(
        "inventory",
        help="Scan a ROM library and write a plain-text JSON inventory"
    )
    inventory_parser.add_argument("source", help="ROM library directory")
    inventory_output = inventory_parser.add_mutually_exclusive_group()
    inventory_output.add_argument(
        "--output",
        help="Manifest output path (default: <source>/rom-library-manifest.json)"
    )
    inventory_output.add_argument(
        "--compare",
        help="Compare the scan with an existing library manifest without writing files"
    )
    inventory_output.add_argument(
        "--discover",
        action="store_true",
        help="Find app manifests and likely unknown manifest files without importing them"
    )
    inventory_parser.add_argument(
        "--search-root",
        action="append",
        default=[],
        help="Additional manifest search directory; can be supplied more than once"
    )
    inventory_parser.add_argument(
        "--update",
        action="store_true",
        help="After showing the comparison, prompt to back up and refresh the baseline"
    )
    inventory_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Log each scanner progress update while indexing ROMs"
    )

    # Transfer Command
    transfer_parser = subparsers.add_parser("transfer", help="Execute a transfer")
    transfer_parser.add_argument("source", help="Source folder")
    transfer_parser.add_argument("target", help="Target folder")
    transfer_parser.add_argument("--filter", help="Comma-separated extensions", default=None)
    transfer_parser.add_argument("--detach", action="store_true", help="Run transfer in a new window")

    args = parser.parse_args()

    if args.command == "inventory" and args.update and not args.compare:
        parser.error("--update requires --compare")
    if args.command == "inventory" and args.search_root and not args.discover:
        parser.error("--search-root requires --discover")

    if args.command == "gui":
        handle_gui(args)
    elif args.command == "stats":
        handle_stats(args)
    elif args.command == "curate":
        handle_curate(args)
    elif args.command == "manifest":
        handle_manifest(args)
    elif args.command == "inventory":
        handle_inventory(args)
    elif args.command == "transfer":
        if args.detach:
            cmd_args = [sys.executable, "rom_cli.py", "transfer", args.source, args.target]
            if args.filter:
                cmd_args.extend(["--filter", args.filter])
            cmd_str = " ".join(f'"{a}"' if " " in a else a for a in cmd_args)
            os.system(f'start cmd /k {cmd_str}')
            console.print("[bold blue]Transfer detached to a new window.[/bold blue]")
        else:
            handle_transfer(args)
    else:
        # Default to showing help or gui recommendation
        parser.print_help()

if __name__ == "__main__":
    main()
