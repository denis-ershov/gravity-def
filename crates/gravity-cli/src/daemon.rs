use anyhow::Result;
use colored::*;
use std::process::Command;

#[cfg(target_os = "linux")]
const SYSTEMD_SERVICE: &str = "gravity-unlocker.service";
#[cfg(target_os = "linux")]
const SYSTEMD_TIMER: &str = "gravity-unlocker.timer";

pub fn install_daemon() -> Result<()> {
    let exe = std::env::current_exe()?.to_string_lossy().to_string();

    #[cfg(target_os = "linux")]
    {
        let mut env_lines = String::new();
        let mut cron_env = String::new();
        if let Ok(v) = std::env::var("AG_ROOT") {
            if !v.trim().is_empty() {
                env_lines.push_str(&format!("Environment=\"AG_ROOT={}\"\n", v.trim()));
                cron_env.push_str(&format!("AG_ROOT=\"{}\" ", v.trim()));
            }
        }
        if let Ok(v) = std::env::var("AG_BINARY") {
            if !v.trim().is_empty() {
                env_lines.push_str(&format!("Environment=\"AG_BINARY={}\"\n", v.trim()));
                cron_env.push_str(&format!("AG_BINARY=\"{}\" ", v.trim()));
            }
        }

        if has_systemd_user() {
            let home = std::env::var("HOME").unwrap_or_else(|_| "/root".to_string());
            let unit_dir = std::path::PathBuf::from(&home).join(".config/systemd/user");
            std::fs::create_dir_all(&unit_dir)?;

            let service_content = format!(
                "[Unit]\nDescription=Antigravity Unlocker Auto-Patcher\nAfter=network-online.target\n\n[Service]\nType=oneshot\n{}ExecStart=\"{}\" patch\n",
                env_lines, exe
            );
            let timer_content = "[Unit]\nDescription=Run Antigravity Unlocker Auto-Patcher every 15 minutes\n\n[Timer]\nOnBootSec=1min\nOnUnitActiveSec=15min\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n";

            std::fs::write(unit_dir.join(SYSTEMD_SERVICE), service_content)?;
            std::fs::write(unit_dir.join(SYSTEMD_TIMER), timer_content)?;

            let _ = Command::new("systemctl").args(["--user", "daemon-reload"]).status();
            let status = Command::new("systemctl").args(["--user", "enable", "--now", SYSTEMD_TIMER]).status();
            if let Ok(st) = status {
                if st.success() {
                    println!("  {} Installed systemd --user timer ({}, every 15m).", "[+]".green().bold(), SYSTEMD_TIMER);
                    return Ok(());
                }
            }
        }

        // Fallback: user crontab (for VPS root / WSL2 / Docker / non-systemd Linux)
        let cron_line = format!("*/15 * * * * {}\"{}\" patch >/dev/null 2>&1 # gravity-unlocker-daemon", cron_env, exe);
        let existing = Command::new("crontab").arg("-l").output().map(|o| String::from_utf8_lossy(&o.stdout).to_string()).unwrap_or_default();
        let mut lines: Vec<String> = existing
            .lines()
            .filter(|l| !l.contains("gravity-unlocker-daemon"))
            .map(|s| s.to_string())
            .collect();
        lines.push(cron_line);
        let new_cron = lines.join("\n") + "\n";

        let mut child = Command::new("crontab")
            .arg("-")
            .stdin(std::process::Stdio::piped())
            .spawn()?;
        if let Some(mut stdin) = child.stdin.take() {
            use std::io::Write;
            let _ = stdin.write_all(new_cron.as_bytes());
        }
        let _ = child.wait();
        println!("  {} Installed user crontab auto-patcher (every 15m, non-systemd fallback).", "[+]".green().bold());
        return Ok(());
    }

    #[cfg(target_os = "macos")]
    {
        let home = std::env::var("HOME").unwrap_or_default();
        let plist_path = std::path::PathBuf::from(&home).join("Library/LaunchAgents/com.antigravity.unlocker.cli.plist");
        if let Some(parent) = plist_path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        let plist = format!(
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n<plist version=\"1.0\">\n<dict>\n  <key>Label</key><string>com.antigravity.unlocker.cli</string>\n  <key>ProgramArguments</key><array><string>{}</string><string>patch</string></array>\n  <key>RunAtLoad</key><true/>\n  <key>StartInterval</key><integer>900</integer>\n</dict>\n</plist>\n",
            exe
        );
        std::fs::write(&plist_path, plist)?;
        let _ = Command::new("launchctl").args(["unload"]).arg(&plist_path).status();
        let _ = Command::new("launchctl").args(["load"]).arg(&plist_path).status();
        println!("  {} Installed macOS LaunchAgent ({:?}).", "[+]".green().bold(), plist_path);
        return Ok(());
    }

    #[cfg(target_os = "windows")]
    {
        let cmd_tr = format!("\"{}\" patch", exe);
        let status = Command::new("schtasks")
            .args(["/create", "/tn", "AntigravityUnlockerCLI", "/tr", &cmd_tr, "/sc", "MINUTE", "/mo", "15", "/rl", "HIGHEST", "/f"])
            .status();
        match status {
            Ok(st) if st.success() => println!("  {} Installed Windows Scheduled Task (every 15m, HIGHEST).", "[+]".green().bold()),
            _ => println!("  {} Failed to register task (run as Administrator).", "[-]".red()),
        }
        Ok(())
    }
}

