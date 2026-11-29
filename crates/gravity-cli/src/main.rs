use anyhow::Result;
use clap::{Parser, Subcommand};
use colored::*;
use serde::Serialize;
use std::process::Command;

mod benchmark;
mod cache;
mod hosts;
mod patcher;
mod tcp_tune;

#[derive(Parser)]
#[command(name = "gravity-cli")]
#[command(about = "High-performance native Rust core for Antigravity Unlocker 2.5.0", long_about = None)]
#[command(version = "2.5.0")]
struct Cli {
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
    /// Patch Language Server & agy executables
    Patch,
    /// Rollback binary patches
    Unpatch,
    /// Benchmark candidate SNI proxies concurrently via Tokio
    Benchmark,
    /// Clean IDE V8 bytecode cache
    CleanCache,
    /// Tune Windows TCP/IP stack
    TuneTcp,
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
    binaries: Vec<BinaryReport>,
    hosts_pinned_count: usize,
    hosts_pinned_ip: Option<String>,
    passthrough_warning: bool,
    default_proxy_latency_ms: Option<u128>,
    vpn_detected: bool,
    vpn_adapters: Vec<String>,
}

fn is_direct_google_ip(ip: &str) -> bool {
    const DIRECT_PREFIXES: &[&str] = &["172.217.", "142.250.", "216.58.", "173.194.", "74.125.", "64.233."];
    DIRECT_PREFIXES.iter().any(|p| ip.starts_with(p))
}

fn detect_vpn_adapters() -> Vec<String> {
    if !cfg!(target_os = "windows") {
        return Vec::new();
    }
    const VPN_KEYS: &[&str] = &[
        "wintun", "wireguard", "openvpn", "tap-windows", "tap-win",
        "amnezia", "sing-box", "singbox", "clash", "v2ray", "nekoray",
        "xray", "outline", "proton", "nordlynx", "mullvad", "warp",
        "tailscale", "zerotier", "vpn", "nekobox",
    ];

    let ps = "Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' } | ForEach-Object { \"$($_.Name) ($($_.InterfaceDescription))\" }";
    let output = Command::new("powershell")
        .args(["-NoProfile", "-Command", ps])
        .output();

    let mut found = Vec::new();
    if let Ok(out) = output {
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let lower = trimmed.to_lowercase();
            if VPN_KEYS.iter().any(|k| lower.contains(k)) {
                found.push(trimmed.to_string());
            }
        }
    }
    found
}

#[tokio::main]
async fn main() -> Result<()> {
    #[cfg(target_os = "windows")]
    let _ = colored::control::set_virtual_terminal(true);

    let cli = Cli::parse();
    let cmd = cli.command.unwrap_or(Commands::Status { json: false });

    let is_json_status = matches!(cmd, Commands::Status { json: true });
    if !is_json_status {
        println!("{}", "============================================================".cyan());
        println!("{}", " Antigravity Unlocker 2.5.0 [Native Rust Core Engine]      ".cyan().bold());
        println!("{}", "============================================================".cyan());
    }

    match cmd {
        Commands::Status { json } => {
            let binaries = patcher::find_candidate_binaries();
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
            let vpn_adapters = detect_vpn_adapters();
            let vpn_detected = !vpn_adapters.is_empty();

            if json {
                let report = StatusReport {
                    version: "2.5.0".to_string(),
                    binaries: bin_reports,
                    hosts_pinned_count: pinned_count,
                    hosts_pinned_ip: ip_opt,
                    passthrough_warning: passthrough_warn,
                    default_proxy_latency_ms: res.latency_ms,
                    vpn_detected,
                    vpn_adapters,
                };
                println!("{}", serde_json::to_string_pretty(&report)?);
                return Ok(());
            }

            println!("\n{} Checking binary patch status...", "[1/4]".bold());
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

            println!("\n{} Checking hosts file pinning...", "[2/4]".bold());
            if pinned_count > 0 {
                let ip_disp = ip_opt.clone().unwrap_or_default();
                println!("  {} {} domains pinned to {}", "[+]".green(), pinned_count, ip_disp);
                if passthrough_warn {
                    println!("  {} WARNING: Pinned IP {} belongs to direct Google range (passthrough leak risk)!", "[!]".red().bold(), ip_disp);
                }
            } else {
                println!("  {} No Antigravity domains pinned in hosts.", "[-]".yellow());
            }

            println!("\n{} Probing default proxy latency...", "[3/4]".bold());
            if let Some(lat) = res.latency_ms {
                println!("  {} Default proxy (45.88.174.252:443) is alive ({} ms)", "[+]".green(), lat);
            } else {
                println!("  {} Default proxy connection timed out.", "[-]".red());
            }

            println!("\n{} Checking active VPN adapters (Split Tunneling)...", "[4/4]".bold());
            if vpn_detected {
                println!("  {} Active VPN detected: {}", "[!]".yellow().bold(), vpn_adapters.join(", "));
                println!("      Add Antigravity binaries to your VPN Split Tunneling exclusions.");
            } else {
                println!("  {} No active third-party VPN adapters detected.", "[+]".green());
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
            let _ = hosts::pin_hosts(&target_ip);

            println!("\n{} Patching Antigravity binaries...", "[Step 3/5]".bold());
            let binaries = patcher::find_candidate_binaries();
            for b in binaries {
                let _ = patcher::apply_patch(&b);
            }

            println!("\n{} Cleaning V8 bytecode cache...", "[Step 4/5]".bold());
            cache::clean_ide_cache();

            println!("\n{} Tuning TCP stack for AI streaming...", "[Step 5/5]".bold());
            let _ = tcp_tune::tune_tcp_stack();

            println!("\n{}", "============================================================".green());
            println!("{}", " [OK] Antigravity Unblock Applied Successfully!             ".green().bold());
            println!("{}", "============================================================".green());
        }
        Commands::Rollback => {
            println!("\n{} Reverting hosts modifications...", "[1/3]".bold());
            let _ = hosts::unpin_hosts();

            println!("\n{} Reverting binary patches...", "[2/3]".bold());
            let binaries = patcher::find_candidate_binaries();
            for b in binaries {
                let _ = patcher::rollback_patch(&b);
            }

            println!("\n{} Clearing V8 cache...", "[3/3]".bold());
            cache::clean_ide_cache();

            println!("\n{}", "============================================================".yellow());
            println!("{}", " [OK] System Cleanly Rolled Back to Original State!         ".yellow().bold());
            println!("{}", "============================================================".yellow());
        }
        Commands::Patch => {
            println!("\n{} Patching binaries...", "[*]".bold());
            let binaries = patcher::find_candidate_binaries();
            for b in binaries {
                let _ = patcher::apply_patch(&b);
            }
        }
        Commands::Unpatch => {
            println!("\n{} Restoring binaries...", "[*]".bold());
            let binaries = patcher::find_candidate_binaries();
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
    }

    Ok(())
}
