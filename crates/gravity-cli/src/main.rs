use anyhow::Result;
use clap::{Parser, Subcommand};
use colored::*;
use serde::Serialize;
use std::io::{self, IsTerminal, Write};

mod benchmark;
mod cache;
mod daemon;
mod hosts;
mod patcher;
mod tcp_tune;
mod vpn;

const VERSION: &str = "2.7.0";

#[derive(Parser)]
#[command(name = "gravity-cli")]
#[command(about = "Cross-platform native Rust CLI for Antigravity Unlocker 2.7.0 (Windows / macOS / Linux / Docker)", long_about = None)]
#[command(version = "2.7.0")]
struct Cli {
    /// Extra binary path(s) to patch/inspect (e.g. --binary /data/bin/agy)
    #[arg(short = 'b', long = "binary", global = true)]
    binaries: Vec<String>,

    #[command(subcommand)]
    command: Option<Commands>,
}

#[derive(Subcommand)]
enum Commands {
    /// Comprehensive system diagnostics & status
    Status {
        /// Output structured JSON report
        #[arg(long)]
        json: bool,
    },
    /// Apply complete zero-leak geo unblock
    Unlock {
        #[arg(short, long)]
        ip: Option<String>,
    },
    /// Clean rollback of all system modifications
    Rollback,
    /// Patch Language Server & agy executables (including Docker volumes)
    Patch,
    /// Rollback binary patches
    Unpatch,
    /// Benchmark candidate SNI proxies concurrently via Tokio
    Benchmark,
    /// Clean IDE V8 bytecode cache
    CleanCache,
    /// Tune Windows TCP/IP stack
    TuneTcp,
    /// Manage background auto-patcher daemon (systemd --user / crontab / launchd / schtasks)
    Daemon {
        #[arg(value_parser = ["install", "remove", "status"])]
        action: String,
    },
    /// Generate ready-to-use docker-compose extra_hosts snippet for containers
    DockerHosts {
        #[arg(short, long)]
        ip: Option<String>,
    },
}

#[derive(Serialize)]
struct BinaryReport {
    file_name: String,
    path: String,
    inexigible: usize,
    ineligible: usize,
    ag_ls_proxy: usize,
    https_proxy: usize,
}

#[derive(Serialize)]
struct StatusReport {
    version: String,
    os: String,
    binaries: Vec<BinaryReport>,
    hosts_pinned_count: usize,
    hosts_pinned_ip: Option<String>,
    passthrough_warning: bool,
    default_proxy_latency_ms: Option<u128>,
    vpn_detected: bool,
    vpn_adapters: Vec<String>,
    daemon_installed: bool,
}

fn is_direct_google_ip(ip: &str) -> bool {
    const DIRECT_PREFIXES: &[&str] = &[
        "172.217.", "142.250.", "216.58.", "173.194.", "74.125.",
        "64.233.", "108.177.", "209.85.", "172.253.", "192.178.", "198.18.",
    ];
    DIRECT_PREFIXES.iter().any(|p| ip.starts_with(p))
}

