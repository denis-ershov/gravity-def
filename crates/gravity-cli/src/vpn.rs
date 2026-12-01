use std::process::Command;

#[cfg(target_os = "linux")]
pub fn detect_vpn_adapters() -> Vec<String> {
    const VPN_PREFIXES: &[&str] = &[
        "tun", "tap", "wg", "tailscale", "zt", "warp", "singbox",
        "nekobox", "amnezia", "proton", "mullvad", "nordlynx", "ppp", "ipsec",
    ];
    let mut found = Vec::new();
    if let Ok(entries) = std::fs::read_dir("/sys/class/net") {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            let lower = name.to_lowercase();
            if VPN_PREFIXES.iter().any(|p| lower.starts_with(p) || lower.contains("vpn")) {
                let operstate = std::fs::read_to_string(entry.path().join("operstate"))
                    .unwrap_or_default()
                    .trim()
                    .to_lowercase();
                if operstate == "up" || operstate == "unknown" {
                    found.push(name);
                }
            }
        }
    }
    found.sort();
    found
}

#[cfg(target_os = "macos")]
pub fn detect_vpn_adapters() -> Vec<String> {
    let mut found = Vec::new();
    if let Ok(out) = Command::new("ifconfig").output() {
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            if !line.starts_with('\t') && !line.starts_with(' ') && line.contains("UP") {
                if let Some(iface) = line.split(':').next() {
                    let low = iface.to_lowercase();
                    if low.starts_with("utun") || low.starts_with("ppp") || low.starts_with("ipsec") {
                        found.push(iface.to_string());
                    }
                }
            }
        }
    }
    found
}

#[cfg(target_os = "windows")]
pub fn detect_vpn_adapters() -> Vec<String> {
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