pub fn remove_daemon() -> Result<()> {
    #[cfg(target_os = "linux")]
    {
        if has_systemd_user() {
            let _ = Command::new("systemctl").args(["--user", "disable", "--now", SYSTEMD_TIMER]).status();
            let home = std::env::var("HOME").unwrap_or_else(|_| "/root".to_string());
            let unit_dir = std::path::PathBuf::from(&home).join(".config/systemd/user");
            let _ = std::fs::remove_file(unit_dir.join(SYSTEMD_SERVICE));
            let _ = std::fs::remove_file(unit_dir.join(SYSTEMD_TIMER));
            let _ = Command::new("systemctl").args(["--user", "daemon-reload"]).status();
        }
        if let Ok(out) = Command::new("crontab").arg("-l").output() {
            let text = String::from_utf8_lossy(&out.stdout);
            if text.contains("gravity-unlocker-daemon") {
                let filtered: Vec<&str> = text.lines().filter(|l| !l.contains("gravity-unlocker-daemon")).collect();
                let new_cron = filtered.join("\n") + "\n";
                if let Ok(mut child) = Command::new("crontab").arg("-").stdin(std::process::Stdio::piped()).spawn() {
                    if let Some(mut stdin) = child.stdin.take() {
                        use std::io::Write;
                        let _ = stdin.write_all(new_cron.as_bytes());
                    }
                    let _ = child.wait();
                }
            }
        }
        println!("  {} Removed Linux auto-patcher (systemd/crontab).", "[+]".green());
        return Ok(());
    }

    #[cfg(target_os = "macos")]
    {
        let home = std::env::var("HOME").unwrap_or_default();
        let plist_path = std::path::PathBuf::from(&home).join("Library/LaunchAgents/com.antigravity.unlocker.cli.plist");
        let _ = Command::new("launchctl").args(["unload"]).arg(&plist_path).status();
        let _ = std::fs::remove_file(&plist_path);
        println!("  {} Removed macOS LaunchAgent.", "[+]".green());
        return Ok(());
    }

    #[cfg(target_os = "windows")]
    {
        let _ = Command::new("schtasks").args(["/delete", "/tn", "AntigravityUnlockerCLI", "/f"]).status();
        println!("  {} Removed Windows Scheduled Task.", "[+]".green());
        Ok(())
    }
}

pub fn daemon_is_installed() -> bool {
    #[cfg(target_os = "linux")]
    {
        let home = std::env::var("HOME").unwrap_or_default();
        if std::path::PathBuf::from(&home).join(".config/systemd/user").join(SYSTEMD_TIMER).is_file() {
            return true;
        }
        if let Ok(out) = Command::new("crontab").arg("-l").output() {
            if String::from_utf8_lossy(&out.stdout).contains("gravity-unlocker-daemon") {
                return true;
            }
        }
        return false;
    }

    #[cfg(target_os = "macos")]
    {
        let home = std::env::var("HOME").unwrap_or_default();
        return std::path::PathBuf::from(&home).join("Library/LaunchAgents/com.antigravity.unlocker.cli.plist").is_file();
    }

    #[cfg(target_os = "windows")]
    {
        Command::new("schtasks")
            .args(["/query", "/tn", "AntigravityUnlockerCLI"])
            .output()
            .map(|o| o.status.success())
            .unwrap_or(false)
    }
}

#[cfg(target_os = "linux")]
fn has_systemd_user() -> bool {
    Command::new("systemctl")
        .args(["--user", "show-environment"])
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false)
}