async fn run_command(cmd: Commands, extra_binaries: &[String]) -> Result<()> {
    match cmd {
        Commands::Status { json } => {
            let binaries = patcher::find_candidate_binaries(extra_binaries);
            let mut bin_reports = Vec::new();
            for b in &binaries {
                if let Ok(st) = patcher::inspect_binary(b) {
                    bin_reports.push(BinaryReport {
                        file_name: st.file_name,
                        path: b.to_string_lossy().to_string(),
                        inexigible: st.inexigible,
                        ineligible: st.ineligible,
                        ag_ls_proxy: st.ag_proxy,
                        https_proxy: st.https_proxy,
                    });
                }
            }

            let (pinned_count, ip_opt) = hosts::get_pinned_status()?;
            let passthrough_warn = ip_opt.as_deref().map(is_direct_google_ip).unwrap_or(false);
            let res = benchmark::probe_proxy(
                "45.88.174.252",
                "Default Frankfurt",
                443,
                std::time::Duration::from_millis(2000),
            )
            .await;
            let vpn_adapters = vpn::detect_vpn_adapters();
            let vpn_detected = !vpn_adapters.is_empty();
            let daemon_installed = daemon::daemon_is_installed();

            if json {
                let report = StatusReport {
                    version: VERSION.to_string(),
                    os: std::env::consts::OS.to_string(),
                    binaries: bin_reports,
                    hosts_pinned_count: pinned_count,
                    hosts_pinned_ip: ip_opt,
                    passthrough_warning: passthrough_warn,
                    default_proxy_latency_ms: res.latency_ms,
                    vpn_detected,
                    vpn_adapters,
                    daemon_installed,
                };
                println!("{}", serde_json::to_string_pretty(&report)?);
                return Ok(());
            }

            println!("\n{} Checking binary patch status...", "[1/5]".bold());
            if bin_reports.is_empty() {
                println!("  {} No Antigravity executables detected.", "[-]".yellow());
            } else {
                for st in &bin_reports {
                    println!(
                        "  {} {:<24} (inexigible: {}, ineligible: {}, AG_LS_PROXY: {}, https_proxy: {})",
                        if st.inexigible > 0 { "[OK]".green() } else { "[!]".yellow() },
                        st.file_name,
                        st.inexigible,
                        st.ineligible,
                        st.ag_ls_proxy,
                        st.https_proxy
                    );
                }
            }

            println!("\n{} Checking hosts file pinning...", "[2/5]".bold());
            if pinned_count > 0 {
                let ip_disp = ip_opt.clone().unwrap_or_default();
                println!("  {} {} domains pinned to {}", "[+]".green(), pinned_count, ip_disp);
                if passthrough_warn {
                    println!("  {} WARNING: Pinned IP {} belongs to direct Google/FakeIP range!", "[!]".red().bold(), ip_disp);
                }
            } else {
                println!("  {} No Antigravity domains pinned in hosts.", "[-]".yellow());
            }

            println!("\n{} Probing default proxy latency...", "[3/5]".bold());
            if let Some(lat) = res.latency_ms {
                println!("  {} Default proxy (45.88.174.252:443) is alive ({} ms)", "[+]".green(), lat);
            } else {
                println!("  {} Default proxy connection timed out.", "[-]".red());
            }

            println!("\n{} Checking active VPN adapters...", "[4/5]".bold());
            if vpn_detected {
                println!("  {} Active VPN detected: {}", "[!]".yellow().bold(), vpn_adapters.join(", "));
            } else {
                println!("  {} No active third-party VPN adapters detected.", "[+]".green());
            }

            println!("\n{} Checking auto-patcher daemon...", "[5/5]".bold());
            if daemon_installed {
                println!("  {} Auto-patcher daemon is INSTALLED.", "[+]".green());
            } else {
                println!("  {} Auto-patcher daemon is not installed.", "[i]".cyan());
            }
        }
        Commands::Unlock { ip } => {
            println!("\n{} Selecting SNI proxy...", "[Step 1/5]".bold());
            let target_ip = match ip {
                Some(user_ip) => user_ip,
                None => match benchmark::find_fastest_proxy().await {
                    Some(fastest) => fastest.ip,
                    None => "45.88.174.252".to_string(),
                },
            };

            println!("\n{} Pinning hosts to {}...", "[Step 2/5]".bold(), target_ip);
            if let Err(e) = hosts::pin_hosts(&target_ip) {
                println!("  {} {}", "[-]".red(), e);
            }

            println!("\n{} Patching Antigravity binaries...", "[Step 3/5]".bold());
            let binaries = patcher::find_candidate_binaries(extra_binaries);
            for b in binaries {
                let _ = patcher::apply_patch(&b);
            }

            println!("\n{} Cleaning V8 bytecode cache...", "[Step 4/5]".bold());
            cache::clean_ide_cache();

            println!("\n{} Tuning TCP stack...", "[Step 5/5]".bold());
            let _ = tcp_tune::tune_tcp_stack();

            println!("\n{}", "============================================================".green());
            println!("{}", " [OK] Antigravity Unblock Applied Successfully!             ".green().bold());
            println!("{}", "============================================================".green());
        }
        Commands::Rollback => {
            println!("\n{} Reverting hosts modifications...", "[1/4]".bold());
            let _ = hosts::unpin_hosts();

            println!("\n{} Reverting binary patches...", "[2/4]".bold());
            let binaries = patcher::find_candidate_binaries(extra_binaries);
            for b in binaries {
                let _ = patcher::rollback_patch(&b);
            }

            println!("\n{} Removing auto-patcher daemon...", "[3/4]".bold());
            let _ = daemon::remove_daemon();

            println!("\n{} Clearing V8 cache...", "[4/4]".bold());
            cache::clean_ide_cache();

            println!("\n{}", "============================================================".yellow());
            println!("{}", " [OK] System Cleanly Rolled Back to Original State!         ".yellow().bold());
            println!("{}", "============================================================".yellow());
        }
        Commands::Patch => {
            println!("\n{} Patching binaries...", "[*]".bold());
            let binaries = patcher::find_candidate_binaries(extra_binaries);
            if binaries.is_empty() {
                println!("  {} No Antigravity binaries found. Pass --binary <path> or set AG_ROOT.", "[-]".yellow());
            }
            for b in binaries {
                let _ = patcher::apply_patch(&b);
            }
        }
        Commands::Unpatch => {
            println!("\n{} Restoring binaries...", "[*]".bold());
            let binaries = patcher::find_candidate_binaries(extra_binaries);
            for b in binaries {
                let _ = patcher::rollback_patch(&b);
            }
        }
        Commands::Benchmark => {
            benchmark::find_fastest_proxy().await;
        }
        Commands::CleanCache => {
            cache::clean_ide_cache();
        }
        Commands::TuneTcp => {
            let _ = tcp_tune::tune_tcp_stack();
        }
        Commands::Daemon { action } => match action.as_str() {
            "install" => daemon::install_daemon()?,
            "remove" => daemon::remove_daemon()?,
            _ => {
                let inst = daemon::daemon_is_installed();
                println!("  {} Auto-patcher daemon: {}", "[i]".cyan(), if inst { "INSTALLED".green() } else { "NOT INSTALLED".yellow() });
            }
        },
        Commands::DockerHosts { ip } => {
            let target_ip = match ip {
                Some(user_ip) => user_ip,
                None => match benchmark::find_fastest_proxy().await {
                    Some(fastest) => fastest.ip,
                    None => "45.88.174.252".to_string(),
                },
            };
            println!("\n# Вставьте в docker-compose.yml нужного сервиса (если контейнер в РФ):");
            println!("extra_hosts:");
            for domain in hosts::PINNED_DOMAINS {
                println!("  - \"{}:{}\"", domain, target_ip);
            }
            println!("\n# Или для выделенного HTTP-прокси только для agy (не затрагивает остальной контейнер):");
            println!("environment:");
            println!("  - AG_LS_PROXY=http://<proxy_host>:<port>");
        }
    }
    Ok(())
}

