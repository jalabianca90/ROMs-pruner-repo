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

    # Transfer Command
    transfer_parser = subparsers.add_parser("transfer", help="Execute a transfer")
    transfer_parser.add_argument("source", help="Source folder")
    transfer_parser.add_argument("target", help="Target folder")
    transfer_parser.add_argument("--filter", help="Comma-separated extensions", default=None)
    transfer_parser.add_argument("--detach", action="store_true", help="Run transfer in a new window")

    args = parser.parse_args()

    if args.command == "gui":
        handle_gui(args)
    elif args.command == "stats":
        handle_stats(args)
    elif args.command == "curate":
        handle_curate(args)
    elif args.command == "manifest":
        handle_manifest(args)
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