async fn run_interactive_menu(extra_binaries: &[String]) -> Result<()> {
    loop {
        println!("\n{}", "Выберите действие:".bold());
        println!("  {} Включить полный обход (hosts + патч + кэш)", "1)".green().bold());
        println!("  {} Только патч бинарников (Docker volumes / свой VPN)", "2)".cyan());
        println!("  {} Статус и диагностика", "3)".cyan());
        println!("  {} Тест пула SNI-прокси (Tokio)", "4)".cyan());
        println!("  {} Установить автопатчер (systemd / crontab / launchd / schtasks)", "5)".cyan());
        println!("  {} Сгенерировать docker-compose extra_hosts", "6)".cyan());
        println!("  {} Полный откат (Rollback)", "7)".yellow());
        println!("  {} Выход", "0)".dimmed());
        print!("\n> ");
        let _ = io::stdout().flush();

        let mut choice = String::new();
        if io::stdin().read_line(&mut choice).is_err() {
            break;
        }
        match choice.trim() {
            "1" => run_command(Commands::Unlock { ip: None }, extra_binaries).await?,
            "2" => run_command(Commands::Patch, extra_binaries).await?,
            "3" => run_command(Commands::Status { json: false }, extra_binaries).await?,
            "4" => run_command(Commands::Benchmark, extra_binaries).await?,
            "5" => run_command(Commands::Daemon { action: "install".to_string() }, extra_binaries).await?,
            "6" => run_command(Commands::DockerHosts { ip: None }, extra_binaries).await?,
            "7" => run_command(Commands::Rollback, extra_binaries).await?,
            "0" | "q" | "exit" => break,
            _ => println!("  {} Неверный выбор.", "[!]".yellow()),
        }
    }
    Ok(())
}

#[tokio::main]
async fn main() -> Result<()> {
    #[cfg(target_os = "windows")]
    let _ = colored::control::set_virtual_terminal(true);

    let cli = Cli::parse();

    let is_json_status = matches!(cli.command, Some(Commands::Status { json: true }));
    if !is_json_status {
        println!("{}", "============================================================".cyan());
        println!("{}", format!(" Antigravity Unlocker {} [Native Rust Core | {}] ", VERSION, std::env::consts::OS).cyan().bold());
        println!("{}", "============================================================".cyan());
    }

    match cli.command {
        Some(cmd) => run_command(cmd, &cli.binaries).await,
        None => {
            if io::stdin().is_terminal() && io::stdout().is_terminal() {
                run_interactive_menu(&cli.binaries).await
            } else {
                run_command(Commands::Status { json: false }, &cli.binaries).await
            }
        }
    }
}
